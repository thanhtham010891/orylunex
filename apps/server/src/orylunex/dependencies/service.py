"""Business rules of "blocked by" links between tasks."""

import builtins
from collections.abc import Callable, Collection, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.repository import unit_of_work
from orylunex.dependencies.repository import DependencyRepository
from orylunex.history.repository import EventRepository
from orylunex.tasks.lookup import active_task, task_ref
from orylunex.tasks.models import Task, TaskType
from orylunex.tasks.repository import TaskRepository

MAX_BLOCKERS_PER_TASK = 20
MAX_BLOCKING_LISTED = 50
"""How many of the tasks a task blocks are listed, the newest links first; a task may block any number."""


class DependencyNotFoundError(NotFoundError):
    pass


class DependencyExistsError(ConflictError):
    code = "dependency_exists"


class DependencyCycleError(ConflictError):
    code = "dependency_cycle"


OUTSIDE_CYCLE = "this dependency would create a cycle through a task in another project"
OUTSIDE_BLOCKER = "a task in another project blocks it and is not finished"

_visible: ContextVar[frozenset[int] | None] = ContextVar("visible_projects", default=None)
"""The projects whose tasks a refusal may name (None: every one), set by `DependencyService.visible_to`."""


class BlockedTaskError(ConflictError):
    """A task cannot be completed while one of its blockers is open, nor a done task get an open blocker.
    `data["blockers"]` lists them."""

    code = "blocked"


