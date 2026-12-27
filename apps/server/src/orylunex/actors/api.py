"""HTTP routes of actors: everyone a task can be assigned to, and the agents of Settings → Agents, which an admin
adds, invites into projects, gives tokens, disables or removes."""

from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Response
from fastapi import Path as PathParam
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictStr

from orylunex.actors.connection import connection_settings
from orylunex.actors.models import (
    MAX_NAME_LENGTH,
    MAX_SPECIALTY_LENGTH,
    PUBLIC_ID_PATTERN,
    Access,
    Actor,
    ActorKind,
    Role,
)
from orylunex.actors.service import MAX_PROJECT_ROLES, ActorService
from orylunex.core.errors import InvalidError
from orylunex.core.http import Guard, Id, Omitted, ResponseModel, StrictBody, allow_query, list_of, partial_response

AgentId = Annotated[str, PathParam(pattern=f"^{PUBLIC_ID_PATTERN.pattern}$")]


class ActorOut(ResponseModel):
    """A person, or an AI agent. Of a person only: `access`, whether they are `disabled`, and their `version`."""

    id: int
    name: str
    kind: ActorKind
    access: Access | Omitted = None
    disabled: bool | Omitted = None
    version: int | Omitted = None


class ProjectRole(StrictBody):
    project_id: Id
    role: Role
    specialty: Annotated[
        StrictStr | None,
        Field(max_length=MAX_SPECIALTY_LENGTH, description="What it does there (frontend, qa…); empty: nothing said"),
    ] = None


class AgentAccess(StrictBody):
    """The projects an agent is a member of, with its role in each: it reaches those only."""

    projects: Annotated[list[ProjectRole], Field(max_length=MAX_PROJECT_ROLES)] = []


class AgentCreate(AgentAccess):
    name: Annotated[StrictStr, Field(max_length=MAX_NAME_LENGTH)]


class AgentAccessUpdate(AgentAccess):
    """The agent's new memberships; `version` is the version of the agent they were chosen on: 409
    `version_conflict`, with the agent as it is now, if it changed since."""

    version: Id


class AgentEdit(StrictBody):
    """`version`: the version of the agent the change was asked on: 409 `version_conflict`, with the agent as it is
    now, if it changed since."""

    version: Id


class ProjectRoleOut(ResponseModel):
    project_id: int
    role: Role
    specialty: str | None


class AgentOut(ResponseModel):
    """An agent: its id (what it connects with), its memberships, and whether it is disabled. Never its token.
    `made_by_project`: the project whose PM made it, which has no token; null for one an admin added."""

    id: str
    actor_id: int
    name: str
    projects: list[ProjectRoleOut]
    disabled: bool
    made_by_project: int | None
    created_at: str
    version: int


class McpStdio(ResponseModel):
    command: str
    args: list[str]
    env: dict[str, str]


class McpHttp(ResponseModel):
    type: str
    url: str
    headers: dict[str, str]


class McpSettings(ResponseModel):
    """`stdio`: the command an MCP client starts; `http`: the server it reaches, when the web server knows its URL
    (ORYLUNEX_MCP_URL), else null."""

    stdio: McpStdio
    http: McpHttp | None


class AgentSettings(ResponseModel):
    """What the web server knows of the agents' MCP server: its address (ORYLUNEX_MCP_URL), else null."""

    mcp_url: str | None


class AgentWithToken(ResponseModel):
    """An agent with its new token, shown this once (only its digest is kept), and the settings of an MCP client
    that connects as it."""

    agent: AgentOut
    token: str
    settings: McpSettings


def agent_out(agent: Actor) -> dict[str, Any]:
    return {
        "id": agent.public_id,
        "actor_id": agent.id,
        "name": agent.name,
        "projects": [
            {"project_id": p, "role": r, "specialty": agent.specialties.get(p)}
            for p, r in sorted(agent.projects.items())
        ],
        "disabled": agent.disabled_at is not None,
        "made_by_project": agent.made_by_project,
        "created_at": agent.created_at.isoformat(),
        "version": agent.version,
    }


def _access(body: AgentAccess) -> tuple[dict[int, str], dict[int, str]]:
    """The roles and the specialties of the memberships."""
    projects = {p.project_id: p.role.value for p in body.projects}
    if len(projects) < len(body.projects):
        raise InvalidError("A project is given twice")
    return projects, {p.project_id: p.specialty for p in body.projects if p.specialty}


