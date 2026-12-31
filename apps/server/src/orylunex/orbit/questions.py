"""The questions of the teams: what an admin allows or refuses before a team uses it. The program that manages the
orbits writes them down, the web app writes the answer, and an answer stays until the team took it."""

from collections.abc import Mapping
from typing import Any

from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, NotFoundError
from orylunex.core.repository import unit_of_work
from orylunex.history.repository import EventRepository
from orylunex.orbit.models import OrbitQuestion
from orylunex.orbit.repository import OrbitQuestionRepository

ALLOWED, REFUSED, WITHDRAWN = "allowed", "refused", "withdrawn"
SHOWN = ("shown", "whole", "is_diff", "commits", "files", "command", "more_commits", "more_files", "undone")


class QuestionClosedError(ConflictError):
    """`state`: what became of it, and `by`: the name of who answered it, if somebody did."""

    code = "orbit_question_closed"


class OrbitQuestionService:
    def __init__(self, questions: OrbitQuestionRepository, events: EventRepository, clock: Clock = utcnow):
        self._questions, self._events, self._clock = questions, events, clock
        self._unit = questions.atomic  # the transaction of each write (unit_of_work)

    # ---------------- of the team ----------------

    @unit_of_work
    def asks(self, project_id: int, said: Mapping[str, Any]) -> bool | None:
        """Written down, or only the `tasks` that wait for it now. Gives the answer when there is one already, which the
        team did not hear yet."""
        key, tasks = str(said["key"]), [int(t) for t in said["tasks"]]
        found = next((q for q in self._questions.unsettled(project_id) if q.key == key), None)
        if found is not None and found.state != "open":
            return found.state == ALLOWED
        if "title" in said:
            about = {name: said[name] for name in SHOWN if name in said}
            waits = said["waits"] is True
            self._questions.add(project_id, key, str(said["title"]), about, tasks, waits, self._clock())
        else:
            self._questions.note_tasks(project_id, key, tasks)
        return None

    def close(self, project_id: int, key: str, how: str) -> str:
        """The team took the answer, or what it asked about is no longer so. Gives the name of who answered, if anybody
        did."""
        found = next((q for q in self._questions.unsettled(project_id) if q.key == key), None)
        self._questions.settle(project_id, key, how if how in (ALLOWED, REFUSED) else WITHDRAWN, self._clock())
        return str(found.closed_by["name"]) if found is not None and found.closed_by else ""

    def answers(self, project_id: int) -> dict[str, bool]:
        """Those the team did not take yet, by the key of the question."""
        return {q.key: q.state == ALLOWED for q in self._questions.unsettled(project_id) if q.state != "open"}

    def asked(self, project_id: int) -> list[dict[str, Any]]:
        """The open ones, for a team that begins again."""
        found = self._questions.open(project_id)
        return [{"key": q.key, "title": q.title, "tasks": q.tasks, "waits": q.waits} for q in found]

    # ---------------- of the admins ----------------

    def open(self, project_id: int | None = None) -> list[OrbitQuestion]:
        return self._questions.open(project_id)

    def count(self, project_id: int) -> int:
        return self._questions.count_open(project_id)

    def by_project(self) -> dict[int, int]:
        return self._questions.open_by_project()

    def get(self, question_id: int) -> OrbitQuestion:
        found = self._questions.get(question_id)
        if found is None:
            raise NotFoundError(f"Question {question_id} not found")
        return found

    def about(self, question_id: int) -> dict[str, Any]:
        """What it shows, by the names of `SHOWN`; nothing once it is closed."""
        return self._questions.about(question_id)

    @unit_of_work
    def answer(self, question_id: int, *, allow: bool) -> OrbitQuestion:
        if not self._questions.answer(question_id, ALLOWED if allow else REFUSED, self._events.actor_id, self._clock()):
            closed = self.get(question_id)
            by = closed.closed_by["name"] if closed.closed_by else ""
            raise QuestionClosedError("It does not wait for an answer any more", state=closed.state, by=by)
        return self.get(question_id)
