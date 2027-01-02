"""HTTP routes that say what a project's orbit does, for everybody, and that start and stop it, for admins alone:
`/api/projects/{id}/orbit`. This server starts no program: it hands the wish on (wire.py). What can hold a path of this
machine goes to admins only."""

from collections.abc import Callable, Sequence
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.params import Depends as DependsParam

from orylunex.core.acting import current
from orylunex.core.errors import DomainError
from orylunex.core.http import Guard, PathId, ResponseModel, StrictBody, allow_query
from orylunex.orbit.api import EditorOut
from orylunex.orbit.service import OrbitService
from orylunex.orbit.wire import AwayError, Wire, mark_of


class AwayAnswerError(DomainError):
    """The program that runs the orbits does not answer. `why`: `away`, `version` or `database`."""

    status = 503
    code = "orbit_away"


class WorkingOut(ResponseModel):
    """Somebody at work now. `task` is None for the PM."""

    agent: str
    task: int | None


class UsageOut(ResponseModel):
    """Of a window of the Claude account: percent used, and until when, in seconds since 1970."""

    used: float | None
    until: float | None


class MilestoneOut(ResponseModel):
    """A finished milestone that is not in the base branch: its commit, and the one it began from. `ci`: the files of
    a CI that it changes, which run once it is pushed. `held`: why orbit did not merge it once it was approved,
    into a repository that it made: a `conflict`, in the files `conflicts`, which admins alone get; work of `earlier`
    milestones, `of`, that nobody approved, or, `behind`, that stay out themselves; `undone`: it was merged and taken
    out again; an admin is `asked`, or `refused` it; `failed`: the log says why."""

    task: int
    branch: str
    commit: str
    base: str
    ci: list[str]
    conflicts: list[str]
    held: Literal["", "conflict", "earlier", "behind", "undone", "asked", "refused", "failed"]
    of: list[int]


class CodeOut(ResponseModel):
    """The base branch as orbit last read it, `at` seconds since 1970, or 0. For admins also where its copy is, where
    the `repository` of the user is, and the milestones that are only there; others get their tasks alone. `made`:
    orbit made the repository, which is at `copy_path`, and merges an approved milestone itself. `merged`: the finished
    milestones that are in the base branch. `tasks`: those whose branch, `orylunex/task-<id>`, is in the copy."""

    branch: str
    commit: str
    at: int
    copy_path: str
    repository: str
    made: bool
    milestones: list[MilestoneOut]
    merged: list[int]
    tasks: list[int]


class OrbitOut(ResponseModel):
    """`installed`: this machine may run orbits; else nothing here can be started. `away`: why its program does not
    answer, and then nothing is known of the orbit. `missing`: what a start needs first, `configuration` or `pm`.
    `changed`: the configuration is another one than what runs was started with. `reason`: the code of why it stopped by
    itself, and `about` what an admin has to know of that. `asks`: how many questions wait for an admin."""

    installed: bool
    away: Literal["", "away", "version", "database"]
    missing: Literal["", "configuration", "pm"]
    doing: Literal["off", "starting", "running", "waiting", "restarting", "stopping", "forcing"]
    wanted: bool
    changed: bool
    reason: str
    about: dict[str, Any]
    at: str | None
    by: EditorOut | None
    step: str
    waits: str
    until: int | None
    sessions: list[WorkingOut]
    usage: dict[str, UsageOut]
    paused: bool
    silent: bool
    unread: dict[str, Any]
    code: CodeOut | None
    asks: int


class StartIn(StrictBody):
    """What an admin decided about the reason of the last stop. `folder`: the repository that is named now is the `same`
    one, moved, or a `new` one. `without`: branches that are gone, as the reason named them, with their commits."""

    folder: Literal["same", "new"] | None = None
    without: dict[str, str] | None = None


def _code(said: dict[str, Any] | None, *, admin: bool) -> dict[str, Any] | None:
    if said is None:
        return None
    milestones = said["milestones"]
    if not admin:
        milestones = [m | {"commit": "", "base": "", "ci": [], "conflicts": []} for m in milestones]
    base = {k: said[k] for k in ("branch", "commit", "at", "made", "merged", "tasks")}
    paths = {"copy_path": said["copy"], "repository": said["repository"]}
    return base | (paths if admin else dict.fromkeys(paths, "")) | {"milestones": milestones}


