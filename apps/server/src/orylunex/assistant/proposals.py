"""`get_proposal`: a decision that waits, as whoever weighs it reads it."""

from typing import Annotated, Any

from pydantic import Field, StrictInt

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ProposalRef
from orylunex.assistant.toolbox import Tool
from orylunex.assistant.views import actor_view, compact, local_time
from orylunex.core.http import StrictBody
from orylunex.proposals.models import Proposal

PAGE_CHARACTERS = 30_000
"""How much of the changes one answer holds: long descriptions come in pages."""


class GetProposalInput(StrictBody):
    id: Annotated[ProposalRef, Field(description="From the tool that proposed it, or `my_work.proposals`")]
    offset: Annotated[StrictInt, Field(ge=0, le=1_000, description="How many changes to skip")] = 0


def proposal_view(proposal: Proposal, code: str, zone: str) -> dict[str, Any]:
    decided = proposal.decided_at
    return compact(
        {
            "proposal": proposal.id,
            "project": code,
            "tool": proposal.tool,
            "why": proposal.why,
            "not_tried": proposal.not_tried,
            "state": proposal.state.value,
            "waits_for": proposal.waits_for,
            "proposed_at": local_time(proposal.created_at, zone),
            "decided_by": actor_view(proposal.decided_by),
            "decided_at": local_time(decided, zone) if decided else None,
            "reason": proposal.reason,
        }
    )


def _page(changes: list[dict[str, Any]], offset: int) -> tuple[list[dict[str, Any]], int | None]:
    """The changes from `offset` that fit, at least one, and where the next ones start."""
    shown: list[dict[str, Any]] = []
    characters = 0
    for change in changes[offset:]:
        characters += sum(len(f["before"] or "") + len(f["after"] or "") for f in change["fields"]) + 100
        if shown and characters > PAGE_CHARACTERS:
            break
        shown.append(change)
    end = offset + len(shown)
    return shown, end if end < len(changes) else None


class Proposals:
    def __init__(self, access: Access):
        self._a = access

    def get_proposal(self, data: GetProposalInput) -> dict[str, Any]:
        view = self._a.view
        proposal, shown, earlier = view.proposal(data.id)
        zone, code = view.timezone(), view.membership.code_of(proposal.project_id)
        changes, following = _page(shown.changes, data.offset)
        plan = shown.plan or {}
        return proposal_view(proposal, code, zone) | compact(
            {
                "changes": [
                    compact(
                        {
                            **{k: v for k, v in change.items() if k != "fields"},
                            "fields": [compact(f) for f in change["fields"]],
                        }
                    )
                    for change in changes
                ],
                "next_offset": following,
                "problem": shown.problem,
                "texts": shown.texts if data.offset == 0 else None,
                "plan_outcome": compact(plan) if data.offset == 0 else None,
                "earlier": [proposal_view(p, code, zone) for p in earlier[-10:]],
            }
        )

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "get_proposal",
                "One proposal of a project where you are the PM: why, who it waits for, what it would change if it ran"
                " now (`changes`: a new task is `new`, by its place, an existing one `task`, and a page of the wiki"
                " `page`; the next ones with"
                " `offset`), of a plan its critical path (`plan_outcome`), what would stop it (`problem`), of a task it"
                " finishes the text last agreed beside the one of now (`texts`), and what became of the earlier ones"
                " (`earlier`).",
                GetProposalInput,
                self.get_proposal,
                tries=True,
            )
        ]
