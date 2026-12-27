"""HTTP routes of a project's team: its PM, the teammates the PM made and what an admin allows it."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictInt

from orylunex.actors.models import MAX_TEAMMATES, MODELS, Team
from orylunex.actors.roster import MAX_MADE, RosterService
from orylunex.core.http import Guard, PathId, ResponseModel, VersionedBody, allow_query

Model = Literal["opus", "sonnet", "haiku", "fable"]


class LeadOut(ResponseModel):
    """The project's PM."""

    id: int
    name: str
    disabled: bool


class TeammateOut(ResponseModel):
    """`about`: what it is for, in its PM's words. `unfinished`: how many unfinished tasks it has. `disabled`: by an
    admin; it does not work and counts for no limit."""

    id: int
    name: str
    specialty: str | None
    about: str
    model: str | None
    disabled: bool
    unfinished: int


class TeamOut(ResponseModel):
    """`max_teammates` at once, on these `models`: what the PM may choose from. `made` of `max_made`: how many were
    ever made in the project. `version`: the project's."""

    lead: LeadOut | None
    teammates: list[TeammateOut]
    max_teammates: int
    models: list[Model]
    made: int
    max_made: int
    version: int


class TeamLimitsIn(VersionedBody):
    """409 `version_conflict`, with the team as it is now, if `version` is not the project's current one. Teammates
    over a new limit stay: it holds when the PM next changes its team."""

    max_teammates: Annotated[StrictInt, Field(ge=1, le=MAX_TEAMMATES)]
    models: Annotated[list[Model], Field(min_length=1, max_length=len(MODELS))]


def team_out(team: Team) -> dict[str, Any]:
    lead, limits = team.lead, team.limits
    return {
        "lead": {"id": lead.id, "name": lead.name, "disabled": lead.disabled_at is not None} if lead else None,
        "teammates": [
            {
                "id": t.id,
                "name": t.name,
                "specialty": t.specialty,
                "about": t.about,
                "model": t.model,
                "disabled": t.disabled,
                "unfinished": team.unfinished.get(t.id, 0),
            }
            for t in team.teammates
        ],
        "max_teammates": limits.teammates,
        "models": list(limits.models),
        "made": limits.made,
        "max_made": MAX_MADE,
        "version": team.version,
    }


def router(roster: RosterService, guarded: Guard, admin: Sequence[DependsParam]) -> APIRouter:
    """`admin`: the dependency that refuses anyone but an admin, on the routes that change the team."""
    api = APIRouter(prefix="/api/projects/{project_id}/team")

    @api.get("", response_model=TeamOut, dependencies=allow_query())
    def project_team(project_id: PathId) -> dict[str, Any]:
        """The agents of a project: its PM and the PM's teammates, with what an admin allows."""
        return guarded(lambda: team_out(roster.team(project_id)))

    @api.put("/limits", response_model=TeamOut, dependencies=[*admin, *allow_query()])
    def set_limits(project_id: PathId, body: TeamLimitsIn) -> dict[str, Any]:
        """Set how many teammates the PM may have at once, and on which models."""
        return guarded(
            lambda: team_out(roster.set_limits(project_id, body.version, body.max_teammates, tuple(body.models)))
        )

    @api.delete("/{actor_id}", status_code=204, dependencies=[*admin, *allow_query()])
    def dismiss(project_id: PathId, actor_id: PathId) -> Response:
        """Take a teammate out of the project: its unfinished tasks go to the PM."""
        guarded(lambda: roster.dismiss(project_id, actor_id))
        return Response(status_code=204)

    return api
