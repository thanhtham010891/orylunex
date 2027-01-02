"""What the tools that write accept: the limits and strictness of the API, in lists. Every id or code they take is a
reference type of assistant/access/refs.py, checked against the agent's projects before the tool runs."""

from collections import Counter
from collections.abc import Hashable, Iterable
from typing import Annotated, Any

from pydantic import Field, StrictBool, StrictStr, WithJsonSchema, model_validator

from orylunex.assistant.access.refs import ActorRef, NeighbourRef, ProjectCode, StatusRef, TaskRef
from orylunex.core.errors import InvalidError
from orylunex.core.http import TIME_PATTERN, DueDate, Id, StrictBody, TimeOfDay, VersionedBody
from orylunex.proposals.models import MAX_WHY_LENGTH
from orylunex.tasks import inputs
from orylunex.tasks.fields import MAX_TAG_LENGTH, MAX_TAGS
from orylunex.tasks.inputs import Title, UserStatus, UserType
from orylunex.tasks.models import Priority

MAX_PLAN_SIZE = 100
MAX_PLAN_LINKS = 300
MAX_BATCH = 50

Description = Annotated[
    inputs.Description,
    Field(description="Markdown. Steps to tick off are a task list: one `- [ ] step` line each"),
]
# No pattern: the tools' schemas say it in words, and clean_tags refuses the rest.
Tags = Annotated[
    list[Annotated[StrictStr, Field(max_length=MAX_TAG_LENGTH)]],
    Field(
        max_length=MAX_TAGS,
        description="Without spaces, commas or '#'. One with a rule in the Brief puts the task under that rule",
    ),
]
# JSON Schema's own "time" has seconds and a time zone, which are refused here.
HourMinute = Annotated[TimeOfDay, WithJsonSchema({"type": "string", "pattern": TIME_PATTERN})]
Version = Annotated[Id, Field(description="The version of the task you read")]
Why = Annotated[
    StrictStr | None,
    Field(
        min_length=1,
        max_length=MAX_WHY_LENGTH,
        description="Required when somebody has to agree first, as a person does to a milestone made, trashed,"
        " finished, reopened, or given another date, title or text: your reasons, for whoever"
        " decides, after a first line of its own that sums it up in at most twelve words",
    ),
]
Ref = Annotated[StrictStr, Field(min_length=1, max_length=50)]


def repeated(items: Iterable[Hashable]) -> list[Any]:
    return [item for item, times in Counter(items).items() if times > 1]


def refuse_repeated_ids(items: Iterable[Any]) -> None:
    twice = repeated(item.id for item in items)
    if twice:
        raise InvalidError(f"These tasks are given more than once: {', '.join(map(str, twice))}")


class NewTask(StrictBody):
    title: Title
    type: Annotated[
        UserType,
        Field(description="A milestone is a point in time: it needs `due`, and has no start date"),
    ] = "normal"
    description: Description = ""
    priority: Priority = Priority.MEDIUM
    start_date: DueDate | None = None
    start_time: HourMinute | None = None
    due: DueDate | None = None
    due_time: HourMinute | None = None
    tags: Tags = Field(default_factory=list)
    assignee_id: Annotated[
        ActorRef | None,
        Field(description="Who does it: a person, or an agent of the task's project (see `overview`'s team)"),
    ] = None
    blocks: Annotated[
        list[NeighbourRef],
        Field(description="Ids of tasks already in the project that wait for this one, such as its milestone"),
    ] = Field(default_factory=list)


class PlannedTask(NewTask):
    ref: Annotated[Ref, Field(description="A short name you choose, to refer to this task in this call")]
    blocked_by: Annotated[
        list[Ref | NeighbourRef],
        Field(description="Finished first: the `ref` of tasks of this call, or ids of tasks already in the project"),
    ] = Field(default_factory=list)


class CreatePlanInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of one of your projects, where you are a pm")]
    tasks: Annotated[list[PlannedTask], Field(min_length=1, max_length=MAX_PLAN_SIZE)]
    dry_run: Annotated[StrictBool, Field(description="Check the plan and return the outcome without saving it")] = False
    why: Why = None

    @model_validator(mode="after")
    def _check(self) -> "CreatePlanInput":
        twice = repeated(task.ref for task in self.tasks)
        if twice:
            raise InvalidError(f"Each task needs its own ref; used more than once: {', '.join(twice)}")
        if sum(len(task.blocked_by) + len(task.blocks) for task in self.tasks) > MAX_PLAN_LINKS:
            raise InvalidError(f"A plan has at most {MAX_PLAN_LINKS} dependencies")
        return self


class CreateTasksInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of one of your projects")]
    tasks: Annotated[list[NewTask], Field(min_length=1, max_length=MAX_BATCH)]
    why: Why = None

    @model_validator(mode="after")
    def _check(self) -> "CreateTasksInput":
        if sum(len(task.blocks) for task in self.tasks) > MAX_BATCH:
            raise InvalidError(f"Give at most {MAX_BATCH} dependencies in total")
        return self


class TaskChange(VersionedBody):
    _non_nullable = ("title", "description", "priority", "tags", "status", "status_id")

    id: TaskRef
    version: Version
    title: Title | None = None
    description: Description | None = None
    priority: Priority | None = None
    start_date: DueDate | None = None
    start_time: HourMinute | None = None
    due: DueDate | None = None
    due_time: HourMinute | None = None
    tags: Annotated[Tags | None, Field(description="Replaces all the tags")] = None
    status: Annotated[
        UserStatus | None,
        Field(description="'skipped' is for runs of a schedule only"),
    ] = None
    status_id: Annotated[StatusRef | None, Field(description="A status of the task's project, instead of `status`")] = (
        None
    )
    resume_on: Annotated[
        DueDate | None,
        Field(description="For a pending task: the day, after today, it returns to its status by itself"),
    ] = None
    assignee_id: Annotated[
        ActorRef | None,
        Field(description="Who does it: a person, or an agent of the task's project; null: nobody"),
    ] = None

    def changes(self) -> dict[str, Any]:
        return {name: value for name, value in super().changes().items() if name != "id"}


class UpdateTasksInput(StrictBody):
    tasks: Annotated[list[TaskChange], Field(min_length=1, max_length=MAX_BATCH)]
    why: Why = None
    not_tried: Annotated[
        StrictStr | None,
        Field(
            max_length=MAX_WHY_LENGTH,
            description="Required when you finish a milestone: what of it nobody ran or looked at, only read, and how"
            " a person tries it. Empty: all of it was tried",
        ),
    ] = None

    @model_validator(mode="after")
    def _check(self) -> "UpdateTasksInput":
        refuse_repeated_ids(self.tasks)
        return self


class Link(StrictBody):
    task: Annotated[TaskRef, Field(description="The task that has to wait")]
    blocked_by: Annotated[TaskRef, Field(description="The task that must be finished first")]


class LinkTasksInput(StrictBody):
    add: list[Link] = Field(default_factory=list)
    remove: list[Link] = Field(default_factory=list)
    why: Why = None

    @model_validator(mode="after")
    def _check(self) -> "LinkTasksInput":
        links = [(link.task, link.blocked_by) for link in (*self.add, *self.remove)]
        if not 1 <= len(links) <= MAX_BATCH:
            raise InvalidError(f"Give 1 to {MAX_BATCH} dependencies in total")
        if repeated(links):
            raise InvalidError("A dependency is given more than once")
        return self


class TrashedTask(StrictBody):
    id: TaskRef
    version: Version


class ShiftFollowersInput(StrictBody):
    task: Annotated[TaskRef, Field(description="The task whose due date moved")]
    old_date: Annotated[DueDate, Field(description="Its due date before, YYYY-MM-DD")]
    new_date: Annotated[DueDate, Field(description="Its due date now, YYYY-MM-DD")]
    dry_run: Annotated[StrictBool, Field(description="Say what would move without saving it")] = False
    tasks: Annotated[
        list[TrashedTask] | None,
        Field(description="To save: each task of the dry run's answer, with the version it gave", max_length=200),
    ] = None
    plan: Annotated[
        str | None, Field(description="To save: the plan of the dry run's answer", min_length=1, max_length=64)
    ] = None
    why: Why = None

    @model_validator(mode="after")
    def _check(self) -> "ShiftFollowersInput":
        if self.dry_run != (self.tasks is None) or self.dry_run != (self.plan is None):
            raise InvalidError(
                "tasks, plan: send the tasks of the dry run, with their versions, and its plan, to save (not with"
                " dry_run)"
            )
        refuse_repeated_ids(self.tasks or [])
        return self


class TrashTasksInput(StrictBody):
    tasks: Annotated[list[TrashedTask], Field(min_length=1, max_length=MAX_BATCH)]
    why: Why = None

    @model_validator(mode="after")
    def _check(self) -> "TrashTasksInput":
        refuse_repeated_ids(self.tasks)
        return self
