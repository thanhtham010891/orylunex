"""HTTP routes of comments."""

from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import Field, StrictStr

from orylunex.comments.service import MAX_COMMENT_LENGTH, CommentService
from orylunex.core.http import Guard, PathId, StrictBody, allow_query
from orylunex.tasks.api import TaskEventOut


class CommentCreate(StrictBody):
    body: Annotated[StrictStr, Field(max_length=MAX_COMMENT_LENGTH, description="Markdown")]


def router(comments: CommentService, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.post("/tasks/{task_id}/comments", status_code=201, response_model=TaskEventOut, dependencies=allow_query())
    def add_comment(task_id: PathId, body: CommentCreate) -> dict[str, Any]:
        """Comment on a task: an entry of its activity (`commented`); the task itself, and its version, do not
        change."""
        return guarded(lambda: comments.add(task_id, body.body).to_dict())

    return api
