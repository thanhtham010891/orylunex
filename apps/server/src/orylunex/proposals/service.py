"""Proposals: a call of a PM that was checked and not saved, kept until a person decides, then run as its proposer by
an executor (assistant/executor.py, which the composition root gives: this package knows nothing of the tools)."""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Protocol

from orylunex.core.acting import current
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_optional, clean_required
from orylunex.proposals.models import MAX_REASON_LENGTH, MAX_WHY_LENGTH, Basis, Merge, Proposal, Shown, State
from orylunex.proposals.repository import ProposalRepository
from orylunex.tasks.models import ProjectsIn

MAX_WAITING_PER_PROJECT = 50
MAX_CALL_BYTES = 500_000
CALLS_KEPT = timedelta(days=30)
"""How long the call of a proposal is kept after its end."""
DECIDED_KEPT_IN_VIEW = timedelta(days=7)
"""How long an agent sees what was decided on its proposals among its work."""
MERGE_TAKES = timedelta(minutes=1)
"""How long a task is held for its merge, unless its result comes first."""
CHAIN_LOOKS_BACK = 100
"""Among how many of a project's newest proposals an earlier one of the same act is looked for."""


class AlreadyDecidedError(ConflictError):
    code = "already_decided"


class AgentsPausedError(ConflictError):
    """The proposal waits on: nothing is run while the agents of its project are paused."""

    code = "agents_paused"


class MergingError(ConflictError):
    """The code of a task is being merged: for a minute at most, nothing else changes the task or its closing. What
    was agreed meanwhile waits on."""

    code = "merging"


NO_HOME = "Task {id} no longer blocks exactly one unfinished milestone: its code has nowhere to go"


class CannotRunError(Exception):
    """A rule refuses the call now, or it would no longer do what was proposed. Any other error of an executor leaves
    the proposal waiting."""


class Executor(Protocol):
    """Runs the calls of proposals. Both are called inside a transaction."""

    def run(self, proposal: Proposal) -> None:
        """Makes the changes as the proposer. CannotRunError, or what leaves it waiting: AgentsPausedError,
        MergingError."""

    def show(self, proposal: Proposal) -> Shown:
        """What it would change now. Saves nothing."""


