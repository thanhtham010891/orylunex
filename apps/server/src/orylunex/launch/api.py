"""HTTP route of Start orbit: `POST /api/projects/{id}/orbit-file`. The answer holds tokens: nothing of it, nor of the
body, is logged."""

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter
from fastapi.params import Depends as DependsParam
from pydantic import AfterValidator, Field, StrictStr, field_validator

from orylunex.actors.models import PUBLIC_ID_PATTERN
from orylunex.core.errors import InvalidError
from orylunex.core.http import Guard, Id, PathId, ResponseModel, StrictBody, allow_query
from orylunex.core.machine import (
    MAX_BRANCH,
    MAX_CHECK_COMMAND,
    MAX_MCP_URL,
    MAX_REPOSITORY,
    clean_branch,
    clean_check_command,
    clean_mcp_url,
    clean_repository,
    clean_setup,
    no_control,
    one_command,
)
from orylunex.launch.models import (
    MAX_AGENTS,
    Does,
    Machine,
    Model,
)
from orylunex.launch.service import Chosen, LaunchService

PUBLIC_ID = f"^{PUBLIC_ID_PATTERN.pattern}$"


def _check(value: str) -> str:
    """The check command of an orbit file runs without a shell."""
    one_command(clean_check_command(value), "The check command")
    return value.strip()


def _setup(value: str) -> str:
    try:
        clean_setup(no_control(value, "The setup command"))
    except InvalidError as exc:
        if "without setup_runs_scripts" not in str(exc):
            raise
        raise InvalidError(
            f"{exc}. For another one, leave it empty here, and give `setup` and `setup_runs_scripts = true` in the"
            " written file"
        ) from None
    return value.strip()


class AgentChoice(StrictBody):
    """One checked agent of an orbit file, and what it does there; `version` is the one the dialog read."""

    id: Annotated[StrictStr, Field(pattern=PUBLIC_ID)]
    version: Id
    does: Does
    model: Model


class OrbitFileRequest(StrictBody):
    repository: Annotated[StrictStr, Field(max_length=MAX_REPOSITORY), AfterValidator(clean_repository)]
    base_branch: Annotated[StrictStr, Field(max_length=MAX_BRANCH), AfterValidator(clean_branch)]
    check_command: Annotated[StrictStr, Field(max_length=MAX_CHECK_COMMAND), AfterValidator(_check)] = ""
    setup: Annotated[StrictStr, Field(max_length=MAX_CHECK_COMMAND), AfterValidator(_setup)] = ""
    merge_status: Annotated[StrictStr, Field(min_length=1, max_length=30)] = "Ready to merge"
    mcp_url: Annotated[StrictStr, Field(max_length=MAX_MCP_URL), AfterValidator(clean_mcp_url)]
    agents: Annotated[list[AgentChoice], Field(min_length=1, max_length=MAX_AGENTS)]

    @field_validator("agents")
    @classmethod
    def _once(cls, agents: list[AgentChoice]) -> list[AgentChoice]:
        if len({a.id for a in agents}) < len(agents):
            raise InvalidError("An agent is given twice")
        return agents


class OrbitFile(ResponseModel):
    """The orbit file `orylunex orbit` reads on the owner's machine. It holds new tokens. `other_projects`: the codes of
    the other projects its agents work in, whose files stop."""

    text: str
    filename: str
    other_projects: list[str]


def router(
    launch: LaunchService, guarded: Guard, admin: Sequence[DependsParam], data_folders: Sequence[str]
) -> APIRouter:
    """`admin`: the dependency that refuses anyone but an admin (app.py). `data_folders`: where this server keeps the
    database and the attachments."""
    api = APIRouter(prefix="/api")

    @api.post("/projects/{project_id}/orbit-file", response_model=OrbitFile, dependencies=[*admin, *allow_query()])
    def orbit_file(project_id: PathId, body: OrbitFileRequest) -> dict[str, Any]:
        """Write the orbit file of the project's checked agents, each with a new token; Orylunex runs nothing. 409
        `version_conflict` when one agent changed since, and no token is issued."""
        machine = Machine(
            body.repository, body.base_branch, body.check_command, body.mcp_url, body.setup, body.merge_status
        )
        chosen = [Chosen(a.id, a.version, a.does, a.model) for a in body.agents]
        written = guarded(lambda: launch.file(project_id, machine, chosen, data_folders))
        return {"text": written.text, "filename": written.filename, "other_projects": written.other_projects}

    return api
