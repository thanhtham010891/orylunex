"""HTTP routes of proposals: people read what the PMs of the agents want to do, and decide."""

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import Field, StrictStr

from orylunex.actors.models import ActorKind
from orylunex.core.http import MAX_ID, Guard, PathId, ResponseModel, StrictBody, allow_query
from orylunex.proposals.models import MAX_REASON_LENGTH, Proposal, State
from orylunex.proposals.service import ProposalService


class ProposalActorOut(ResponseModel):
    id: int
    name: str
    kind: ActorKind


class ProposalTaskOut(ResponseModel):
    id: int
    title: str


class ProposalOut(ResponseModel):
    """A decision of a project's PM that waits, or waited. `tasks`, `pages`: the existing tasks, and pages of the wiki,
    it changes or names (empty once its call is no longer kept). `reason`: of one sent back or void; of one applied, the
    note it was approved with, if any, which also ends the reason of one that was void when approved. `not_tried`: what
    its proposer says nobody ran or looked at, if anything. `milestones`: those it finishes."""

    id: int
    project_id: int
    proposer: ProposalActorOut
    tool: str
    why: str
    not_tried: str | None
    state: State
    waits_for: str | None
    tasks: list[ProposalTaskOut]
    pages: list[ProposalTaskOut]
    milestones: list[int]
    created_at: datetime
    decided_by: ProposalActorOut | None
    decided_at: datetime | None
    reason: str


class FieldChangeOut(ResponseModel):
    name: str
    before: str | None
    after: str | None


class ChangeOut(ResponseModel):
    """One change. `task`: an existing task; `page`: one of the wiki; `new`: the place of a new one among those
    the call makes, from 1. The same for the task that blocks it, of a link."""

    act: str
    task: int | None
    page: int | None
    new: int | None
    title: str
    milestone: bool
    fields: list[FieldChangeOut]
    blocked_by: int | None
    blocked_by_new: int | None


class PlanTaskOut(ResponseModel):
    task: int | None = None
    new: int | None = None


class PlanConflictOut(ResponseModel):
    """A task planned to start (`of`, `starts`) before one it waits for ends. It stops nothing."""

    of: PlanTaskOut
    starts: str
    waits_for: PlanTaskOut
    blocker_due: str


class PlanOutcomeOut(ResponseModel):
    working_days: int
    critical_path: list[PlanTaskOut]
    last_due_date: str | None
    without_due_date: list[PlanTaskOut]
    conflicts: list[PlanConflictOut]
    conflicts_left_out: int


class TextOut(ResponseModel):
    """The description of a task it finishes: the one last agreed, and the one of now."""

    task: int
    agreed: str
    now: str


class ProposalDetailOut(ProposalOut):
    """With what it would change if it ran now, while it waits. `problem`: what would stop it. `earlier`: the
    proposals of the same act before it."""

    changes: list[ChangeOut]
    plan: PlanOutcomeOut | None
    texts: list[TextOut]
    problem: str | None
    earlier: list[ProposalOut]


class ApproveIn(StrictBody):
    note: Annotated[StrictStr, Field(max_length=MAX_REASON_LENGTH, description="What its proposer should know")] = ""


class SendBackIn(StrictBody):
    reason: Annotated[StrictStr, Field(min_length=1, max_length=MAX_REASON_LENGTH, description="What should change")]


Titles = Callable[[Iterable[int]], dict[int, str]]


def router(proposals: ProposalService, titles: Titles, guarded: Guard) -> APIRouter:
    """`titles`: {number: title} of the active tasks, and the pages, also in the trash, among some numbers."""
    api = APIRouter(prefix="/api")

    def out(found: list[Proposal]) -> list[dict[str, Any]]:
        named = titles({t for p in found if p.basis is not None for t in p.basis.task_ids | p.basis.page_ids})

        def those(numbers: Iterable[int]) -> list[dict[str, Any]]:
            return [{"id": n, "title": named[n]} for n in numbers if n in named]

        return [
            {
                "id": p.id,
                "project_id": p.project_id,
                "proposer": p.proposer,
                "tool": p.tool,
                "why": p.why,
                "not_tried": p.not_tried,
                "state": p.state,
                "waits_for": p.waits_for,
                "tasks": those(sorted(p.basis.task_ids) if p.basis else ()),
                "pages": those(p.basis.pages if p.basis else ()),
                "milestones": sorted(p.basis.milestones if p.basis else ()),
                "created_at": p.created_at,
                "decided_by": p.decided_by,
                "decided_at": p.decided_at,
                "reason": p.reason,
            }
            for p in found
        ]

    @api.get("/proposals", response_model=list[ProposalOut], dependencies=allow_query("project", "task", "person"))
    def waiting_proposals(
        project: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
        task: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
        person: Annotated[bool, Query(description="Only those that wait for a person")] = False,
    ) -> list[dict[str, Any]]:
        """The proposals that wait, whoever for, the oldest first: of one project, or naming one task or page."""

        def run() -> list[dict[str, Any]]:
            found = proposals.waiting(project, task)
            return out([p for p in found if not person or p.state == State.WAITS_PERSON])

        return guarded(run)

    @api.get("/proposals/{proposal_id}", response_model=ProposalDetailOut, dependencies=allow_query())
    def one_proposal(proposal_id: PathId) -> dict[str, Any]:
        """One proposal, with what it would change now."""

        def run() -> dict[str, Any]:
            found, shown, earlier = proposals.show(proposal_id)
            return out([found])[0] | {
                "changes": shown.changes,
                "plan": shown.plan,
                "texts": shown.texts,
                "problem": shown.problem,
                "earlier": out(earlier),
            }

        return guarded(run)

    @api.post("/proposals/{proposal_id}/approve", response_model=ProposalOut, dependencies=allow_query())
    def approve(proposal_id: PathId, body: ApproveIn | None = None) -> dict[str, Any]:
        """Agree, with a note its proposer reads, if any: its changes are made now, as its proposer's. When they no
        longer can be as proposed, nothing changes and its state is `void`, with the reason. 409 if it was already
        decided, or while the agents are paused."""
        return guarded(lambda: out([proposals.approve(proposal_id, body.note if body else "")])[0])

    @api.post("/proposals/{proposal_id}/send-back", response_model=ProposalOut, dependencies=allow_query())
    def send_back(proposal_id: PathId, body: SendBackIn) -> dict[str, Any]:
        """Refuse, with a reason its proposer reads; 409 if it was already decided."""
        return guarded(lambda: out([proposals.send_back(proposal_id, body.reason)])[0])

    return api
