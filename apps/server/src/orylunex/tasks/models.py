from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import StrEnum
from typing import Any, Literal, TypedDict

from orylunex.core.repository import not_among
from orylunex.core.status import UNFINISHED


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskType(StrEnum):
    NORMAL = "normal"
    SCHEDULE = "schedule"  # a run of a schedule
    MILESTONE = "milestone"


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    PENDING = "pending"  # waiting (for a customer, a vendor, a decision) or on hold: still unfinished
    DONE = "done"
    MISSED = "missed"  # runs only: a newer run came before this one was done
    SKIPPED = "skipped"  # runs only: skipped by the user


OPEN_STATUSES = tuple(TaskStatus(s) for s in UNFINISHED)
# The statuses a run of a schedule can have (a run is never pending), as stored.
RUN_STATUSES = ("open", "in_progress", "done", "missed", "skipped")


def time_text(value: time | None) -> str | None:
    """'HH:MM', the stored and JSON form of a time of day."""
    return value.strftime("%H:%M") if value is not None else None


class TaskPatch(TypedDict, total=False):
    """What an update of a task may change: only the fields given are."""

    title: str
    description: str
    priority: Priority
    due: date | None
    tags: list[str]
    status: TaskStatus
    project_id: int | None
    start_date: date | None
    start_time: time | None
    due_time: time | None
    status_id: int | None
    resume_on: date | None
    assignee_id: int | None


@dataclass(frozen=True)
class Task:
    """A task row joined with its content (title, description, tags). A change makes a new one (`replace`)."""

    id: int | None
    title: str
    description: str = ""
    priority: Priority = Priority.MEDIUM
    status: TaskStatus = TaskStatus.OPEN
    due: date | None = None
    tags: list[str] = field(default_factory=list)
    project_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    version: int = 1
    start_date: date | None = None
    type: TaskType = TaskType.NORMAL
    completed_at: datetime | None = None
    # Runs of a schedule: the schedule, the position in its series and the exact time (rules with a time).
    schedule_id: int | None = None
    run_no: int | None = None
    due_at: datetime | None = None
    # Id of the `contents` row holding the text; None until stored.
    content_id: str | None = None
    # Optional time of day (wall clock, minutes) of the start and due dates; None: the whole day.
    start_time: time | None = None
    due_time: time | None = None
    # The project status the task is in; None in Home and for missed or
    # skipped runs. Its category is `status`.
    status_id: int | None = None
    # Pending tasks only: the day the task returns by itself to the
    # unfinished status it left (`resume_status`, and its project status `resume_status_id`); None: it waits.
    resume_on: date | None = None
    resume_status: TaskStatus | None = None
    resume_status_id: int | None = None
    # The actor the task is assigned to (actors); None: nobody.
    assignee_id: int | None = None

    @property
    def stored_id(self) -> int:
        """The id of a task read from or written to the database (only a new task has none)."""
        if self.id is None:
            raise RuntimeError("The task is not stored yet")
        return self.id

    @property
    def in_trash(self) -> bool:
        return self.deleted_at is not None

    @property
    def is_open(self) -> bool:
        """Not closed yet: open, in progress or pending."""
        return self.status in OPEN_STATUSES

    @property
    def done(self) -> bool:
        return self.status == TaskStatus.DONE

    def is_overdue(self, today: date) -> bool:
        """A task is overdue if it is open and its due date is before today."""
        return self.is_open and self.due is not None and self.due < today

    def to_dict(self) -> dict[str, Any]:
        """The stored fields in JSON form (the content id is internal)."""

        def text(value: date | datetime | None) -> str | None:
            return value.isoformat() if value else None

        return {
            "id": self.id,
            "type": self.type.value,
            "title": self.title,
            "description": self.description,
            "priority": self.priority.value,
            "status": self.status.value,
            "status_id": self.status_id,
            "resume_on": text(self.resume_on),
            "completed_at": text(self.completed_at),
            "due": text(self.due),
            "due_at": text(self.due_at),
            "start_date": text(self.start_date),
            "start_time": time_text(self.start_time),
            "due_time": time_text(self.due_time),
            "tags": list(self.tags),
            "project_id": self.project_id,
            "assignee_id": self.assignee_id,
            "schedule": {"id": self.schedule_id, "run_no": self.run_no} if self.schedule_id else None,
            "created_at": text(self.created_at),
            "updated_at": text(self.updated_at),
            "deleted_at": text(self.deleted_at),
            "version": self.version,
        }


@dataclass(frozen=True)
class PlanTask:
    """The columns of an active task that a plan (the timeline) reads. A read model: never changed or saved."""

    id: int
    title: str
    type: TaskType
    status: TaskStatus
    status_id: int | None
    priority: Priority
    project_id: int | None
    start_date: date | None
    start_time: time | None
    due: date | None
    due_time: time | None

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES


# ---------------- filters of the task lists (tasks/queries.py builds them, the repository reads them) ----------------

