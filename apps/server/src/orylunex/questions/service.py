"""Questions are kept apart from the history, so that those still waiting can be listed across every task; asking and
answering also write a history event of the task ("asked", "answered")."""

from collections.abc import Mapping
from datetime import datetime, timedelta

from orylunex.core.acting import current
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_required
from orylunex.core.waiting import ESCALATE_AFTER, cutoff
from orylunex.history.repository import EventRepository
from orylunex.questions.models import MAX_ANSWER_LENGTH, MAX_QUESTION_LENGTH, Question
from orylunex.questions.repository import QuestionRepository
from orylunex.tasks.lookup import active_task
from orylunex.tasks.models import ANY_PROJECT, ProjectFilter, ProjectsIn
from orylunex.tasks.repository import TaskRepository

MAX_WAITING = 1_000
"""How many questions may wait for the people at once, in the whole org: a safety net under the limit per project."""
MAX_WAITING_PER_PROJECT = 50
"""How many questions about the tasks of one project may wait for the people at once: agents led astray cannot bury
the people in them, and one project's flood never takes another project's places."""
MAX_WAITING_PER_ASKER = 20
"""How many questions one asker may have waiting, for the people or for its PM: one agent cannot take every place."""
ANSWERS_KEPT_IN_VIEW = timedelta(days=7)
"""How long an agent sees the answers to its questions among its work."""


class AlreadyAnsweredError(ConflictError):
    code = "already_answered"


class TooManyWaitingError(InvalidError):
    """MAX_WAITING questions of the whole org wait: an agent is told so without the number, which counts every
    project's."""


class TooManyForProjectError(InvalidError):
    """MAX_WAITING_PER_PROJECT questions about the tasks of the project wait for the people."""


class NotWaitingError(ConflictError):
    """The question no longer waits: it was answered or passed on meanwhile."""

    code = "not_waiting"