def orbit_out(orbit: OrbitService, project_id: int, wire: Wire, asks: int, *, admin: bool) -> dict[str, Any]:
    stored, wanted = orbit.configuration(project_id), orbit.orbit(project_id)
    installed, away = mark_of(wire.path).exists(), ""
    now: dict[str, Any] = {"doing": "off"}
    if installed:
        try:
            now = wire.ask("state", within=3, project=project_id)
        except AwayError as exc:
            away = exc.code
    unread: dict[str, Any] = now.get("unread") or {}
    return {
        "installed": installed,
        "away": away,
        "missing": "configuration" if stored.version == 0 else "pm" if orbit.pm(project_id) is None else "",
        "doing": now["doing"],
        "wanted": wanted is not None and wanted.wanted,
        "changed": wanted is not None and wanted.wanted and wanted.text_version != stored.version,
        "reason": wanted.reason if wanted else "",
        "about": wanted.about if wanted and admin else {},
        "at": wanted.changed_at.isoformat() if wanted and wanted.changed_at else None,
        "by": wanted.changed_by if wanted else None,
        "step": now.get("step", ""),
        "waits": now.get("waits") or now.get("why", ""),
        "until": now.get("until"),
        "sessions": now.get("sessions", []),
        "usage": now.get("usage", {}),
        "paused": now.get("paused", False),
        "silent": now.get("silent", False),
        "unread": unread if admin else {k: unread[k] for k in ("since", "reason") if k in unread},
        "code": _code(now.get("code"), admin=admin),
        "asks": asks,
    }


def router(
    orbit: OrbitService,
    guarded: Guard,
    admin: Sequence[DependsParam],
    is_admin: Callable[[Request], bool],
    wire: Wire,
    asks: Callable[[int], int],
) -> APIRouter:
    """`admin`: the dependency that refuses anyone but an admin; `is_admin` asks the same. `asks`: how many
    questions of a project wait."""
    api = APIRouter(prefix="/api/projects/{project_id}/orbit", dependencies=allow_query())

    @api.get("", response_model=OrbitOut)
    def state(project_id: PathId, request: Request) -> dict[str, Any]:
        return guarded(lambda: orbit_out(orbit, project_id, wire, asks(project_id), admin=is_admin(request)))

    def tell(command: str, project_id: int, **more: Any) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            orbit.configuration(project_id)  # 404 for a project that is not there
            who = current()
            try:
                wire.ask(command, project=project_id, by=who.actor if who else None, **more)
            except AwayError as exc:
                raise AwayAnswerError("The orbit service does not answer", why=exc.code) from None
            return orbit_out(orbit, project_id, wire, asks(project_id), admin=True)

        return guarded(run)

    @api.post("/start", response_model=OrbitOut, dependencies=[*admin])
    def start(project_id: PathId, body: StartIn) -> dict[str, Any]:
        """409 `orbit_not_ready` with what is `missing`. One that is on already stays as it is."""
        return tell("start", project_id, decided=body.model_dump(exclude_none=True))

    @api.post("/restart", response_model=OrbitOut, dependencies=[*admin])
    def restart(project_id: PathId) -> dict[str, Any]:
        """Stop, and start with the configuration as it is now. Nothing stops when a start would be refused."""
        return tell("restart", project_id)

    @api.post("/stop", response_model=OrbitOut, dependencies=[*admin])
    def stop(project_id: PathId) -> dict[str, Any]:
        """The sessions have 30 seconds to commit. Also while it starts, or waits to start again."""
        return tell("stop", project_id)

    @api.post("/force-stop", response_model=OrbitOut, dependencies=[*admin])
    def force_stop(project_id: PathId) -> dict[str, Any]:
        """Ends everything it started, at once."""
        return tell("force-stop", project_id)

    @api.post("/fetch", response_model=OrbitOut, dependencies=[*admin])
    def fetch(project_id: PathId) -> dict[str, Any]:
        """Looks for new commits of the base branch now."""
        return tell("fetch", project_id)

    return api
