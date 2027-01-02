"""HTTP routes of mentions."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from orylunex.core.http import MAX_ID, Guard, PathId, ResponseModel, allow_query
from orylunex.core.text import MAX_MENTIONS
from orylunex.mentions.service import MentionService
from orylunex.tasks.models import Task, TaskStatus, TaskType
from orylunex.tasks.numbers import Numbered

NumbersQuery = Annotated[
    list[Annotated[int, Query(ge=1, le=MAX_ID)]],
    Query(min_length=1, max_length=MAX_MENTIONS, description="The numbers a text names as `#12`"),
]


class MentionedTaskOut(ResponseModel):
    """A task at the other end of a mention: enough to show it as a link."""

    id: int
    title: str
    type: TaskType
    status: TaskStatus
    project_id: int | None
    in_trash: bool


class MentionedPageOut(ResponseModel):
    """A page of a wiki at the other end of a mention."""

    id: int
    title: str
    project_id: int | None
    in_trash: bool


class MentionsOut(ResponseModel):
    mentions: list[MentionedTaskOut]
    mentioned_in: list[MentionedTaskOut]
    pages: list[MentionedPageOut]
    pages_mentioned_in: list[MentionedPageOut]


def mentioned_page(page: Numbered) -> dict[str, Any]:
    return {"id": page.id, "title": page.title, "project_id": page.project_id, "in_trash": page.in_trash}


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
        the newest 50 active tasks whose description names this one. `pages` and `pages_mentioned_in`: the same of the
        pages of the wikis. For a page too, by its number."""

        def run() -> dict[str, Any]:
            mentioned, mentioned_in = mentions.list(task_id)
            pages, pages_mentioned_in = mentions.pages(task_id)
            return {
                "mentions": [mentioned_task(t) for t in mentioned],
                "mentioned_in": [mentioned_task(t) for t in mentioned_in],
                "pages": [mentioned_page(p) for p in pages],
                "pages_mentioned_in": [mentioned_page(p) for p in pages_mentioned_in],
            }

        return guarded(run)

    @api.get("/mentions", response_model=list[MentionedTaskOut], dependencies=allow_query("id", repeatable=("id",)))
    def mentioned_tasks(id: NumbersQuery) -> list[dict[str, Any]]:
        """The tasks of these numbers (`?id=3&id=12`), trashed ones too, marked; a number that names no task is left
        out. What a comment, a question or an answer mentions, to show each as a link."""
        return guarded(lambda: [mentioned_task(t) for t in mentions.named(id)])

    @api.get(
        "/mentions/pages", response_model=list[MentionedPageOut], dependencies=allow_query("id", repeatable=("id",))
    )
    def mentioned_pages(id: NumbersQuery) -> list[dict[str, Any]]:
        """As `/mentions`, the pages of the wikis among these numbers."""
        return guarded(lambda: [mentioned_page(p) for p in mentions.named_pages(id)])

    return api
