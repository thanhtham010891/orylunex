"""What an update of a task changed, as its history records it (EVENT_TYPES in history/models.py)."""

from datetime import date, time
from typing import Any

from orylunex.actors.models import actor_ref
from orylunex.actors.repository import ActorRepository
from orylunex.core.text import only_ticks
from orylunex.projects.models import project_ref, status_ref
from orylunex.projects.repository import ProjectRepository
from orylunex.tasks.models import Priority, Task, TaskStatus, time_text

# The stored fields an "updated" event records as {"from", "to"}.
DIFFED_FIELDS = ("title", "description", "priority", "due", "due_time", "start_date", "start_time", "tags", "status")


def _to_json(value: object) -> object:
    if isinstance(value, (Priority, TaskStatus)):
        return value.value
    if isinstance(value, time):
        return time_text(value)
    return value.isoformat() if isinstance(value, date) else value


class TaskChanges:
    """The `changes` of an "updated" event: the fields that differ, and the project, status and assignee by name
    as well as by id, so that the history still reads after they are renamed or deleted."""

    def __init__(self, projects: ProjectRepository, actors: ActorRepository):
        self._projects = projects
        self._actors = actors

    def __call__(self, before: Task, after: Task) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        for name in DIFFED_FIELDS:
            old, new = getattr(before, name), getattr(after, name)
            if old == new:
                continue
            # A description is up to 50,000 characters, rewritten by each tick of its task list: its lengths are kept.
            changes[name] = (
                {"from": len(old), "to": len(new), **({"ticked": True} if only_ticks(old, new) else {})}
                if name == "description"
                else {"from": _to_json(old), "to": _to_json(new)}
            )
        if before.resume_on != after.resume_on and after.status == TaskStatus.PENDING:
            changes["resume_on"] = {"from": _to_json(before.resume_on), "to": _to_json(after.resume_on)}
        if before.status_id != after.status_id:
            changes["status_name"] = {
                "from": status_ref(self._projects.status(before.status_id) if before.status_id else None),
                "to": status_ref(self._projects.status(after.status_id) if after.status_id else None),
            }
        if before.project_id != after.project_id:
            changes["project"] = {
                "from": project_ref(self._projects.get(before.project_id) if before.project_id else None),
                "to": project_ref(self._projects.get(after.project_id) if after.project_id else None),
            }
        if before.assignee_id != after.assignee_id:
            changes["assignee"] = {
                "from": actor_ref(self._actors.get(before.assignee_id) if before.assignee_id else None),
                "to": actor_ref(self._actors.get(after.assignee_id) if after.assignee_id else None),
            }
        return changes