class DependencyService:
    """ "Blocked by" links between tasks. A task cannot be completed while an active blocker is not done.

    Links never form a cycle, trashed tasks included (they can be restored). A trashed blocker does not
    block; its links come back with it on restore and disappear when it is purged. Link changes are
    recorded in the history of the blocked task and do not bump its version. `change_guards` refuse a change of the
    links of a task (e.g. while its code is merged); `link_hooks` are told of each: the task, its blocker."""

    def __init__(
        self,
        dependencies: DependencyRepository,
        tasks: TaskRepository,
        events: EventRepository,
        clock: Clock = utcnow,
        *,
        change_guards: Iterable[Callable[[Task], None]] = (),
        link_hooks: Iterable[Callable[[Task, Task], None]] = (),
    ):
        self._dependencies = dependencies
        self._change_guards = tuple(change_guards)
        self._link_hooks = tuple(link_hooks)
        self._unit = dependencies.atomic  # the transaction of each write (unit_of_work)
        self._tasks = tasks
        self._events = events
        self._clock = clock

    def _active_task(self, task_id: int) -> Task:
        return active_task(self._tasks, task_id)

    @contextmanager
    def visible_to(self, projects: frozenset[int]) -> Iterator[None]:
        """Within it, refusals name only the tasks of `projects`, and the walks that find a cycle say when it goes
        through a task of another project without naming it: an agent reads them, and reaches only its projects."""
        token = _visible.set(projects)
        try:
            yield
        finally:
            _visible.reset(token)

    def check_not_blocked(self, task: Task, done_with: Collection[int] = ()) -> None:
        """Completion guard of TaskService: refuse while an active blocker is not done, unless it is marked done in
        the same change (`done_with`). The message names the blockers by id only, and those of the visible projects
        only (`visible_to`); `data["blockers"]` has their titles."""
        if task.id is None:  # not saved yet: nothing can block it
            return
        open_blockers = [b for b in self._dependencies.blockers(task.id) if b.is_open and b.id not in done_with]
        if not open_blockers:
            return
        visible = _visible.get()
        named = [b for b in open_blockers if visible is None or b.project_id in visible]
        hidden = len(named) < len(open_blockers)
        if not named:
            raise BlockedTaskError(OUTSIDE_BLOCKER, blockers=[])
        ids = ", ".join(f"#{b.id}" for b in named)
        raise BlockedTaskError(
            f"Task {task.id} is blocked by unfinished task(s): {ids}" + (f", and {OUTSIDE_BLOCKER}" if hidden else ""),
            blockers=[task_ref(b) for b in named],
        )

    def blocker_counts(self, task_ids: Iterable[int]) -> dict[int, dict[str, int]]:
        """{task_id: {"total": active blockers, "open": active blockers not done}} for those of `task_ids` that
        have any."""
        return self._dependencies.blocker_counts(task_ids)

    def list(self, task_id: int) -> tuple[list[Task], list[Task]]:
        """(tasks blocking `task_id`, the newest MAX_BLOCKING_LISTED tasks blocked by `task_id`), active tasks only."""
        self._active_task(task_id)
        return self._dependencies.blockers(task_id), self._dependencies.newest_dependents(task_id, MAX_BLOCKING_LISTED)

    def blocking_within(
        self, task_id: int, projects: frozenset[int], limit: int
    ) -> tuple[builtins.list[Task], int, int]:
        """The newest `limit` active tasks of `projects` that `task_id` blocks, how many of `projects` it blocks,
        and how many elsewhere (Home included)."""
        inside, outside = self._dependencies.count_dependents_within(task_id, projects)
        return self._dependencies.newest_dependents_within(task_id, projects, limit), inside, outside

    def outside_counts(
        self, task_ids: Iterable[int], projects: frozenset[int]
    ) -> tuple[dict[int, int], dict[int, int]]:
        """For those of `task_ids` that have any: how many active tasks of other projects than `projects` (Home
        included) block each, and how many each blocks."""
        return self._dependencies.outside_counts(task_ids, projects)

    def count_blocking(self, task_id: int) -> int:
        """How many active tasks `task_id` blocks, all of them (list gives the newest only)."""
        return self._dependencies.count_dependents(task_id)

    @unit_of_work
    def add(self, task_id: int, blocked_by_id: int) -> Task:
        """Make `task_id` blocked by `blocked_by_id`. Returns the blocking task."""
        task = self._active_task(task_id)
        if blocked_by_id == task_id:
            raise InvalidError("A task cannot be blocked by itself")
        blocker = self._tasks.get(blocked_by_id)
        if blocker is None or blocker.in_trash:
            raise InvalidError(f"Task {blocked_by_id} not found")
        if TaskType.SCHEDULE in (task.type, blocker.type):
            raise InvalidError("Runs of a schedule cannot have dependencies")
        if self._dependencies.exists(task_id, blocked_by_id):
            raise DependencyExistsError(f"Task {task_id} is already blocked by task {blocked_by_id}")
        if self._dependencies.count_blockers(task_id, _visible.get()) >= MAX_BLOCKERS_PER_TASK:
            raise InvalidError(f"A task can be blocked by at most {MAX_BLOCKERS_PER_TASK} tasks")
        if self._dependencies.reaches(blocked_by_id, task_id):
            visible = _visible.get()
            if visible is not None and not self._dependencies.reaches_within(blocked_by_id, task_id, visible):
                raise DependencyCycleError(OUTSIDE_CYCLE)
            raise DependencyCycleError(
                f"Task {blocked_by_id} already depends on task {task_id}; the link would create a cycle"
            )
        if task.done and blocker.is_open:
            # A task cannot be Done until its blockers are.
            raise BlockedTaskError(
                f"Task {task_id} is done: it cannot be blocked by unfinished task #{blocked_by_id}; reopen it first",
                blockers=[task_ref(blocker)],
            )
        self._check_change(task, blocker)
        now = self._clock()
        with self._dependencies.atomic():
            self._dependencies.add(task_id, blocked_by_id, now)
            self._tasks.touch(task_id, now)
            self._events.add(task_id, "dependency_added", {"task": task_ref(blocker)}, now)
            self._changed(task, blocker)
        return blocker

    def _check_change(self, *tasks: Task) -> None:
        for guard in self._change_guards:
            for task in tasks:
                guard(task)

    def _changed(self, task: Task, blocker: Task) -> None:
        for hook in self._link_hooks:
            hook(task, blocker)

    @unit_of_work
    def remove(self, task_id: int, blocked_by_id: int) -> None:
        task, blocker = self._active_task(task_id), self._tasks.get(blocked_by_id)
        self._check_change(*(t for t in (task, blocker) if t is not None))
        now = self._clock()
        with self._dependencies.atomic():
            if not self._dependencies.delete(task_id, blocked_by_id):
                raise DependencyNotFoundError(f"Task {task_id} is not blocked by task {blocked_by_id}")
            self._tasks.touch(task_id, now)
            ref = task_ref(blocker) if blocker else {"id": blocked_by_id, "title": None}
            self._events.add(task_id, "dependency_removed", {"task": ref}, now)
            if blocker is not None:
                self._changed(task, blocker)
