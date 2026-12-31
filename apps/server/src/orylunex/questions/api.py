"""HTTP routes of questions."""

from collections import Counter
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field, StrictStr

from orylunex.core.http import MAX_ID, MAX_OFFSET, MAX_PAGE_SIZE, Guard, PathId, ResponseModel, StrictBody, allow_query
from orylunex.questions.models import MAX_ANSWER_LENGTH
from orylunex.questions.service import QuestionService
from orylunex.tasks.api import ProjectQuery, parse_project_filter
from orylunex.tasks.serializer import ActorRefOut


class QuestionTaskOut(ResponseModel):
    """`attachments`: how many files it has."""

    id: int
    title: str
    attachments: int


class QuestionOut(ResponseModel):
    """A question an agent asked about a task. `asked_by` is null for an assistant without a name; `answer` is null
    while it waits. `asked_first`: the agent it was sent to, the PM of the task's project (null: sent to the
    people); `answered_by`: who answered it (null: no answer yet)."""

    id: int
    task: QuestionTaskOut
    asked_by: ActorRefOut | None
    question: str
    asked_at: str
    answer: str | None
    answered_at: str | None
    asked_first: ActorRefOut | None
    answered_by: ActorRefOut | None


class WaitingCountOut(ResponseModel):
    """How much waits for the people in one project, or in Home (`project` null)."""

    project: int | None
    waiting: int


class AnswerIn(StrictBody):
    answer: Annotated[StrictStr, Field(max_length=MAX_ANSWER_LENGTH, description="Markdown")]


def router(questions: QuestionService, guarded: Guard, *others: Callable[[Request], dict[int, int]]) -> APIRouter:
    """`others`: what else waits for who asks, as {project id: how much}, counted with the questions."""
    api = APIRouter(prefix="/api")

    @api.get(
        "/questions", response_model=list[QuestionOut], dependencies=allow_query("limit", "offset", "project", "task")
    )
    def waiting_questions(
        response: Response,
        project: ProjectQuery = None,
        task: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """The questions waiting for the people, whoever is signed in, the oldest first, about one project or Home
        ('none') if given; how many wait in all is in `X-Total-Count`. Those of tasks in the trash are left out. A
        question to the PM of a project's agents waits for the people once the PM passed it on, after 4 hours, or when
        that agent is no longer the project's active PM. With `task`: every question of that task still waiting,
        whoever it waits for (`project`, `limit` and `offset` do not apply)."""
        project_filter = parse_project_filter(project)

        def run() -> list[dict[str, Any]]:
            if task is not None:
                found = questions.waiting_of_task(task)
                response.headers["X-Total-Count"] = str(len(found))
                return [q.to_dict() for q in found]
            response.headers["X-Total-Count"] = str(questions.count_waiting(project_filter))
            return [q.to_dict() for q in questions.waiting(limit, offset, project_filter)]

        return guarded(run)

    @api.get("/questions/counts", response_model=list[WaitingCountOut], dependencies=allow_query())
    def waiting_counts(request: Request) -> list[dict[str, Any]]:
        """How much waits for the people in each project and in Home: the questions `GET /api/questions` lists, the
        decisions of `GET /api/proposals?person=true` and the tasks of `GET /api/team/stuck`; for an admin also those
        of `GET /api/orbit/questions`. Those without any are left out."""

        def run() -> list[dict[str, Any]]:
            found = Counter(dict(questions.waiting_by_project()))
            for count in others:
                found.update(count(request))
            return [{"project": p, "waiting": found[p]} for p in sorted(found, key=lambda p: p or 0)]

        return guarded(run)

    @api.get("/questions/{question_id}", response_model=QuestionOut, dependencies=allow_query())
    def one_question(question_id: PathId) -> dict[str, Any]:
        """One question, waiting or answered: a page whose question left the list learns who answered it."""
        return guarded(lambda: questions.of_active_task(question_id).to_dict())

    @api.post("/questions/{question_id}/answer", response_model=QuestionOut, dependencies=allow_query())
    def answer_question(question_id: PathId, body: AnswerIn) -> dict[str, Any]:
        """Answer a question; 409 if it was already answered."""
        return guarded(lambda: questions.answer(question_id, body.answer).to_dict())

    return api
