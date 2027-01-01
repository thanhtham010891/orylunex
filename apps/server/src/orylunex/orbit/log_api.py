"""HTTP routes of the log of a project's orbit, for admins alone: `/api/projects/{id}/orbit/log`. It names paths of this
machine, and what the team runs there."""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi import Path as InPath
from fastapi.params import Depends as DependsParam

from orylunex.core.errors import NotFoundError
from orylunex.core.http import Guard, PathId, ResponseModel, allow_query
from orylunex.orbit import journal

MOST = 300


class LogRunOut(ResponseModel):
    """From a Start to its end. `at`: seconds since 1970. `by`: who pressed; empty when the service began again."""

    id: str
    at: int
    by: str


class LogLineOut(ResponseModel):
    """`place`: where it is in the log of its run. `who`: a teammate or a person, empty for orbit itself. `bad`: an
    error, and `then` what to do about it. `step`: what a session did, never what that printed. `failed`: a step that
    did not work, which the session may have done another way; and `how` it failed, in words of orbit."""

    place: int
    at: int
    who: str = ""
    task: int | None = None
    text: str
    then: str = ""
    bad: bool = False
    step: bool = False
    failed: bool = False
    how: str = ""


class LogPageOut(ResponseModel):
    """Lines in their order. `start`, `end`: the places to go on from, with `before` and `after`. `earlier`, `rest`:
    whether there may be more."""

    lines: list[LogLineOut]
    start: int
    end: int
    earlier: bool
    rest: bool


Place = Annotated[int | None, Query(ge=0, le=2 * journal.LONGEST)]


def router(
    copy_of: Callable[[int], str | None], guarded: Guard, admin: Sequence[DependsParam], folder: Callable[[], Path]
) -> APIRouter:
    """`copy_of`: the id its runs are marked with, None before the first; raises for a project that is not there.
    `folder`: the one with a folder for each project."""
    api = APIRouter(prefix="/api/projects/{project_id}/orbit/log", dependencies=[*admin])

    def of(project_id: int) -> Path:
        return folder() / str(project_id) / journal.FOLDER

    @api.get("", response_model=list[LogRunOut], dependencies=allow_query())
    def runs(project_id: PathId) -> list[dict[str, Any]]:
        """The runs that are kept, the newest first."""

        def read() -> list[dict[str, Any]]:
            copy = copy_of(project_id)
            return [] if copy is None else journal.runs(of(project_id), copy)

        return guarded(read)

    @api.get("/{run}", response_model=LogPageOut, dependencies=allow_query("before", "after", "task", "errors"))
    def page(
        project_id: PathId,
        run: Annotated[str, InPath(pattern=f"^{journal.NAME}$")],
        before: Place = None,
        after: Place = None,
        task: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
        errors: bool = False,
    ) -> dict[str, Any]:
        """The last lines; those `before` a place; or those that came `after` one. `task` and `errors` leave out the
        others."""

        def read() -> dict[str, Any]:
            if (copy := copy_of(project_id)) is not None:
                places = {"before": before, "after": after}
                found = journal.page(of(project_id), run, copy, **places, task=task, errors=errors, most=MOST)
                if found is not None:
                    return found
            raise NotFoundError("Not a run whose log is kept")

        return guarded(read)

    return api
