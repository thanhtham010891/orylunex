"""Business rules of tasks: optimistic locking, status changes and trash. The reads (lists, history,
the trash list) are in tasks/queries.py; the checks of each field in tasks/fields.py, and what an update
makes of them in tasks/cleaning.py."""

from collections.abc import Callable, Collection, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any, Unpack, get_type_hints

from orylunex.actors.repository import ActorRepository
from orylunex.core.busy import Turns
from orylunex.core.clock import OrgTime
from orylunex.core.errors import ConflictError, InvalidError, VersionConflictError
from orylunex.core.patch import changed_by_someone, check_fields, expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_optional, clean_required
from orylunex.core.trash import Retention, purge_in_batches
from orylunex.history.repository import EventRepository
from orylunex.projects.repository import ProjectRepository
from orylunex.tasks.changes import TaskChanges
from orylunex.tasks.cleaning import TaskCleaner
from orylunex.tasks.fields import (
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
    check_dates,
    check_type_rules,
    clean_tags,
)
from orylunex.tasks.lookup import TaskNotFoundError, active_task
from orylunex.tasks.models import Priority, Task, TaskPatch, TaskStatus, TaskType
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.resume import resumed

TASK_UPDATABLE_FIELDS = frozenset(get_type_hints(TaskPatch))
# Types a user can create through TaskService (runs are created by their schedule).
CREATABLE_TYPES = (TaskType.NORMAL, TaskType.MILESTONE)

CompletionGuard = Callable[[Task, Collection[int]], None]
"""Called before a task is marked done, with the stored task and the ids of the tasks marked done with it in the same
change (they count as done: all of them are saved, or none); raises to refuse it."""

_done_together: ContextVar[frozenset[int]] = ContextVar("done_together", default=frozenset())

CompletionHook = Callable[[Task, datetime], None]
"""Called inside the transaction that closes a task (unfinished → done or skipped), with the task about
to be saved (it may change it)."""

# Tasks deleted for good per transaction (core/trash.py): a batch, with ten events of history a task, takes a tenth of a
# second.
PURGE_BATCH = 100
# Pending tasks resumed per transaction: each with its history event.
RESUME_BATCH = 200


AssignmentHook = Callable[[Task], None]
"""Called inside the transaction that assigns a task to someone else, or to nobody, with the task as saved."""


class ScheduleRunError(ConflictError):
    """The action applies to the whole schedule, not to one of its runs (e.g. trash: skip the run instead)."""

    code = "schedule_run"

    def __init__(self, task: "Task", action: str):
        super().__init__(
            f"Task {task.id} is run #{task.run_no} of schedule {task.schedule_id}: {action}",
            schedule_id=task.schedule_id,
        )


