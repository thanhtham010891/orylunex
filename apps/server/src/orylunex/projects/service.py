"""Business rules of projects: validation, unique names, deletion policy."""

import builtins
import sqlite3
from collections.abc import Callable, Collection, Iterable
from dataclasses import replace
from datetime import datetime
from typing import Any, Unpack, get_type_hints

from orylunex.core.acting import current
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import DuplicateNameError, InvalidError, NotFoundError
from orylunex.core.patch import changed_by_someone, check_fields, expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_optional, clean_required
from orylunex.history.models import MAX_HISTORY_PAGE, BriefTexts, ProjectEvent
from orylunex.history.repository import EventRepository
from orylunex.projects.models import (
    Project,
    ProjectPatch,
    ProjectStatus,
    clean_code,
    code_from_name,
    project_ref,
    status_ref,
)
from orylunex.projects.repository import ProjectRepository
from orylunex.projects.statuses import clean_color, clean_status_list

MAX_PROJECT_NAME_LENGTH = 50
# As long as a task's description (tasks/fields.py).
MAX_PROJECT_DESCRIPTION_LENGTH = 50000
PROJECT_UPDATABLE_FIELDS = frozenset(get_type_hints(ProjectPatch))


class ProjectNotFoundError(NotFoundError):
    pass


class TextNotKeptError(NotFoundError):
    pass


class DuplicateCodeError(DuplicateNameError):
    """A code is refused like a name: 409 `duplicate_name`, with `field: "code"` so a form knows which field."""

    def __init__(self, message: str):
        super().__init__(message, field="code")


