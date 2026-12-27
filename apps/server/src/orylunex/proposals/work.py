"""What the server knows of the work on a task: whether its code was reported, and the last text that was agreed."""

from collections.abc import Callable, Collection
from datetime import datetime

from orylunex.actors.models import ActorKind, Role
from orylunex.actors.repository import ActorRepository
from orylunex.core.clock import Clock, utcnow
from orylunex.core.repository import unit_of_work
from orylunex.proposals.models import Proposal, State, Work
from orylunex.proposals.repository import ProposalRepository, WorkRepository
from orylunex.proposals.service import MergingError
from orylunex.tasks.models import Task


class WorkService:
    def __init__(
        self, work: WorkRepository, proposals: ProposalRepository, actors: ActorRepository, clock: Clock = utcnow
    ):
        self._work = work
        self._proposals = proposals
        self._actors = actors
        self._unit = work.atomic
        self._clock = clock

    def of(self, task_id: int) -> Work:
        return self._work.of([task_id]).get(task_id, Work())

    def many(self, task_ids: Collection[int]) -> dict[int, Work]:
        found = self._work.of(task_ids)
        return {i: found.get(i, Work()) for i in task_ids}

    # ---------------- the code of a task ----------------

    @unit_of_work
    def opened(self, task_id: int) -> None:
        """A session begins to work on the task: its code is not known until it is reported."""
        self._work.set_code(task_id, "unreported", None)

    @unit_of_work
    def reported(self, task: Task, commit: str | None) -> None:
        """The code of a task after a session: the commit at the tip of its branch, or none. A closing that waits for
        another commit is void."""
        self._work.set_code(task.stored_id, "commit" if commit else "none", commit)
        self._void_closings(task, f"The code of task {task.id} changed", lambda p: p.commit != commit)

    def unreported(self, project_id: int) -> list[int]:
        return self._work.unreported(project_id)

    # ---------------- its agreed text ----------------

    def text_changes(self, task: Task, *, by_a_person_before: bool) -> None:
        """An agent is about to change the description of an unfinished task: the text of now is kept if a person wrote
        it, or if none is kept yet."""
        if by_a_person_before or self.of(task.stored_id).agreed_text is None:
            self._work.set_text(task.stored_id, task.description)

    def text_agreed(self, task_id: int) -> None:
        """The description of now is the agreed one."""
        self._work.forget_text(task_id)

    # ---------------- hooks of the tasks (services.py) ----------------

    def check_not_merging(self, task: Task) -> None:
        """Refuses a change of a task whose code is being merged."""
        if task.project_id is not None and task.id in self._proposals.being_merged(task.project_id, self._clock()):
            raise MergingError(f"The code of task {task.id} is being merged: try again in a minute")

    def on_closed(self, task: Task, _at: datetime) -> None:
        self.text_agreed(task.stored_id)

    def on_assigned(self, task: Task) -> None:
        """A task given back to a teammate is no longer to be closed."""
        if task.assignee_id is None or task.project_id is None:
            return
        actor = self._actors.get(task.assignee_id)
        if actor is None or actor.kind != ActorKind.AGENT:
            return
        if actor.projects.get(task.project_id) not in (Role.PM.value, Role.DEPUTY.value):
            self._void_closings(task, f"Task {task.id} was given to {actor.name}", lambda _: True)

    def _void_closings(self, task: Task, reason: str, which: Callable[[Proposal], bool]) -> None:
        if task.project_id is None:
            return
        for proposal in self._proposals.waiting(task.project_id):
            closes = proposal.basis is not None and task.stored_id in proposal.basis.closes
            if closes and which(proposal):
                self._proposals.end(proposal.id, State.VOID, reason, None, self._clock())