Status = Literal["all", "unfinished", "open", "in_progress", "pending", "done", "missed", "skipped"]
SortKey = Literal["default", "created_at", "updated_at", "completed_at", "due", "priority", "title", "manual"]
SortOrder = Literal["asc", "desc"]
SORT_KEYS: tuple[str, ...] = (
    "default",
    "created_at",
    "updated_at",
    "completed_at",
    "due",
    "priority",
    "title",
    "manual",
)


class _AnyProject:
    def __repr__(self) -> str:
        return "ANY_PROJECT"


ANY_PROJECT = _AnyProject()
"""Project filter meaning "do not filter". `None` means "tasks without a project"."""


@dataclass(frozen=True)
class ProjectsIn:
    """Project filter keeping the tasks of these projects only (never Home): those an agent reaches.
    Empty: no task. `hidden`: the tasks of them that are left out too, as those of any other project."""

    ids: frozenset[int]
    hidden: frozenset[int] = frozenset()

    def has(self, task: Task) -> bool:
        return task.project_id in self.ids and task.id not in self.hidden


ProjectFilter = int | None | _AnyProject | ProjectsIn


def projects_in_sql(projects: ProjectsIn, task: str) -> tuple[str, tuple[object, ...]]:
    """Whether `projects` has the row `task` of tasks, as a condition and its parameters; false for no project (Home's
    NULL is never in it)."""
    if not projects.ids:
        return "0", ()
    ordered = tuple(sorted(projects.ids))
    shown, hidden = not_among(projects.hidden, f"{task}.id")
    return f"({task}.project_id IN ({', '.join('?' * len(ordered))}){shown})", (*ordered, *hidden)


def project_condition(project: ProjectFilter, task: str = "t") -> tuple[str, tuple[object, ...]]:
    """What to add to a WHERE clause to keep the tasks of `project` (`task`: how the query names their table): its id,
    none (the tasks of Home), a set of projects, or any (nothing to add)."""
    if project is ANY_PROJECT:
        return "", ()
    if project is None:
        return f" AND {task}.project_id IS NULL", ()
    if isinstance(project, ProjectsIn):
        condition, params = projects_in_sql(project, task)
        return f" AND {condition}", params
    return f" AND {task}.project_id = ?", (project,)


AssigneeFilter = int | str | None
"""The tasks of one actor, by id or by name, of nobody ("none"), or of anyone (None)."""


@dataclass(frozen=True)
class TaskSearch:
    """Which active tasks a reader asks for, as given: a route and an agent's tool fill it, TaskQueries checks it.
    A field left out keeps every task."""

    # all leaves out runs that are no longer open (they belong to their schedule's page), unless `schedule_id` is given
    status: Status = "all"
    q: str = ""  # in the title or the description, any case
    types: Sequence[TaskType] = ()
    schedule_id: int | None = None  # only the runs of this schedule
    project: ProjectFilter = ANY_PROJECT
    priority: Priority | None = None
    tags: Sequence[str] = ()  # a task has every one, any case
    due_from: date | None = None
    due_to: date | None = None
    status_id: int | None = None
    overdue: bool = False  # only the unfinished tasks due before the org's today
    # An actor, by id or by name (any case; "me": the signed-in person), or "none": nobody.
    assignee: AssigneeFilter = None


@dataclass(frozen=True)
class Page:
    """How the tasks found are sorted, and which of them are returned: all, or `limit` of them from `offset`.

    sort=default: open first (high priority first, then id), then the others (by id).
    sort=manual: the order people gave to the tasks of one project, or of Home.
    sort=due: tasks without a due date always come last, in id order.
    sort=completed_at: when the task was finished; unfinished tasks have none, so they sort as the earliest.
    """

    sort: SortKey = "default"
    order: SortOrder = "asc"
    limit: int | None = None
    offset: int = 0


@dataclass(frozen=True)
class TaskFilter:
    """Which active tasks a query returns. Built from a TaskSearch by TaskQueries (tasks/queries.py), which checks
    and normalizes the values."""

    status: TaskStatus | None = None  # None: every status (closed runs left out, unless schedule_id)
    unfinished: bool = False  # only open, in progress and pending tasks
    keyword: str = ""  # lower case; in the title or the description
    types: tuple[TaskType, ...] = ()  # empty: every type
    schedule_id: int | None = None
    project: ProjectFilter = ANY_PROJECT
    priority: Priority | None = None
    tags: tuple[str, ...] = ()  # lower case; a task has every one
    due_from: date | None = None  # a bound leaves out tasks without a due date
    due_to: date | None = None
    status_id: int | None = None  # one status of a project
    overdue_on: date | None = None  # only the tasks overdue on this day
    assignee_id: int | None = None  # only the tasks assigned to this actor
    assignee_name: str | None = None  # only the tasks assigned to the actor of this name (any case)
    unassigned: bool = False  # only the tasks assigned to nobody
