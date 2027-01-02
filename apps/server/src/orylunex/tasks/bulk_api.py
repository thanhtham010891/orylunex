"""HTTP routes that change several tasks at once."""

from typing import Annotated, Any, cast

from fastapi import APIRouter
from pydantic import Field, model_validator

from orylunex.core.errors import InvalidError
from orylunex.core.http import DueDate, Guard, Id, StrictBody, allow_query, list_of, partial_response
from orylunex.tasks.bulk import MAX_BULK, BulkPatch, BulkTaskService
from orylunex.tasks.fields import MAX_TAGS
from orylunex.tasks.inputs import OwnStatus, Tag
from orylunex.tasks.models import Priority
from orylunex.tasks.serializer import TaskSerializer


class TaskVersion(StrictBody):
    id: Id
    version: Id


def _refuse_repeated(ids: list[int]) -> None:
    if len(set(ids)) != len(ids):
        raise InvalidError("A task is given more than once")


class TaskVersions(StrictBody):
    tasks: Annotated[list[TaskVersion], Field(min_length=1, max_length=MAX_BULK)]

    @model_validator(mode="after")
    def _check(self) -> "TaskVersions":
        _refuse_repeated([t.id for t in self.tasks])
        return self

    def pairs(self) -> list[tuple[int, int]]:
        return [(t.id, t.version) for t in self.tasks]


class BulkChanges(StrictBody):
    """The same change for each task. Fields left out stay as they are; `due: null` clears the due date, and
    `assignee_id: null` gives them to nobody."""

    status: OwnStatus | None = None
    priority: Priority | None = None
    due: DueDate | None = None
    project_id: Annotated[Id | None, Field(description="Files tasks of Home in a project")] = None
    assignee_id: Annotated[Id | None, Field(description="An actor (GET /api/actors)")] = None
    add_tags: Annotated[list[Tag], Field(max_length=MAX_TAGS, default_factory=list)]
    remove_tags: Annotated[list[Tag], Field(max_length=MAX_TAGS, default_factory=list)]

    @model_validator(mode="after")
    def _check(self) -> "BulkChanges":
        for name in ("status", "priority", "project_id"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise InvalidError(f"{name} must not be null")
        return self

    def fields(self) -> BulkPatch:
        return cast(BulkPatch, self.model_dump(include=self.model_fields_set - {"add_tags", "remove_tags"}))


class BulkUpdate(TaskVersions):
    changes: BulkChanges


class TaskIds(StrictBody):
    ids: Annotated[list[Id], Field(min_length=1, max_length=MAX_BULK)]

    @model_validator(mode="after")
    def _check(self) -> "TaskIds":
        _refuse_repeated(self.ids)
        return self


def router(bulk: BulkTaskService, serializer: TaskSerializer, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api/tasks/bulk")
    many_tasks = partial_response(list_of(serializer.model))

    @api.post("", **many_tasks, dependencies=allow_query())
    def update_tasks(body: BulkUpdate) -> list[dict[str, Any]]:
        """Gives each task the same changes, all or none: a task whose `version` is not its current one refuses
        all of them (409). Returns the tasks, changed."""
        c = body.changes
        return guarded(lambda: serializer.many(bulk.update(body.pairs(), c.fields(), c.add_tags, c.remove_tags)))

    @api.post("/trash", **many_tasks, dependencies=allow_query())
    def trash_tasks(body: TaskVersions) -> list[dict[str, Any]]:
        """Moves the tasks to the trash, all or none. Runs of a schedule cannot be (409)."""
        return guarded(lambda: serializer.many(bulk.trash(body.pairs())))

    @api.post("/restore", **many_tasks, dependencies=allow_query())
    def restore_tasks(body: TaskIds) -> list[dict[str, Any]]:
        """Takes the tasks out of the trash, all or none."""
        return guarded(lambda: serializer.many(bulk.restore(body.ids)))

    return api
