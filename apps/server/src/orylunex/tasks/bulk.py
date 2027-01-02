"""Changing several tasks at once, or moving them to the trash and back:
all of them or none. Each task goes through TaskService, so its rules, versions and history apply as to one."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from typing import TypedDict, get_type_hints

from orylunex.core.errors import InvalidError
from orylunex.core.patch import expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import search_key
from orylunex.tasks.fields import clean_tags
from orylunex.tasks.models import Priority, Task, TaskStatus
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.service import TaskService

MAX_BULK = 200  # mirrored in apps/web/src/shared/api/limits.ts (bulkTasks)


class BulkPatch(TypedDict, total=False):
    """The fields of TaskPatch that several tasks can be given at once."""

    status: TaskStatus
    priority: Priority
    due: date | None
    project_id: int | None
    assignee_id: int | None


class _Tags(TypedDict, total=False):
    tags: list[str]


BULK_FIELDS = frozenset(get_type_hints(BulkPatch))


@contextmanager
def _about(task_id: int) -> Iterator[None]:
    """Names the task a refusal is about. Not-found, version and other conflicts already name it."""
    try:
        yield
    except InvalidError as exc:
        raise InvalidError(f"Task {task_id}: {exc}") from exc


class BulkTaskService:
    def __init__(self, tasks: TaskRepository, task_service: TaskService):
        self._unit = tasks.atomic  # the transaction of each write (unit_of_work)
        self._task_service = task_service

    @unit_of_work
    def update(
        self,
        tasks: Sequence[tuple[int, int]],
        changes: BulkPatch,
        add_tags: Sequence[str] = (),
        remove_tags: Sequence[str] = (),
    ) -> list[Task]:
        """Gives each task, (id, version), the same `changes` (fields of BULK_FIELDS), adds and removes tags."""
        unknown = set(changes) - BULK_FIELDS
        if unknown:
            raise InvalidError(f"These fields cannot be changed on several tasks: {', '.join(sorted(unknown))}")
        if not changes and not add_tags and not remove_tags:
            raise InvalidError("No changes")
        added, removed = set(clean_tags(list(add_tags))), set(clean_tags(list(remove_tags), removing=True))
        if added & removed:
            raise InvalidError("A tag cannot be added and removed at once")
        updated = []
        # All done or none: a task blocked by another of them is not refused because of the order they come in.
        done = frozenset(task_id for task_id, _ in tasks) if changes.get("status") == TaskStatus.DONE else frozenset()
        with self._task_service.done_together(done):
            for task_id, version in tasks:
                updated.append(self._update_one(task_id, version, changes, added, removed))
        return updated

    def _update_one(self, task_id: int, version: int, changes: BulkPatch, added: set[str], removed: set[str]) -> Task:
        with _about(task_id):
            task = self._task_service.get(task_id)
            expect_version(task, version, f"Task {task_id}")
            # Compared as stored now: a tag stored before tags were normalized may differ in its form only.
            kept = {tag for tag in task.tags if search_key(tag) not in removed}
            tags = kept | (added - {search_key(tag) for tag in kept})
            own: _Tags = {"tags": sorted(tags)} if tags != set(task.tags) else {}
            if not changes and not own:  # its tags were already so: the task is left as it is
                return task
            return self._task_service.update(task_id, expected_version=version, **changes, **own)

    @unit_of_work
    def trash(self, tasks: Sequence[tuple[int, int]]) -> list[Task]:
        """Moves each task, (id, version), to the trash."""
        return [self._task_service.delete(task_id, expected_version=version) for task_id, version in tasks]

    @unit_of_work
    def restore(self, task_ids: Sequence[int]) -> list[Task]:
        """Takes the tasks out of the trash: the undo of `trash`."""
        return [self._task_service.restore(task_id) for task_id in task_ids]
