"""HTTP routes of a project's orbit, for admins alone: `/api/projects/{id}/orbit/configuration`. What is written there
runs commands on this machine. Nothing of a text is logged, nor repeated in a refusal."""

from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictInt, StrictStr

from orylunex.core import orbit_config
from orylunex.core.http import MAX_ID, Guard, PathId, ResponseModel, StrictBody, allow_query
from orylunex.orbit.models import OrbitConfiguration
from orylunex.orbit.service import OrbitService


class ConfigurationIn(StrictBody):
    """The whole text. `version` is the one that was edited, 0 when there was none: refused with 409 if another came
    since."""

    text: StrictStr
    version: Annotated[StrictInt, Field(ge=0, le=MAX_ID)]


class NoteOut(ResponseModel):
    """About a key of the configuration, or a line of it, where they are known."""

    text: str
    key: str | None
    line: int | None


class EditorOut(ResponseModel):
    id: int
    name: str
    kind: str


class ConfigurationOut(ResponseModel):
    """The text of `orbit.toml`, word for word; version 0 when there is none yet. `problems`: what this version of
    Orylunex refuses in a text that an earlier one took. `suggestions` stop nothing."""

    text: str
    version: int
    updated_at: str | None
    updated_by: EditorOut | None
    problems: list[NoteOut]
    suggestions: list[NoteOut]
    example: str


def configuration_out(stored: OrbitConfiguration, data_folders: Sequence[str]) -> dict[str, Any]:
    checked = orbit_config.check(stored.text, data_folders) if stored.version else orbit_config.Checked(None)
    return {
        "text": stored.text,
        "version": stored.version,
        "updated_at": stored.updated_at.isoformat() if stored.updated_at else None,
        "updated_by": stored.updated_by,
        "problems": [asdict(p) for p in checked.problems],
        "suggestions": [asdict(s) for s in checked.suggestions],
        "example": orbit_config.EXAMPLE,
    }


def router(
    orbit: OrbitService, guarded: Guard, admin: Sequence[DependsParam], data_folders: Callable[[], Sequence[str]]
) -> APIRouter:
    """`admin`: the dependency that refuses anyone but an admin (app.py). `data_folders`: where this server keeps the
    database, the attachments and the backups, read at each request."""
    api = APIRouter(prefix="/api/projects/{project_id}/orbit", dependencies=[*admin, *allow_query()])

    @api.get("/configuration", response_model=ConfigurationOut)
    def configuration(project_id: PathId) -> dict[str, Any]:
        return guarded(lambda: configuration_out(orbit.configuration(project_id), data_folders()))

    @api.put("/configuration", response_model=ConfigurationOut)
    def configure(project_id: PathId, body: ConfigurationIn) -> dict[str, Any]:
        """Store the text, once it is checked. 422 `orbit_configuration` with `problems` when something is wrong with
        it: then nothing is stored."""
        folders = data_folders()
        return guarded(
            lambda: configuration_out(orbit.configure(project_id, body.text, body.version, folders), folders)
        )

    return api
