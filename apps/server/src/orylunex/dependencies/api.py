"""HTTP routes of "blocked by" links."""

from typing import Any

from fastapi import APIRouter, Response

from orylunex.core.http import Guard, Id, PathId, ResponseModel, StrictBody, allow_query
from orylunex.dependencies.service import DependencyService
from orylunex.tasks.models import Task, TaskStatus, time_text
from orylunex.tasks.serializer import TaskFields


class DependencyCreate(StrictBody):
    blocked_by_id: Id


class TaskSummaryOut(ResponseModel):
    """A task linked to another one."""

    id: int
    title: str
    status: TaskStatus
    project_id: int | None
    start_date: str | None
    start_time: str | None
    due: str | None
    due_time: str | None


class DependenciesOut(ResponseModel):
    blocked_by: list[TaskSummaryOut]
    blocking: list[TaskSummaryOut]


class BlockerCountsOut(ResponseModel):
    """Active blockers of a task, and how many are unfinished."""

    total: int
    open: int


class DependencyTaskFields(ResponseModel):
    blocked_by: BlockerCountsOut


def task_summary(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "status": task.status.value,
        "project_id": task.project_id,
        "start_date": task.start_date.isoformat() if task.start_date else None,
        "start_time": time_text(task.start_time),
        "due": task.due.isoformat() if task.due else None,
        "due_time": time_text(task.due_time),
    }


NO_BLOCKERS = {"total": 0, "open": 0}


def task_fields(dependencies: DependencyService) -> TaskFields:
    """`blocked_by`: number of active blockers of each serialized task, and how many are open."""

    def fields(ids: list[int]) -> dict[int, dict[str, Any]]:
        blockers = dependencies.blocker_counts(ids)
        return {i: {"blocked_by": blockers.get(i, {**NO_BLOCKERS})} for i in ids}

    return TaskFields(DependencyTaskFields, fields)


def router(dependencies: DependencyService, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/tasks/{task_id}/dependencies", response_model=DependenciesOut, dependencies=allow_query())
    def list_dependencies(task_id: PathId) -> dict[str, Any]:
        """`blocked_by`: tasks that must be done first; `blocking`: the newest 50 tasks waiting for this one."""

        def run() -> dict[str, Any]:
            blocked_by, blocking = dependencies.list(task_id)
            return {
                "blocked_by": [task_summary(t) for t in blocked_by],
                "blocking": [task_summary(t) for t in blocking],
            }

        return guarded(run)

    @api.post(
        "/tasks/{task_id}/dependencies",
        status_code=201,
        response_model=TaskSummaryOut,
        dependencies=allow_query(),
    )
    def add_dependency(task_id: PathId, body: DependencyCreate) -> dict[str, Any]:
        return guarded(lambda: task_summary(dependencies.add(task_id, body.blocked_by_id)))

    @api.delete("/tasks/{task_id}/dependencies/{blocked_by_id}", status_code=204, dependencies=allow_query())
    def remove_dependency(task_id: PathId, blocked_by_id: PathId) -> Response:
        guarded(lambda: dependencies.remove(task_id, blocked_by_id))
        return Response(status_code=204)

    return api