class ProposalService:
    def __init__(
        self,
        proposals: ProposalRepository,
        *,
        pm_of: Callable[[int], int | None],
        executor: Executor | None = None,
        clock: Clock = utcnow,
    ):
        """`pm_of`: the active PM of a project. Without an `executor`, proposals are made and read, not run."""
        self._proposals = proposals
        self._pm_of = pm_of
        self._executor = executor
        self._unit = proposals.atomic
        self._clock = clock

    @unit_of_work
    def propose(
        self,
        project_id: int,
        proposer_id: int,
        tool: str,
        call: Mapping[str, Any],
        why: str,
        basis: Basis,
        *,
        state: State = State.WAITS_PERSON,
        commit: str | None = None,
    ) -> tuple[Proposal, list[int]]:
        """Keeps a call that was checked. The proposal, and the ids of the waiting ones it takes the place of: those of
        the same act by the same agent, or by one that is no longer the PM. Another agent's refuses it."""
        why = clean_required(why, "Why", MAX_WHY_LENGTH)
        text = json.dumps(call, ensure_ascii=False)
        if len(text.encode()) > MAX_CALL_BYTES:
            raise InvalidError(f"A proposal holds at most {MAX_CALL_BYTES // 1000} KB: propose it in parts")
        now = self._clock()
        replaced = []
        for other in self._proposals.waiting(project_id):
            if not _same_act(tool, basis, other):
                continue
            if other.proposer["id"] != proposer_id and other.proposer["id"] == self._pm_of(project_id):
                raise ConflictError(f"Proposal {other.id} of {other.proposer['name']} waits to change the same")
            self._check_not_merging(other)
            replaced.append(other.id)
        if self._proposals.count_waiting(project_id) - len(replaced) >= MAX_WAITING_PER_PROJECT:
            raise InvalidError(
                f"{MAX_WAITING_PER_PROJECT} proposals of this project wait already: wait for some to be decided"
            )
        chain = self._chain(project_id, tool, basis)
        for other_id in replaced:
            self._proposals.end(other_id, State.REPLACED, "", proposer_id, now)
        made = self._proposals.add(
            project_id,
            proposer_id,
            chain,
            tool=tool,
            why=why,
            call=text,
            basis=basis,
            commit=commit,
            state=state,
            at=now,
        )
        return self.get(made), replaced

    def _chain(self, project_id: int, tool: str, basis: Basis) -> int | None:
        """The chain of the last proposal of the same act, unless that one was applied: then a new one begins."""
        for earlier in self._proposals.newest(project_id, CHAIN_LOOKS_BACK):
            if _same_act(tool, basis, earlier):
                return None if earlier.state == State.APPLIED else earlier.chain_id
        return None

    # ---------------- reading ----------------

    def get(self, proposal_id: int) -> Proposal:
        found = self._proposals.get(proposal_id)
        if found is None:
            raise NotFoundError(f"Proposal {proposal_id} not found")
        return found

    def show(self, proposal_id: int) -> tuple[Proposal, Shown, list[Proposal]]:
        """A proposal, what it would change now while it waits, and the earlier ones of its chain. The executor tries
        the call in a transaction of its own and undoes it whole. In one here, that would be saved, though empty: every
        open page would be rung (core/live.py), and ask for this again."""
        found = self.get(proposal_id)
        shown = self._executor.show(found) if found.waits and self._executor is not None else Shown()
        if found.state == State.WAITS_MERGE and found.basis is not None and shown.problem is None:
            homeless = [i for i, homes in self._proposals.homes(found.basis.closes).items() if homes != 1]
            if homeless:
                shown = replace(shown, problem=NO_HOME.format(id=homeless[0]))
        return found, shown, self._proposals.of_chain(found.chain_id, found.id)

    def waiting(self, project_id: int | None = None, task_id: int | None = None) -> list[Proposal]:
        """Those that wait, whoever for, the oldest first; those that name a task, or a page, if given."""
        found = self._proposals.waiting(project_id)
        if task_id is None:
            return found
        return [p for p in found if p.basis is not None and task_id in p.basis.task_ids | p.basis.page_ids]

    def waiting_for_people(self) -> dict[int, int]:
        """{project id: how many wait for a person}, those without any left out."""
        return self._proposals.waiting_for_people()

    def of_proposer(self, actor_id: int, projects: ProjectsIn, read_at: Mapping[int, datetime]) -> list[Proposal]:
        """An agent's proposals that wait, and those decided in the last week, or since it last read their project
        (`read_at`) when that is longer ago; the newest first."""
        since = self._clock() - DECIDED_KEPT_IN_VIEW
        unread = {p: at for p, at in read_at.items() if at < since}
        return self._proposals.of_proposer(actor_id, projects, since, unread)

    def projects_of(self, ids: Iterable[int]) -> dict[int, int]:
        return self._proposals.projects_of(ids)

    # ---------------- deciding ----------------

    def _to_decide(self, proposal_id: int) -> Proposal:
        found = self.get(proposal_id)
        if not found.waits:
            raise AlreadyDecidedError(f"Proposal {proposal_id} is already decided")
        self._check_not_merging(found)
        return found

    def _check_not_merging(self, proposal: Proposal) -> None:
        if proposal.merging_until is not None and proposal.merging_until > self._clock():
            raise MergingError(f"The code of proposal {proposal.id} is being merged: try again in a minute")

    @unit_of_work
    def approve(self, proposal_id: int, note: str = "") -> Proposal:
        """The signed-in person agrees, with a note its proposer reads, if any: the call runs now, as its proposer.
        When a rule refuses it, or it would do something else than what was proposed, nothing changes and the proposal
        is void, with the reason, and the note after it."""
        note = clean_optional(note, "A note", MAX_REASON_LENGTH)
        found = self._to_decide(proposal_id)
        if found.state == State.WAITS_MERGE:
            raise ConflictError(f"Proposal {proposal_id} is agreed: it waits for the merge of its code")
        return self._run(found, _person(), note)

    def _run(self, found: Proposal, decided_by: int | None, note: str = "") -> Proposal:
        if self._executor is None:
            raise RuntimeError("These services run no proposals")
        # Ended first: what the call changes may end the proposals that wait for the same tasks.
        self._proposals.end(found.id, State.APPLIED, note, decided_by, self._clock())
        try:
            with self._unit():
                self._executor.run(found)
        except CannotRunError as exc:
            self._proposals.failed(found.id, f"{exc}\n\nApproved with the note: {note}" if note else str(exc))
        return self.get(found.id)

    @unit_of_work
    def send_back(self, proposal_id: int, reason: str) -> Proposal:
        """The signed-in person refuses, with a reason its proposer reads."""
        reason = clean_required(reason, "A reason", MAX_REASON_LENGTH)
        self._to_decide(proposal_id)
        self._proposals.end(proposal_id, State.SENT_BACK, reason, _person(), self._clock())
        return self.get(proposal_id)

    # ---------------- merging the code of a closing ----------------

    def mergeable(self, project_id: int) -> list[Merge]:
        """The closings the runner may merge now, the first agreed first."""
        return self._proposals.mergeable(project_id)

    def last_decided(self, project_id: int, proposer_id: int) -> int:
        return self._proposals.last_decided(project_id, proposer_id)

    @unit_of_work
    def begin_merge(self, proposal_id: int) -> Merge | None:
        """The runner is about to merge the code of a closing: from now, for MERGE_TAKES at most, nothing else changes
        its task. None if it is not to be merged: it was decided meanwhile, or can no longer be done and is void."""
        found = self.get(proposal_id)
        if found.state != State.WAITS_MERGE:
            return None
        if self._executor is None:
            raise RuntimeError("These services run no proposals")
        self._proposals.merging(proposal_id, None)  # begun before, by a runner that stopped: not in its own way
        merge = next((m for m in self.mergeable(found.project_id) if m.proposal == proposal_id), None)
        problem = self._executor.show(found).problem
        if merge is None or problem is not None:
            reason = problem or "Its code, or the milestone it was to go to, is no longer as it was"
            self._proposals.end(proposal_id, State.VOID, reason, None, self._clock())
            return None
        self._proposals.merging(proposal_id, self._clock() + MERGE_TAKES)
        return merge

    @unit_of_work
    def merged(self, proposal_id: int, commit: str) -> Proposal:
        """The commit of a closing is in its milestone's branch: the task is closed. Also long after it began, as the
        runner may have died in between. One decided meanwhile stays as it is."""
        found = self.get(proposal_id)
        if found.state != State.WAITS_MERGE:
            return found
        if found.commit != commit:
            raise ConflictError(f"Proposal {proposal_id} is for another commit")
        return self._run(found, None)

    @unit_of_work
    def not_merged(self, proposal_id: int, reason: str) -> Proposal:
        """The code of a closing could not be merged, or may not be: the closing is void, for its proposer to see."""
        if self.get(proposal_id).state == State.WAITS_MERGE:
            self._proposals.end(proposal_id, State.VOID, reason[:MAX_REASON_LENGTH], None, self._clock())
        return self.get(proposal_id)

    def forget_calls(self) -> int:
        """Removes the calls of the proposals that ended CALLS_KEPT ago (a job of the scheduler)."""
        return self._proposals.forget_calls(self._clock() - CALLS_KEPT)


def _same_act(tool: str, basis: Basis, other: Proposal) -> bool:
    """Whether both change one thing; or change nothing that exists and are both a plan, or make a
    milestone of the same title: the same sent again."""
    if other.basis is None:
        return False
    if basis.acts or other.basis.acts:
        return basis.clashes(other.basis)
    return tool == other.tool and (tool == "create_plan" or bool(basis.new_titles & other.basis.new_titles))


def _person() -> int | None:
    now = current()
    return now.actor["id"] if now is not None and now.actor is not None else None