def _actor_out(actor: Actor) -> dict[str, Any]:
    if actor.kind == ActorKind.AGENT:
        return actor.to_dict()
    return {
        **actor.to_dict(),
        "access": actor.access,
        "disabled": actor.disabled_at is not None,
        "version": actor.version,
    }


def router(
    actors: ActorService, guarded: Guard, db_path: Path, mcp_url: str | None, admin: Sequence[DependsParam]
) -> APIRouter:
    """`admin`: the dependency that refuses anyone but an admin (app.py), on every route of agents."""
    api = APIRouter(prefix="/api")
    agents = APIRouter(prefix="/agents", dependencies=admin)

    def with_token(agent: Actor, token: str) -> dict[str, Any]:
        settings = connection_settings(db_path, agent, token, mcp_url)
        return {"agent": agent_out(agent), "token": token, "settings": settings}

    @api.get("/actors", **partial_response(list_of(ActorOut)), dependencies=allow_query())
    def list_actors() -> list[dict[str, Any]]:
        """Everyone a task can be assigned to: the people first, then the agents, by name (at most 200)."""
        return guarded(lambda: [_actor_out(a) for a in actors.list()])

    @agents.get("", response_model=list[AgentOut], dependencies=allow_query())
    def list_agents() -> list[dict[str, Any]]:
        """The agents, by name."""
        return guarded(lambda: [agent_out(a) for a in actors.list() if a.kind == ActorKind.AGENT])

    @agents.get("/settings", response_model=AgentSettings, dependencies=allow_query())
    def agent_settings() -> dict[str, Any]:
        """The address agents reach the MCP server at, when the web server was given it; the dialog's default."""
        return {"mcp_url": mcp_url}

    @agents.post("", status_code=201, response_model=AgentWithToken, dependencies=allow_query())
    def add_agent(body: AgentCreate) -> dict[str, Any]:
        """Add an agent; 409 `actor_name_taken` if its name is an actor's already, `one_pm` if it would be the second PM
        of a project."""

        def run() -> dict[str, Any]:
            projects, specialties = _access(body)
            added = actors.add_agent(body.name, projects, specialties)
            return with_token(added.actor, added.token)

        return guarded(run)

    @agents.put("/{agent_id}/access", response_model=AgentOut, dependencies=allow_query())
    def set_access(agent_id: AgentId, body: AgentAccessUpdate) -> dict[str, Any]:
        """Set the projects an agent is a member of, with its role in each and its specialty in some, which replace the
        ones before. They apply from its next request. 409 `one_pm` if another agent is already the PM of a project
        given the role `pm`."""

        def run() -> dict[str, Any]:
            projects, specialties = _access(body)
            changed = actors.set_access(
                agent_id, projects=projects, specialties=specialties, expected_version=body.version
            )
            return agent_out(changed)

        return guarded(run)

    @agents.post("/{agent_id}/token", response_model=AgentWithToken, dependencies=allow_query())
    def new_token(agent_id: AgentId, body: AgentEdit) -> dict[str, Any]:
        """Give an agent a new token: the one before stops working at once."""

        def run() -> dict[str, Any]:
            token = actors.new_token(agent_id, expected_version=body.version)
            return with_token(actors.agent(agent_id), token)

        return guarded(run)

    @agents.post("/{agent_id}/disable", response_model=AgentOut, dependencies=allow_query())
    def disable(agent_id: AgentId, body: AgentEdit) -> dict[str, Any]:
        """Stop an agent from connecting; it stays in the history and on its tasks."""
        return guarded(lambda: agent_out(actors.set_disabled(agent_id, True, expected_version=body.version)))

    @agents.post("/{agent_id}/enable", response_model=AgentOut, dependencies=allow_query())
    def enable(agent_id: AgentId, body: AgentEdit) -> dict[str, Any]:
        return guarded(lambda: agent_out(actors.set_disabled(agent_id, False, expected_version=body.version)))

    @agents.delete("/{agent_id}", status_code=204, dependencies=allow_query())
    def remove(agent_id: AgentId) -> Response:
        """Remove an agent that did nothing; 409 if it did (disable it instead)."""
        guarded(lambda: actors.remove(agent_id))
        return Response(status_code=204)

    api.include_router(agents)
    return api