class ProjectService:
    """Business rules for projects: validation, unique names, deletion policy."""

    def __init__(
        self,
        projects: ProjectRepository,
        events: EventRepository,
        clock: Clock = utcnow,
    ):
        self._projects = projects
        self._unit = projects.atomic  # the transaction of each write (unit_of_work)
        self._events = events
        self._clock = clock
        self.delete_hooks: list[Callable[[int, dict[str, Any] | None, datetime], None]] = []
        """Each puts away what else the project holds (its wiki), in the transaction that deletes it (services.py)."""
        self.stay_guards: list[Callable[[int], None]] = []
        """Each refuses, in the transaction, that a project is deleted or gets another code (services.py)."""

    def list(self) -> list[Project]:
        return self._projects.list()

    def many(self, project_ids: Iterable[int]) -> builtins.list[Project]:
        """The projects with these ids (missing ones left out)."""
        return self._projects.many(project_ids)

    def task_counts(
        self, project_id: int | None = None, *, among: Collection[int] | None = None, hidden: Collection[int] = ()
    ) -> dict[int, dict[str, int]]:
        """The task counts of every project, only of `project_id`, or only of the projects `among`, without the tasks
        `hidden`."""
        return self._projects.task_counts(project_id, among=among, hidden=hidden)

    def get(self, project_id: int) -> Project:
        project = self._projects.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"Project {project_id} not found")
        return project

    def _check_unique(self, name: str, own_id: int | None = None) -> None:
        existing = self._projects.find_by_name(name, except_id=own_id)
        if existing is not None:
            raise DuplicateNameError(f'A project named "{existing.name}" already exists')

    def _check_code(self, code: str, own_id: int | None = None) -> None:
        existing = self._projects.find_by_code(code, except_id=own_id)
        if existing is not None:
            raise DuplicateCodeError(f'The code {code} is already the code of the project "{existing.name}"')

    def by_code(self, code: str) -> Project:
        """The project of this code, in any case."""
        project = self._projects.find_by_code(code.strip())
        if project is None:
            raise ProjectNotFoundError(f"Project {code.strip().upper()} not found")
        return project

    def status_projects(self, status_ids: Iterable[int]) -> dict[int, int]:
        """{status id: its project's id} of those of `status_ids` that exist."""
        return self._projects.status_projects(status_ids)

    def status_categories(self, status_ids: Iterable[int]) -> dict[int, str]:
        """{status id: its category} of those of `status_ids` that exist."""
        return self._projects.status_categories(status_ids)

    @staticmethod
    def _refused(exc: sqlite3.IntegrityError, project: Project) -> DuplicateNameError:
        """The unique index is the last line of defence: two requests at once got past the checks."""
        if "code" in str(exc):
            return DuplicateCodeError(f"The code {project.code} is already a project's code")
        return DuplicateNameError(f'A project named "{project.name}" already exists')

    @unit_of_work
    def add(self, name: str, description: str = "", color: str = "indigo", code: str | None = None) -> Project:
        """A new project; without `code`, one is made from its name."""
        name = clean_required(name, "Name", MAX_PROJECT_NAME_LENGTH)
        description = clean_optional(description, "Description", MAX_PROJECT_DESCRIPTION_LENGTH)
        color = clean_color(color)
        self._check_unique(name)
        if code is not None:
            code = clean_code(code)
            self._check_code(code)
        else:
            code = code_from_name(name, lambda c: self._projects.find_by_code(c) is not None)
        now = self._clock()
        project = Project(
            id=None,
            name=name,
            description=description,
            color=color,
            code=code,
            created_at=now,
            updated_at=now,
            description_updated_at=now,
        )
        try:
            added = self._projects.add(project)
        except sqlite3.IntegrityError as exc:
            raise self._refused(exc, project) from exc
        if added.description and added.id is not None:
            self._brief_changed(added.id, "", added.description, now)
        return added

    @unit_of_work
    def update(
        self, /, project_id: int, expected_version: int | None = None, **changes: Unpack[ProjectPatch]
    ) -> Project:
        """Partially update a project; refused with VersionConflictError if `expected_version` is outdated."""
        check_fields(changes, PROJECT_UPDATABLE_FIELDS)

        project = self.get(project_id)
        expect_version(project, expected_version, f"Project {project_id}")

        cleaned = changes.copy()
        if "name" in cleaned:
            cleaned["name"] = clean_required(cleaned["name"], "Name", MAX_PROJECT_NAME_LENGTH)
            if cleaned["name"] != project.name:  # older projects may clash already: they stay editable
                self._check_unique(cleaned["name"], own_id=project_id)
        if "description" in cleaned:
            cleaned["description"] = clean_optional(
                cleaned["description"], "Description", MAX_PROJECT_DESCRIPTION_LENGTH
            )
        if "color" in cleaned:
            cleaned["color"] = clean_color(cleaned["color"])
        if "code" in cleaned:
            cleaned["code"] = clean_code(cleaned["code"])
            if cleaned["code"] != project.code:
                self._check_stays(project_id)
                self._check_code(cleaned["code"], own_id=project_id)

        updated = replace(project, **cleaned)
        if all(getattr(updated, k) == getattr(project, k) for k in cleaned):
            return project
        now = self._clock()
        updated = replace(updated, updated_at=now)
        if updated.description != project.description:
            updated = replace(updated, description_updated_at=now)
        try:
            ok = self._projects.update(updated, expected_version=project.version)
        except sqlite3.IntegrityError as exc:
            raise self._refused(exc, updated) from exc
        if not ok:
            raise changed_by_someone(f"Project {project_id}", self._projects.get(project_id))
        if updated.description != project.description:
            self._brief_changed(project_id, project.description, updated.description, now)
        return replace(updated, version=project.version + 1)

    def _brief_changed(self, project_id: int, before: str, after: str, at: datetime) -> None:
        """Records who changed the description, with its lengths and the text it replaced: the new one is the project's.
        A change an agent proposed names the person who agreed to it, who is acting while it is made."""
        changes: dict[str, Any] = {"description": {"from": len(before), "to": len(after)}}
        now = current()
        if now is not None and now.actor is not None and now.actor["id"] != self._events.actor_id:
            changes["agreed_by"] = now.actor
        self._events.add_brief_change(project_id, changes, before, at)

    def history(self, project_id: int, limit: int = 50, offset: int = 0) -> tuple[builtins.list[ProjectEvent], int]:
        """Who changed the project's description, paused its agents or resumed them, and when, newest first, and how
        many such events there are in all."""
        if not 1 <= limit <= MAX_HISTORY_PAGE or offset < 0:
            raise InvalidError(f"limit must be 1..{MAX_HISTORY_PAGE} and offset >= 0")
        with self._projects.snapshot():
            self.get(project_id)
            return (
                self._events.list_for_project(project_id, limit, offset),
                self._events.count_for_project(project_id),
            )

    def brief_texts(self, project_id: int, event_id: int) -> BriefTexts:
        """The description before and after one change of it. Each change keeps the text it replaced, so the text after
        it is the one the next change replaced, or today's. An older version of the app records a change without its
        text: then what came after the change before that one is not known."""
        with self._projects.snapshot():
            project = self.get(project_id)
            before = self._events.brief_before(project_id, event_id)
            if before is None:
                raise TextNotKeptError(f"Project {project_id} keeps no old description of the change {event_id}")
            following = self._events.next_brief_change(project_id, event_id)
            if following is None:
                return BriefTexts(before, project.description)
            return BriefTexts(before, self._events.brief_before(project_id, following))

    def last_brief_change(self, project_id: int) -> ProjectEvent | None:
        """The latest change of the project's description, if any was recorded."""
        found = self._events.list_for_project(project_id, 1, type="brief_changed")
        return found[0] if found else None

    @unit_of_work
    def set_agents_paused(self, project_id: int, paused: bool, expected_version: int | None = None) -> Project:
        """Pauses the project's agents (they only read there) or resumes them; nothing changes if it already is."""
        project = self.get(project_id)
        expect_version(project, expected_version, f"Project {project_id}")
        if (project.agents_paused_at is not None) == paused:
            return project
        now = self._clock()
        at = now if paused else None
        if not self._projects.set_paused(project_id, project.version, at, now):
            raise changed_by_someone(f"Project {project_id}", self._projects.get(project_id))
        self._events.add_for_project(project_id, "agents_paused" if paused else "agents_resumed", {}, now)
        return replace(project, agents_paused_at=at, updated_at=now, version=project.version + 1)

    # ---------------- statuses ----------------

    def statuses_of(self, project_ids: Iterable[int]) -> builtins.list[ProjectStatus]:
        """Statuses of these projects, by project, in display order."""
        return self._projects.statuses_of(project_ids)

    def statuses(self, project_id: int | None = None) -> builtins.list[ProjectStatus]:
        """Statuses of a project, in display order (all projects' when `project_id` is None)."""
        if project_id is not None:
            self.get(project_id)
        return self._projects.statuses(project_id)

    def status_usage(self, project_id: int) -> dict[int, int]:
        """{status_id: number of tasks}, trash included: what deleting a status would move."""
        self.get(project_id)
        return self._projects.status_usage(project_id)

    @unit_of_work
    def set_statuses(
        self, /, project_id: int, expected_version: int | None, items: builtins.list[dict[str, Any]]
    ) -> Project:
        """Replace the project's statuses. Items with an `id` keep that status (new name, color, order), the
        others are added, statuses left out are deleted: their tasks, trash included, move to the first
        remaining status of the same category, each with a history event (the category does not change, so
        no completion rule runs). Refused with VersionConflictError if `expected_version` is outdated."""
        project = self.get(project_id)
        expect_version(project, expected_version, f"Project {project_id}")
        current = self._projects.statuses(project_id)
        statuses = clean_status_list(items, project_id, {s.id: s for s in current if s.id is not None})
        if [(s.id, s.name, s.color, s.category, s.position) for s in statuses] == [
            (s.id, s.name, s.color, s.category, s.position) for s in current
        ]:
            return project

        kept = {s.id for s in statuses}
        removed = {s.id: s for s in current if s.id is not None and s.id not in kept}  # stored ones have an id
        # Each removed status gives its tasks to the first status left in its category.
        moves = {i: next(n for n, t in enumerate(statuses) if t.category == s.category) for i, s in removed.items()}
        now = self._clock()
        updated = replace(project, updated_at=now)
        with self._projects.atomic():
            moved_tasks = {i: self._projects.task_ids_in_status(i) for i in removed}
            ids = self._projects.replace_statuses(updated, project.version, statuses, moves)
            if ids is None:
                raise changed_by_someone(f"Project {project_id}", self._projects.get(project_id))
            for status_id, status in removed.items():
                target = replace(statuses[moves[status_id]], id=ids[moves[status_id]])
                change = {"status_name": {"from": status_ref(status), "to": status_ref(target)}}
                self._events.add_to_tasks(moved_tasks[status_id], "updated", change, now)
        return replace(updated, version=project.version + 1)

    def _check_stays(self, project_id: int) -> None:
        for guard in self.stay_guards:
            guard(project_id)

    @unit_of_work
    def delete(self, project_id: int) -> None:
        """Delete a project. Its tasks and schedules (a schedule with all its runs) move to the trash: a task
        never leaves its project otherwise. Restored later, they land in Home.
        Each affected task and schedule gets a history event; runs trashed with their schedule do not."""
        project = self.get(project_id)
        self._check_stays(project_id)
        now = self._clock()
        ref = project_ref(project)
        with self._projects.atomic():
            task_ids = self._projects.active_task_ids(project_id, runs=False)
            schedule_ids = self._projects.active_schedule_ids(project_id)
            for hook in self.delete_hooks:
                hook(project_id, ref, now)
            if not self._projects.delete(project_id, now=now):
                raise ProjectNotFoundError(f"Project {project_id} not found")
            trashed = {"reason": "project_deleted", "project": ref}
            self._events.add_to_tasks(task_ids, "trashed", trashed, now)
            for schedule_id in schedule_ids:
                self._events.add_for_schedule(schedule_id, "trashed", trashed, now)
