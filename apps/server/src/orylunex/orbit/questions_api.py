"""HTTP routes of what orbit asks, for admins alone: `/api/orbit/questions`. No tool of an agent knows them."""

from collections.abc import Callable, Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.params import Depends as DependsParam
from pydantic import StrictBool

from orylunex.core.http import MAX_ID, Guard, PathId, ResponseModel, StrictBody, allow_query
from orylunex.orbit.api import EditorOut
from orylunex.orbit.models import OrbitQuestion
from orylunex.orbit.questions import OrbitQuestionService


class OrbitQuestionOut(ResponseModel):
    """`kind`: `file` (a file, or packages of a file), `base` (new commits of the base branch), `in` (whether a
    milestone is in the base branch), `tip`, `lost`, `later` or `branch` (a branch that is not as the team left it).
    `tasks`: those that wait for the answer. `waits`: refused, a task cannot go on as it is; else the team goes
    on without."""

    id: int
    project: int
    kind: str
    title: str
    tasks: list[int]
    waits: bool
    asked_at: str


class OrbitQuestionDetailOut(OrbitQuestionOut):
    """`shown`: the lines it is about, `is_diff` when each begins with what happens to it. `whole`: nothing is left out;
    `command` shows the rest on the machine of the orbit. `more_commits`, `more_files`: how many are not named.
    `undone`: orbit takes it out of the task when it is refused. All of it is empty once it is closed (`state`)."""

    state: Literal["open", "allowed", "refused", "withdrawn"]
    closed_by: EditorOut | None
    shown: str
    whole: bool
    is_diff: bool
    commits: list[str]
    files: list[str]
    command: str
    more_commits: int
    more_files: int
    undone: bool


class AllowIn(StrictBody):
    allow: StrictBool


def _one(question: OrbitQuestion) -> dict[str, Any]:
    names = ("id", "kind", "title", "tasks", "waits")
    return {name: getattr(question, name) for name in names} | {
        "project": question.project_id,
        "asked_at": question.asked_at.isoformat(),
    }


_NOTHING = {"shown": "", "whole": True, "is_diff": False, "commits": [], "files": [], "command": ""} | {
    "more_commits": 0,
    "more_files": 0,
    "undone": True,
}


def router(
    questions: OrbitQuestionService, guarded: Guard, admin: Sequence[DependsParam], tell: Callable[[int], None]
) -> APIRouter:
    """`tell`: that a question of a project was answered."""
    api = APIRouter(prefix="/api/orbit/questions", dependencies=[*admin])

    def detail(question: OrbitQuestion) -> dict[str, Any]:
        about = _NOTHING | questions.about(question.id)
        return _one(question) | about | {"state": question.state, "closed_by": question.closed_by}

    @api.get("", response_model=list[OrbitQuestionOut], dependencies=allow_query("project"))
    def waiting(project: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None) -> list[dict[str, Any]]:
        """Those that wait for an admin, the oldest first, of one project if given."""
        return guarded(lambda: [_one(q) for q in questions.open(project)])

    @api.get("/{question_id}", response_model=OrbitQuestionDetailOut, dependencies=allow_query())
    def one(question_id: PathId) -> dict[str, Any]:
        return guarded(lambda: detail(questions.get(question_id)))

    @api.post("/{question_id}/answer", response_model=OrbitQuestionDetailOut, dependencies=allow_query())
    def answer(question_id: PathId, body: AllowIn) -> dict[str, Any]:
        """Holds for this content. Kept until the team takes it, also while orbit is off. 409 `orbit_question_closed`
        when it does not wait any more, with what became of it."""

        def run() -> dict[str, Any]:
            answered = questions.answer(question_id, allow=body.allow)
            tell(answered.project_id)
            return detail(answered)

        return guarded(run)

    return api
