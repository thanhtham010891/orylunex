"""HTTP route of the manual order of tasks."""

from typing import Any

from fastapi import APIRouter
from pydantic import model_validator

from orylunex.core.errors import InvalidError
from orylunex.core.http import Guard, Id, PathId, StrictBody, allow_query, partial_response
from orylunex.ordering.service import OrderService
from orylunex.tasks.inputs import OwnStatus
from orylunex.tasks.serializer import TaskSerializer


class TaskMove(StrictBody):
    """Where the task goes: right `before` or right `after` another task of its project (or of Home).
    `status` or `status_id` also changes its status, with the `version` the change is based on (409 if the task has
    changed since). A move alone takes no version: it does not change the task's."""

    before: Id | None = None
    after: Id | None = None
    status: OwnStatus | None = None
    status_id: Id | None = None
    version: Id | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> "TaskMove":
        if bool(self.status_change()) != (self.version is not None):
            raise InvalidError("version goes with status or status_id")
        return self

    def status_change(self) -> dict[str, Any]:
        return self.model_dump(include={"status", "status_id"}, exclude_none=True)


def router(order: OrderService, serializer: TaskSerializer, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.post("/tasks/{task_id}/move", **partial_response(serializer.model), dependencies=allow_query())
    def move_task(task_id: PathId, body: TaskMove) -> dict[str, Any]:
        """Move a task in the manual order (`sort=manual`)."""
        change = body.status_change()
        return guarded(
            lambda: serializer.one(
                order.move(task_id, body.before, body.after, expected_version=body.version, **change)
            )
        )

    return api
