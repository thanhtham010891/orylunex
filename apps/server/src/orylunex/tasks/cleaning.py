"""What an update of a task becomes before it is written: each value checked and cleaned, and what follows from it
settled (the status of its project, the times of a cleared date, the status a pending task comes back to)."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Literal, TypedDict, get_args

from orylunex.actors.models import ActorKind
from orylunex.actors.repository import ActorRepository
from orylunex.core.errors import InvalidError
from orylunex.core.status import CATEGORIES
from orylunex.core.text import clean_optional, clean_required
from orylunex.projects.repository import ProjectRepository
from orylunex.tasks.fields import (
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
    check_dates,
    check_stays_in_project,
    check_type_rules,
    clean_tags,
)
from orylunex.tasks.models import Priority, Task, TaskPatch, TaskStatus, TaskType

# Statuses a user can set, per type. `missed` is set by the scheduler only.
# A milestone is a point in time: it is reached or not, never in progress or pending. A run is never pending: its
# schedule decides when the next one comes, and missed and skipped already say it did not happen.
USER_STATUSES = {
    TaskType.NORMAL: (TaskStatus.OPEN, TaskStatus.IN_PROGRESS, TaskStatus.PENDING, TaskStatus.DONE),
    TaskType.MILESTONE: (TaskStatus.OPEN, TaskStatus.DONE),
    TaskType.SCHEDULE: (TaskStatus.OPEN, TaskStatus.IN_PROGRESS, TaskStatus.DONE, TaskStatus.SKIPPED),
}


class StatusLeft(TypedDict, total=False):
    """The status a pending task comes back to: no field of an update, it follows from the status."""

    resume_status: TaskStatus | None
    resume_status_id: int | None


# Statuses a pending task returns to. A task that was done, or
# never had another status, returns to Open.
RESUMABLE_STATUSES = (TaskStatus.OPEN, TaskStatus.IN_PROGRESS)

# Fields of a run that belong to its schedule (a run's time is its `due_at`). Its project follows the schedule's:
# a run is never filed on its own.
RunFixedField = Literal["due", "start_date", "start_time", "due_time", "project_id"]
RUN_FIXED_FIELDS: tuple[RunFixedField, ...] = get_args(RunFixedField)
# Where a missed run may go: it can still be done late, or skipped, but not reopened (a schedule that marks its runs
# missed keeps at most one open run).
MISSED_RUN_STATUSES = (TaskStatus.DONE, TaskStatus.SKIPPED)


class TaskCleaner:
    """Reads projects and actors only, and writes nothing: a bad field leaves the task untouched."""

    def __init__(self, projects: ProjectRepository, actors: ActorRepository, today: Callable[[], date]):
        """`today`: the org's date."""
        self._projects = projects
        self._actors = actors
        self._today = today

    def apply(self, task: Task, changes: TaskPatch) -> Task:
        """`task` with `changes`, not yet written."""
        cleaned = changes.copy()
        if "title" in cleaned:
            cleaned["title"] = clean_required(cleaned["title"], "Title", MAX_TITLE_LENGTH)
        if "description" in cleaned:
            cleaned["description"] = clean_optional(cleaned["description"], "Description", MAX_DESCRIPTION_LENGTH)
        if "priority" in cleaned:
            cleaned["priority"] = Priority(cleaned["priority"])
        if "tags" in cleaned:
            cleaned["tags"] = clean_tags(cleaned["tags"] or [])
        if "status" in cleaned:
            cleaned["status"] = TaskStatus(cleaned["status"])
        if "project_id" in cleaned:
            cleaned["project_id"] = self.check_project(cleaned["project_id"])
            check_stays_in_project(task.project_id, cleaned["project_id"], "task")
        if "assignee_id" in cleaned:
            cleaned["assignee_id"] = self.check_assignee(cleaned["assignee_id"], task.assignee_id)
        self._resolve_status(task, cleaned)
        if (
            "status" in cleaned
            and cleaned["status"] != task.status
            and cleaned["status"] not in USER_STATUSES[task.type]
        ):
            raise InvalidError(f"A {task.type.value} task cannot be set to '{cleaned['status'].value}'")
        if task.status == TaskStatus.MISSED and cleaned.get("status", task.status) not in (
            TaskStatus.MISSED,
            *MISSED_RUN_STATUSES,
        ):
            raise InvalidError("A missed run can only be done late or skipped")
        left = self._settle_resume(task, cleaned)
        if task.type == TaskType.SCHEDULE:
            fixed = [name for name in RUN_FIXED_FIELDS if name in cleaned and cleaned[name] != getattr(task, name)]
            if fixed:
                raise InvalidError(
                    f"The {' and '.join(fixed)} of a run {'is' if len(fixed) == 1 else 'are'} set by its schedule"
                )
        # Clearing a date clears its time, unless the time is sent too (then the check below refuses it).
        if "start_date" in cleaned and cleaned["start_date"] is None and "start_time" not in cleaned:
            cleaned["start_time"] = None
        if "due" in cleaned and cleaned["due"] is None and "due_time" not in cleaned:
            cleaned["due_time"] = None
        check_dates(
            cleaned.get("start_date", task.start_date),
            cleaned.get("due", task.due),
            cleaned.get("start_time", task.start_time),
            cleaned.get("due_time", task.due_time),
        )

        updated = replace(task, **cleaned, **left)
        check_type_rules(updated)
        return updated

    def check_project(self, project_id: int | None) -> int | None:
        if project_id is not None and self._projects.get(project_id) is None:
            raise InvalidError(f"Project {project_id} not found")
        return project_id

    def check_assignee(self, actor_id: int | None, before: int | None = None) -> int | None:
        """`before`: whose task it is now; a disabled person keeps theirs, but is given no other."""
        if actor_id is None or actor_id == before:
            return actor_id
        actor = self._actors.get(actor_id)
        if actor is None:
            raise InvalidError(f"Actor {actor_id} not found")
        if actor.kind == ActorKind.HUMAN and actor.disabled_at is not None:
            raise InvalidError(f"{actor.name} is disabled: assign the task to someone else")
        return actor_id

    def _resolve_status(self, task: Task, cleaned: TaskPatch) -> None:
        """Settle `status` and `status_id` in `cleaned`. A `status_id` gives its
        category; a category alone (or joining a project) picks the category's default status, unless the
        category does not change. Tasks in Home and missed or skipped runs have no status_id."""
        project_id = cleaned.get("project_id", task.project_id)
        chosen = cleaned.pop("status_id", None)
        if chosen is not None:
            found = self._projects.status(chosen)
            if found is None or project_id is None or found.project_id != project_id:
                raise InvalidError(f"Status {chosen} is not a status of the task's project")
            category = TaskStatus(found.category)
            if "status" in cleaned and cleaned["status"] != category:
                raise InvalidError("status and status_id do not agree")
            cleaned["status"] = category
        status = cleaned.get("status", task.status)
        if project_id is None or status.value not in CATEGORIES:
            status_id = None
        elif chosen is not None:
            status_id = chosen
        elif status == task.status and project_id == task.project_id and task.status_id is not None:
            status_id = task.status_id
        else:
            status_id = self._projects.default_status_id(project_id, status.value)
        if status_id != task.status_id:
            cleaned["status_id"] = status_id

    def _settle_resume(self, task: Task, cleaned: TaskPatch) -> StatusLeft:
        """Settle `resume_on` in `cleaned`, and return what changes of the status to come back to: entering pending
        keeps the status left; a resume date needs a pending task and a day after today; leaving pending clears
        them all."""
        status = cleaned.get("status", task.status)
        resume_on = cleaned.get("resume_on", task.resume_on)
        if status != TaskStatus.PENDING:
            if cleaned.get("resume_on") is not None:
                raise InvalidError("Only a pending task can have a resume date")
            cleaned["resume_on"] = None
            return {"resume_status": None, "resume_status_id": None}
        left: StatusLeft = {}
        if task.status != TaskStatus.PENDING:
            kept = task.status in RESUMABLE_STATUSES
            left = {
                "resume_status": task.status if kept else None,
                "resume_status_id": task.status_id if kept else None,
            }
        # Checked only when it changes: a client sending back the stored date, once that day has come, edits fine.
        if resume_on != task.resume_on and resume_on is not None and resume_on <= self._today():
            raise InvalidError("The resume date must be after today")
        return left