class TaskService:
    """Tasks of the user. Features plug in through `completion_guards` (e.g. open blockers), `completion_hooks` (e.g.
    the next run of a schedule), `assignment_hooks` (e.g. what waited for its last assignee), `change_guards` (refuse
    any edit or trashing of a task, e.g. while its code is merged), `trash_hooks` (e.g. what waited for the task),
    `back_hooks` (a task reopened, restored or put in a project, as it is then) and `trash_emptiers` (other kinds of
    item kept in the same trash, e.g. schedules: emptied after the tasks, of what was trashed before the moment they
    are given)."""

    def __init__(
        self,
        tasks: TaskRepository,
        projects: ProjectRepository,
        events: EventRepository,
        actors: ActorRepository,
        *,
        org_time: OrgTime,
        trash_retention_days: Callable[[], int],
        completion_guards: Iterable[CompletionGuard] = (),
        completion_hooks: Iterable[CompletionHook] = (),
        assignment_hooks: Iterable[AssignmentHook] = (),
        change_guards: Iterable[Callable[[Task], None]] = (),
        trash_hooks: Iterable[Callable[[Task], None]] = (),
        back_hooks: Iterable[Callable[[Task], None]] = (),
        trash_emptiers: Iterable[Callable[[datetime], int]] = (),
    ):
        self._tasks = tasks
        self._unit = tasks.atomic  # the transaction of each write (unit_of_work)
        self._projects = projects
        self._events = events
        self._changes = TaskChanges(projects, actors)
        self._cleaner = TaskCleaner(projects, actors, self.today)
        self._org_time = org_time
        self._clock = org_time.clock
        self._trash = Retention(trash_retention_days, org_time.clock)
        self._completion_guards = tuple(completion_guards)
        self._completion_hooks = tuple(completion_hooks)
        self._assignment_hooks = tuple(assignment_hooks)
        self._change_guards = tuple(change_guards)
        self._trash_hooks = tuple(trash_hooks)
        self._back_hooks = tuple(back_hooks)
        self._trash_emptiers = tuple(trash_emptiers)

    def today(self) -> date:
        """The org's date: when a pending task returns (`resume_on`)."""
        return self._org_time.today()

    # ---------------- CRUD ----------------

    @unit_of_work
    def add(
        self,
        title: str,
        priority: Priority = Priority.MEDIUM,
        due: date | None = None,
        tags: list[str] | None = None,
        description: str = "",
        project_id: int | None = None,
        start_date: date | None = None,
        type: TaskType = TaskType.NORMAL,
        start_time: time | None = None,
        due_time: time | None = None,
        assignee_id: int | None = None,
    ) -> Task:
        type = TaskType(type)
        if type not in CREATABLE_TYPES:
            raise InvalidError(f"Tasks of type '{type.value}' cannot be created here")
        now = self._clock()
        check_dates(start_date, due, start_time, due_time)
        task = Task(
            id=None,
            title=clean_required(title, "Title", MAX_TITLE_LENGTH),
            description=clean_optional(description, "Description", MAX_DESCRIPTION_LENGTH),
            priority=Priority(priority),
            due=due,
            tags=clean_tags(tags or []),
            project_id=self._cleaner.check_project(project_id),
            status_id=self._projects.default_status_id(project_id, TaskStatus.OPEN.value) if project_id else None,
            created_at=now,
            updated_at=now,
            start_date=start_date,
            start_time=start_time,
            due_time=due_time,
            type=type,
            assignee_id=self._cleaner.check_assignee(assignee_id),
        )
        check_type_rules(task)
        with self._tasks.atomic():
            saved = self._tasks.add(task)
            self._events.add(saved.stored_id, "created", {"title": saved.title}, now)
        return saved

    def get(self, task_id: int) -> Task:
        """An active task. Tasks in the trash are treated as not found."""
        return active_task(self._tasks, task_id)

    def _read_to_write(self, task_id: int, expected_version: int | None) -> Task:
        task = self.get(task_id)
        expect_version(task, expected_version, f"Task {task_id}")
        for guard in self._change_guards:
            guard(task)
        return task

    def _write(self, before: Task, after: Task, events: list[tuple[str, dict[str, Any]]]) -> Task:
        """Persist `after` if `before` is still the stored version, and record the history events."""
        if after.updated_at is None:
            raise RuntimeError("A task is written with its updated_at")
        content_changed = any(
            getattr(before, name) != getattr(after, name) for name in ("title", "description", "tags")
        )
        with self._tasks.atomic():
            if not self._tasks.update(after, expected_version=before.version, content_changed=content_changed):
                raise changed_by_someone(f"Task {before.id}", self._tasks.get(before.stored_id))
            for event, changes in events:
                self._events.add(before.stored_id, event, changes, after.updated_at)
        if content_changed and after.type == TaskType.SCHEDULE:
            stored = self._tasks.get(before.stored_id)  # the run may now have its own copy of the content
            if stored is not None:
                return stored
        return replace(after, version=before.version + 1)

    @unit_of_work
    def update(self, /, task_id: int, expected_version: int | None = None, **changes: Unpack[TaskPatch]) -> Task:
        """Partially update a task. Only keys present in `changes` are modified.

        With `expected_version`, the update is refused (VersionConflictError) if the task has changed since.
        An update that changes nothing is a no-op: no new version, no history event.
        """
        check_fields(changes, TASK_UPDATABLE_FIELDS)

        task = self._read_to_write(task_id, expected_version)
        updated = self._cleaner.apply(task, changes)
        events: list[tuple[str, dict[str, Any]]] = []
        diff = self._changes(task, updated)
        if diff:
            events.append(("updated", diff))
        if not events:
            return task
        now = self._clock()
        updated = replace(updated, updated_at=now)
        if updated.status != task.status:
            updated = replace(updated, completed_at=None if updated.is_open else now)
        if updated.is_open or not task.is_open:  # not a closing: no completion hooks
            if updated.done and not task.done:
                self._check_completion(task)
            return self._saved(task, updated, events)

        if updated.done:
            self._check_completion(task)
        with self._tasks.atomic():
            for hook in self._completion_hooks:
                hook(updated, now)
            return self._saved(task, updated, events)

    def _saved(self, task: Task, updated: Task, events: list[tuple[str, dict[str, Any]]]) -> Task:
        """The update written, then the hooks of its new assignee, in the caller's transaction."""
        saved = self._write(task, updated, events)
        if saved.assignee_id != task.assignee_id:
            for hook in self._assignment_hooks:
                hook(saved)
        if saved.project_id != task.project_id or (saved.is_open and not task.is_open):
            self._is_back(saved)
        return saved

    def _is_back(self, task: Task) -> None:
        for hook in self._back_hooks:
            hook(task)

    @unit_of_work
    def hand_over(self, project_id: int, from_id: int, to_id: int | None) -> int:
        """Assigns the unfinished tasks of an actor in a project to another one (None: nobody), each with its history
        event. Returns how many."""
        ids = self._tasks.unfinished_of(project_id, from_id)
        for task_id in ids:
            self.update(task_id, assignee_id=to_id)
        return len(ids)

    def resume_due(self) -> int:
        """Return the pending tasks whose resume date has come to the status they left, each with a history event,
        RESUME_BATCH at a time, each batch in its own transaction: many tasks due on one day never hold the write lock
        for seconds. Run by the scheduler loop, and once at start so that days the server was off are caught up. A
        task changed by someone meanwhile is left for the next pass. Returns how many resumed."""
        today, after, count, turns = self.today(), 0, 0, Turns()
        while True:
            with self._unit():
                due = self._tasks.to_resume(today, after=after, limit=RESUME_BATCH)
                count += sum(self._resume(task) for task in due)
            if len(due) < RESUME_BATCH:
                return count
            after = due[-1].id or 0  # past the ones left for the next pass too
            turns.rest()

    def _resume(self, task: Task) -> int:
        after = resumed(task, self._projects, self._clock())
        try:
            self._write(task, after, [("updated", {**self._changes(task, after), "resumed": True})])
        except VersionConflictError:
            return 0
        return 1

    def _check_completion(self, task: Task) -> None:
        for guard in self._completion_guards:
            guard(task, _done_together.get())

    @contextmanager
    def done_together(self, task_ids: Collection[int]) -> Iterator[None]:
        """Within it, the tasks `task_ids` are marked done in one change, all or none (e.g. several tasks at once): a
        task blocked by another of them is not refused, whichever comes first."""
        token = _done_together.set(frozenset(task_ids))
        try:
            yield
        finally:
            _done_together.reset(token)

    @unit_of_work
    def complete(self, task_id: int) -> Task:
        return self.update(task_id, status=TaskStatus.DONE)

    @unit_of_work
    def reopen(self, task_id: int) -> Task:
        return self.update(task_id, status=TaskStatus.OPEN)

    # ---------------- trash ----------------

    @unit_of_work
    def delete(self, task_id: int, expected_version: int | None = None) -> Task:
        """Move a task to the trash. It can be restored until it is purged. Runs go with their schedule."""
        task = self._read_to_write(task_id, expected_version)
        if task.type == TaskType.SCHEDULE:
            raise ScheduleRunError(task, "skip it, or delete the schedule")
        for hook in self._trash_hooks:
            hook(task)
        now = self._clock()
        return self._write(task, replace(task, deleted_at=now, updated_at=now), [("trashed", {})])

    def _get_trashed(self, task_id: int) -> Task:
        task = self._tasks.get(task_id)
        if task is None or not self._trash.holds(task.deleted_at):
            raise TaskNotFoundError(f"Task {task_id} is not in the trash")
        if task.type == TaskType.SCHEDULE:
            raise ScheduleRunError(task, "it is in the trash with its schedule")
        return task

    @unit_of_work
    def restore(self, task_id: int) -> Task:
        task = self._get_trashed(task_id)
        restored = self._write(task, replace(task, deleted_at=None, updated_at=self._clock()), [("restored", {})])
        self._is_back(restored)
        return restored

    @unit_of_work
    def purge(self, task_id: int) -> None:
        """Permanently delete a task that is in the trash."""
        self._get_trashed(task_id)
        self._tasks.delete(task_id)

    def empty_trash(self) -> int:
        """Permanently delete everything in the trash: the tasks and the other kinds of item, in batches. What is
        trashed after it began stays, and a failure leaves what its batches had not reached."""
        before = self._clock() + timedelta.resolution  # what was trashed at this very moment goes too
        return self._purge(before) + sum(empty(before) for empty in self._trash_emptiers)

    def _purge(self, before: datetime) -> int:
        """Permanently delete the tasks trashed before `before`, PURGE_BATCH at a time, each batch whole and in its own
        transaction."""
        return purge_in_batches(self._unit, lambda: self._tasks.delete_trashed(before, PURGE_BATCH))

    def purge_expired(self) -> int:
        """Permanently delete tasks that have been in the trash longer than the retention period."""
        return self._purge(self._trash.since())
