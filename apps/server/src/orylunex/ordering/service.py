"""Moving a task in the manual order of its project."""

from typing import TypedDict, Unpack

from orylunex.core.errors import InvalidError
from orylunex.core.repository import unit_of_work
from orylunex.ordering.repository import OrderRepository
from orylunex.tasks.lookup import active_task
from orylunex.tasks.models import Task, TaskStatus
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.service import TaskService


class StatusChange(TypedDict, total=False):
    """The fields of TaskPatch that a move may change too."""

    status: TaskStatus
    status_id: int


class OrderService:
    """A place in the order is not part of the task: moving a task alone changes neither its version nor its
    history, so it never conflicts with someone editing it, and the last move wins."""

    def __init__(self, order: OrderRepository, tasks: TaskRepository, task_service: TaskService):
        self._order = order
        self._unit = order.atomic  # the transaction of each write (unit_of_work)
        self._tasks = tasks
        self._task_service = task_service

    @unit_of_work
    def move(
        self,
        /,
        task_id: int,
        before: int | None = None,
        after: int | None = None,
        expected_version: int | None = None,
        **status: Unpack[StatusChange],
    ) -> Task:
        """Put a task right `before` or right `after` another one (an id) of its project, or of Home. With
        `status` or `status_id`, it changes status too, as TaskService.update does it: both happen, or neither."""
        anchor_id = after if before is None else before
        if anchor_id is None or (before is not None and after is not None):
            raise InvalidError("Give either before or after")
        task = active_task(self._tasks, task_id)
        if anchor_id == task_id:
            raise InvalidError("A task cannot be placed next to itself")
        anchor = self._tasks.get(anchor_id)
        if anchor is None or anchor.in_trash or anchor.project_id != task.project_id:
            raise InvalidError("The task next to the new place is no longer there. Try again.")
        if status:
            task = self._task_service.update(task_id, expected_version=expected_version, **status)
        self._order.place(task_id, anchor_id, after=before is None)
        return task
