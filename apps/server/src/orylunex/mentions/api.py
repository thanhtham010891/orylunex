"""HTTP routes of mentions."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from orylunex.core.http import MAX_ID, Guard, PathId, ResponseModel, allow_query
from orylunex.core.text import MAX_MENTIONS
from orylunex.mentions.service import MentionService
from orylunex.tasks.models import Task, TaskStatus, TaskType


class MentionedTaskOut(ResponseModel):
    """A task at the other end of a mention: enough to show it as a link."""

    id: int
    title: str
    type: TaskType
    status: TaskStatus
    project_id: int | None
    in_trash: bool


class MentionsOut(ResponseModel):
    mentions: list[MentionedTaskOut]
    mentioned_in: list[MentionedTaskOut]


def mentioned_task(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "type": task.type.value,
        "status": task.status.value,
        "project_id": task.project_id,
        "in_trash": task.in_trash,
    }


def router(mentions: MentionService, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/tasks/{task_id}/mentions", response_model=MentionsOut, dependencies=allow_query())
    def list_mentions(task_id: PathId) -> dict[str, Any]:
        """`mentions`: the tasks this task's description names as `#12` (trashed ones too, marked); `mentioned_in`:
        the newest 50 active tasks whose description names this one."""

        def run() -> dict[str, Any]:
            mentioned, mentioned_in = mentions.list(task_id)
            return {
                "mentions": [mentioned_task(t) for t in mentioned],
                "mentioned_in": [mentioned_task(t) for t in mentioned_in],
            }

        return guarded(run)

    @api.get("/mentions", response_model=list[MentionedTaskOut], dependencies=allow_query("id", repeatable=("id",)))
    def mentioned_tasks(
        id: Annotated[
            list[Annotated[int, Query(ge=1, le=MAX_ID)]],
            Query(min_length=1, max_length=MAX_MENTIONS, description="The numbers a text names as `#12`"),
        ],
    ) -> list[dict[str, Any]]:
        """The tasks of these numbers (`?id=3&id=12`), trashed ones too, marked; a number that names no task is left
        out. What a comment, a question or an answer mentions, to show each as a link."""
        return guarded(lambda: [mentioned_task(t) for t in mentions.named(id)])

    return api
