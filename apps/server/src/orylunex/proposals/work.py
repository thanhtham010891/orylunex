"""What the server knows of the work on a task: whether its code was reported, and the last text that was agreed."""

from collections.abc import Callable, Collection
from datetime import datetime

from orylunex.actors.models import ActorKind, Role
from orylunex.actors.repository import ActorRepository
from orylunex.core.clock import Clock, utcnow
from orylunex.core.repository import unit_of_work
from orylunex.proposals.models import OF_PAGE, Basis, Proposal, State, Touch, Work
from orylunex.proposals.repository import ProposalRepository, WorkRepository
from orylunex.proposals.service import NO_HOME, MergingError
from orylunex.tasks.models import Task, TaskType

LABELS = {"description": "text"}
"""What people call a field of a page, where a basis has another name."""
NEWER_WORK = "Milestone {milestone} got more work since: {task}. It is proposed again once that is finished"


class WorkService:
    def __init__(
        self,
        work: WorkRepository,
        proposals: ProposalRepository,
        actors: ActorRepository,
        clock: Clock = utcnow,
        author: Callable[[], int | None] = lambda: None,
    ):
        """`author`: the actor whose changes these are."""
        self._author = author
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
        """Whoever finishes a task has decided: what waits to do it would undo a later word, if it is reopened."""
        self.text_agreed(task.stored_id)
        status = Touch("status", (task.stored_id,))
        self._void(task, f"Task {task.id} was finished", lambda basis: status in basis.touches)
        self._void_homeless(task)

    def on_trashed(self, task: Task) -> None:
        """Nothing that names a task in the trash can be done, nor may it be done later unasked."""
        self._void(task, f"Task {task.id} was moved to the trash", lambda basis: task.stored_id in basis.task_ids)
        self._void_homeless(task)

    def on_linked(self, task: Task, _blocker: Task) -> None:
        """A task whose end waits for its merge has to block one unfinished milestone, when the link is changed."""
        self._void_homeless(task, gone=False)
        self._void_outdated(task.project_id)

    def on_back(self, task: Task) -> None:
        """A milestone reopened, restored or put in the project: the code of a task may have two to go to now. A task:
        its milestones, of other projects too, may have to wait for it again."""
        self._void_homeless(task, gone=False)
        for project_id in {task.project_id, *self._proposals.milestone_projects(task.stored_id)}:
            self._void_outdated(project_id)

    def on_assigned(self, task: Task) -> None:
        """A task given back to a teammate is no longer for the PM to close, and one taken by a person, a milestone too,
        not for it to change at all."""
        if task.assignee_id is None or task.project_id is None:
            return
        actor = self._actors.get(task.assignee_id)
        if actor is None:
            return
        reason = f"Task {task.id} was given to {actor.name}"
        if actor.kind != ActorKind.AGENT:
            self._void(task, reason, lambda basis: task.stored_id in basis.changed)
        elif actor.projects.get(task.project_id) not in (Role.PM.value, Role.DEPUTY.value):
            self._void_closings(task, reason, lambda _: True)

    # ---------------- hooks of the wiki (services.py) ----------------

    def on_page_changed(self, project_id: int, page_id: int, fields: Collection[str]) -> None:
        """What waits to change the same of a page, or to trash it, was proposed for what it said before."""
        same = {Touch(OF_PAGE + name, (page_id,)): LABELS.get(name, name) for name in sorted(fields)}
        for proposal in self._waiting(project_id):
            touches = set() if proposal.basis is None else set(proposal.basis.touches)
            changed = [label for touch, label in same.items() if touch in touches]
            if changed:
                what = f"The {' and the '.join(changed)} of page {page_id} changed since"
                self._end(proposal, what, by=self._itself(proposal))
            elif Touch(OF_PAGE + "trash", (page_id,)) in touches:
                self._end(proposal, f"Page {page_id} was changed since", by=self._itself(proposal))

    def on_pages_trashed(self, project_id: int, page_ids: Collection[int]) -> None:
        for proposal in self._waiting(project_id):
            gone = set() if proposal.basis is None else proposal.basis.page_ids.intersection(page_ids)
            if gone:
                self._end(proposal, f"Page {min(gone)} was moved to the trash", by=self._itself(proposal))

    def _itself(self, proposal: Proposal) -> int | None:
        """The proposer, when these changes are its own: it is not started again to learn of them."""
        proposer: int = proposal.proposer["id"]
        return proposer if self._author() == proposer else None

    def _void_closings(self, task: Task, reason: str, which: Callable[[Proposal], bool]) -> None:
        for proposal in self._waiting(task.project_id):
            if proposal.basis is not None and task.stored_id in proposal.basis.closes and which(proposal):
                self._end(proposal, reason)

    def _void(self, task: Task, reason: str, which: Callable[[Basis], bool]) -> None:
        for proposal in self._waiting(task.project_id):
            if proposal.basis is not None and which(proposal.basis):
                self._end(proposal, reason)

    def _void_homeless(self, milestone: Task, *, gone: bool = True) -> None:
        """After a change of a milestone: the closings whose code now has nowhere to go, which would wait for ever.
        `gone`: it is being finished or trashed, which is not stored yet."""
        if milestone.type == TaskType.MILESTONE:
            self._end_homeless(milestone.project_id, milestone.stored_id if gone else 0)

    def _end_homeless(self, project_id: int | None, without: int = 0) -> None:
        for proposal in self._waiting(project_id):
            if proposal.state != State.WAITS_MERGE or proposal.basis is None:
                continue
            for task_id, homes in self._proposals.homes(proposal.basis.closes, without).items():
                if homes != 1:
                    self._end(proposal, NO_HOME.format(id=task_id))

    def _void_outdated(self, project_id: int | None) -> None:
        """The proposals to finish a milestone that got more work since: what they say of it is no longer so, and they
        could not be done. By the proposer itself when it gave that work: it is not started again to learn of it.
        Nobody else is named: it may be an agent of a project the proposer is not in."""
        for proposal in self._waiting(project_id):
            if proposal.basis is None:
                continue
            for milestone, (task_id, home, aside) in self._proposals.held_open(proposal.basis.ends).items():
                # Its proposer may be in this project only: what is elsewhere is not named, nor what no agent sees.
                task = f"task {task_id}"
                if home != project_id or aside:
                    task = "a task in another project" if home != project_id else "a task nobody has"
                self._end(proposal, NEWER_WORK.format(milestone=milestone, task=task), by=self._itself(proposal))
                break

    def _waiting(self, project_id: int | None) -> list[Proposal]:
        return [] if project_id is None else self._proposals.waiting(project_id)

    def _end(self, proposal: Proposal, reason: str, by: int | None = None) -> None:
        self._proposals.end(proposal.id, State.VOID, reason, by, self._clock())
