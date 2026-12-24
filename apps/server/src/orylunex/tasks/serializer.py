"""The JSON form of tasks: the fields of the tasks feature, with those other features contribute."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from pydantic import create_model

from orylunex.actors.models import ActorKind, actor_ref
from orylunex.actors.service import ActorService
from orylunex.core.http import Omitted, ResponseModel
from orylunex.core.status import StatusCategory
from orylunex.projects.api import Color, ProjectSummaryOut, project_summary
from orylunex.projects.models import ProjectStatus
from orylunex.projects.service import ProjectService
from orylunex.tasks.models import Priority, Task, TaskStatus, TaskType
from orylunex.tasks.queries import TaskQueries


class ActorRefOut(ResponseModel):
    """An actor named by a task or an event: a person or an agent."""

    id: int
    name: str
    kind: ActorKind


class StatusInfoOut(ResponseModel):
    """The project status a task shows."""

    id: int
    name: str
    color: Color
    category: StatusCategory


class RunOfOut(ResponseModel):
    """The schedule a run belongs to and its position in the series."""

    id: int
    run_no: int


class TaskBaseOut(ResponseModel):
    """The fields of a task of the tasks feature; TaskSerializer.model adds those of other features."""

    id: int
    type: TaskType
    title: str
    description: str
    priority: Priority
    status: TaskStatus
    status_id: int | None
    resume_on: str | None
    completed_at: str | None
    due: str | None
    due_at: str | None
    start_date: str | None
    start_time: str | None
    due_time: str | None
    tags: list[str]
    project_id: int | None
    assignee_id: int | None
    schedule: RunOfOut | None
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int
    overdue: bool
    project: ProjectSummaryOut | None
    status_info: StatusInfoOut | None
    assignee: ActorRefOut | None


@dataclass(frozen=True)
class TaskFields:
    """Extra fields of serialized tasks, contributed by another feature (e.g. its counts per task). `model`
    declares them; `values` is called once per response with the ids of the tasks being serialized, and returns
    the fields of each of them (never of all tasks)."""

    model: type[ResponseModel]
    values: Callable[[list[int]], dict[int, dict[str, Any]]]


def task_model(extra_fields: Iterable[TaskFields] = ()) -> type[ResponseModel]:
    """TaskOut: the fields of TaskBaseOut, then those of each contributor in order, then `purge_at` (tasks in the
    trash only). Same order as the serialized dict."""
    fields: dict[str, Any] = {}
    for extra in extra_fields:
        fields.update({name: (info.annotation, info) for name, info in extra.model.model_fields.items()})
    return create_model(
        "TaskOut",
        __base__=TaskBaseOut,
        __doc__="A task as the API returns it.",
        **fields,
        purge_at=(str | Omitted, None),
    )


def status_info(status: ProjectStatus | None) -> dict[str, Any] | None:
    """The project status to show for a task; None in Home and for missed or skipped runs."""
    return (
        {"id": status.id, "name": status.name, "color": status.color, "category": status.category} if status else None
    )


class TaskSerializer:
    """The JSON form of tasks: stored fields, `overdue`, `project`, `assignee`, the extra fields of other features
    and, for tasks in the trash, `purge_at`."""

    def __init__(
        self,
        tasks: TaskQueries,
        projects: ProjectService,
        actors: ActorService,
        extra_fields: Iterable[TaskFields] = (),
    ):
        self._tasks = tasks
        self._projects = projects
        self._actors = actors
        self._extra_fields = tuple(extra_fields)
        self.model = task_model(self._extra_fields)  # TaskOut, the response model of one task

    def many(self, items: list[Task]) -> list[dict[str, Any]]:
        today = self._tasks.today()
        ids = [t.id for t in items if t.id is not None]
        project_ids = {t.project_id for t in items if t.project_id is not None}
        by_id = {p.id: p for p in self._projects.many(project_ids)}
        statuses = self._projects.statuses_of(project_ids)
        status_by_id = {s.id: s for s in statuses}
        assignees = {a.id: a for a in self._actors.many({t.assignee_id for t in items if t.assignee_id is not None})}
        # A project task without a status (not written by this version) shows its category's default.
        defaults: dict[tuple[int | None, str], ProjectStatus] = {}
        for s in statuses:
            defaults.setdefault((s.project_id, s.category), s)
        extras = [fields.values(ids) for fields in self._extra_fields]
        result = []
        for t in items:
            status = status_by_id.get(t.status_id) or defaults.get((t.project_id, t.status.value))
            data = {
                **t.to_dict(),
                "overdue": t.is_overdue(today),
                "project": project_summary(by_id.get(t.project_id)),
                "status_info": status_info(status),
                "assignee": actor_ref(assignees.get(t.assignee_id)) if t.assignee_id is not None else None,
            }
            for values in extras:
                data.update(values[t.id] if t.id is not None else {})
            if t.in_trash and (purge_at := self._tasks.purge_at(t)) is not None:
                data["purge_at"] = purge_at.isoformat()
            result.append(data)
        return result

    def one(self, task: Task) -> dict[str, Any]:
        return self.many([task])[0]