class QuestionService:
    def __init__(
        self, questions: QuestionRepository, tasks: TaskRepository, events: EventRepository, clock: Clock = utcnow
    ):
        self._questions = questions
        self._tasks = tasks
        self._events = events
        self._unit = questions.atomic
        self._clock = clock

    def _cutoff(self) -> str:
        return cutoff(self._clock())

    @unit_of_work
    def ask(
        self,
        task_id: int,
        question: str,
        asker_projects: ProjectFilter = ANY_PROJECT,
        recipient_id: int | None = None,
    ) -> Question:
        """A question about an active task, by whoever the services were built for, to `recipient_id` (the agent that
        is the PM of the task's project; None: the people). The asker's own limit counts its questions about the tasks
        of `asker_projects`, to either recipient: an agent's, those of the projects it is a member of. The limits of
        the people's queue hold only for a question to the people."""
        question = clean_required(question, "A question", MAX_QUESTION_LENGTH)
        task = active_task(self._tasks, task_id)
        if self._questions.count_unanswered_of(self._events.actor_id, asker_projects) >= MAX_WAITING_PER_ASKER:
            raise InvalidError(
                f"You already have {MAX_WAITING_PER_ASKER} questions waiting for an answer: wait for some to be"
                " answered"
            )
        if recipient_id is None:
            # The questions of tasks in the trash count: they wait again when their task is restored, and a restore
            # is never refused for them.
            before = self._cutoff()
            if (
                task.project_id is not None
                and self._questions.count_for_owner(before, task.project_id) >= MAX_WAITING_PER_PROJECT
            ):
                raise TooManyForProjectError(
                    f"{MAX_WAITING_PER_PROJECT} questions of this project wait for an answer: wait for some to be"
                    " answered"
                )
            if self._questions.count_for_owner(before) >= MAX_WAITING:
                raise TooManyWaitingError(
                    f"{MAX_WAITING} questions already wait for an answer: wait for some to be answered"
                )
        now = self._clock()
        question_id = self._questions.add(task_id, self._events.actor_id, question, now, recipient_id)
        self._events.add(task_id, "asked", {"question_id": question_id, "question": question}, now)
        return self.get(question_id)

    def get(self, question_id: int) -> Question:
        found = self._questions.get(question_id)
        if found is None:
            raise NotFoundError(f"Question {question_id} not found")
        return found

    def of_active_task(self, question_id: int) -> Question:
        """One question, answered or not; not found while its task is in the trash."""
        found = self.get(question_id)
        active_task(self._tasks, found.task_id)
        return found

    @unit_of_work
    def answer(self, question_id: int, answer: str, answered_by: int | None = None) -> Question:
        """Answers a question waiting on an active task, as the signed-in person (`answered_by` None) or as the agent
        that is its PM; a question is answered once. A person may answer it whoever it waits for."""
        now_acting = current()
        if answered_by is None and now_acting is not None and now_acting.actor is not None:
            answered_by = now_acting.actor["id"]
        answer = clean_required(answer, "An answer", MAX_ANSWER_LENGTH)
        found = self.get(question_id)
        active_task(self._tasks, found.task_id)
        now = self._clock()
        if not self._questions.answer(question_id, answer, now, answered_by):
            raise AlreadyAnsweredError(f"Question {question_id} is already answered")
        changes = {"question_id": question_id, "question": found.question, "answer": answer}
        self._events.add(found.task_id, "answered", changes, now)
        return self.get(question_id)

    @unit_of_work
    def pass_on(self, question_id: int) -> Question:
        """The question waits for the people from now on, for good: its PM passed it on. Its history entry stays as
        it is."""
        found = self.get(question_id)
        active_task(self._tasks, found.task_id)
        if not self._questions.escalate(question_id, self._clock()):
            raise NotWaitingError(f"Question {question_id} no longer waits for its PM")
        return self.get(question_id)

    def waiting(self, limit: int, offset: int = 0, project: ProjectFilter = ANY_PROJECT) -> list[Question]:
        """The questions that wait for the people (about one project, or Home, if given), the oldest first: those
        sent to it, and those its agents' PM passed on or did not answer in time."""
        return self._questions.waiting(self._cutoff(), limit, offset, project)

    def count_waiting(self, project: ProjectFilter = ANY_PROJECT) -> int:
        return self._questions.count_waiting(self._cutoff(), project)

    def waiting_by_project(self) -> list[tuple[int | None, int]]:
        """How many questions wait for the people in each project that has any, and in Home (None)."""
        return self._questions.waiting_by_project(self._cutoff())

    def waiting_of_task(self, task_id: int) -> list[Question]:
        """Every question of an active task still waiting, whoever it waits for: the people may answer any of them."""
        active_task(self._tasks, task_id)
        return self._questions.waiting_of_task(task_id)

    def for_pm(self, pm_id: int, projects: ProjectsIn, limit: int) -> tuple[list[Question], int]:
        """The questions that wait for the agent `pm_id` as the PM of the tasks of `projects`, the oldest first, and
        how many."""
        before = self._cutoff()
        return (
            self._questions.for_pm(before, pm_id, projects, limit),
            self._questions.count_for_pm(before, pm_id, projects),
        )

    def count_for_pm(self, pm_id: int, projects: ProjectsIn) -> int:
        """How many questions wait for the agent `pm_id` as the PM of the tasks of `projects`."""
        return self._questions.count_for_pm(self._cutoff(), pm_id, projects)

    def waits_for_pm(self, question_id: int, pm_id: int) -> bool:
        return self._questions.waits_for_pm(self._cutoff(), question_id, pm_id)

    def where(self, ids: list[int]) -> dict[int, tuple[int | None, int | None, int]]:
        """{question id: (project id of its task, recipient id, its task)} of those among `ids` whose task is active."""
        return self._questions.where(ids)

    @staticmethod
    def escalates_at(question: Question) -> datetime:
        return question.asked_at + ESCALATE_AFTER

    def of_task(self, task_id: int, limit: int) -> tuple[list[Question], int]:
        """A task's newest questions, and how many it has."""
        return self._questions.of_task(task_id, limit), self._questions.count_of_task(task_id)

    def waiting_of(self, actor_id: int, project: ProjectFilter, limit: int) -> tuple[list[Question], int]:
        """An agent's newest questions still waiting, about the tasks of `project`, and how many wait."""
        return (
            self._questions.of_asker(actor_id, None, project, limit),
            self._questions.count_of_asker(actor_id, None, project),
        )

    def answered_to(
        self, actor_id: int, project: ProjectFilter, limit: int, read_at: Mapping[int, datetime]
    ) -> tuple[list[Question], int]:
        """An agent's questions about the tasks of `project` answered in the last week, or since it last read that
        task's project (`read_at`) when that is longer ago, the newest first, and how many."""
        since: datetime = self._clock() - ANSWERS_KEPT_IN_VIEW
        unread = {p: at for p, at in read_at.items() if at < since}
        return (
            self._questions.of_asker(actor_id, since, project, limit, unread),
            self._questions.count_of_asker(actor_id, since, project, unread),
        )
