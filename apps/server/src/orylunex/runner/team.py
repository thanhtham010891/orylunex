"""The team of a project as the runner works with it: its configuration, which an admin wrote on the web, its lead with
the token of this run, and the folders of orbit. Who else works, the lead decides in Orylunex."""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from orylunex.core.machine import on_this_machine
from orylunex.core.orbit import MODELS as MODELS
from orylunex.core.orbit import PRIVATE as PRIVATE
from orylunex.core.orbit import Limits as Limits
from orylunex.core.orbit import QuotaLimits as QuotaLimits
from orylunex.core.orbit_config import WORKSPACES, Author, Configuration, Programs


@dataclass(frozen=True)
class Lead:
    """The PM of the project: the one agent whose token the runner holds."""

    id: str
    token: str
    model: str


@dataclass(frozen=True)
class Team:
    project: str
    server: str
    repository: Path
    base_branch: str
    lead: Lead
    path: Path  # where orbit keeps its state
    number: int  # of the project in Orylunex
    workspace: Path  # orbit's own folder of the project, with its copy of the repository
    made: bool = False  # orbit made the repository: it is the one in its own folder, and holds the only code
    author: Author = field(default_factory=Author)
    programs: Programs = field(default_factory=Programs)
    socket: str = ""  # of the program that manages the orbits, which no session may reach
    setup: tuple[str, ...] = ()
    setup_runs_scripts: bool = False
    check: str = ""
    allowed_tools: tuple[str, ...] = ()  # what every teammate may run beside git and the check
    claude_config_dir: str = ""
    private_paths: tuple[str, ...] = ()
    guarded: tuple[str, ...] = ()
    sandbox: bool = True
    network: tuple[str, ...] = ()
    localhost: bool = False
    allow_read: tuple[str, ...] = ()
    env: tuple[str, ...] = ()
    limits: Limits = field(default_factory=Limits)
    quota: QuotaLimits = field(default_factory=QuotaLimits)

    @property
    def worktrees(self) -> Path:
        return self.workspace / "worktrees"


def managed(
    made: Configuration,
    *,
    number: int,
    project: str,
    server: str,
    lead: Lead,
    folders: tuple[str, ...],
    socket: str = "",
) -> Team:
    """The team of a configuration written on the web. `folders`: where Orylunex keeps its data."""
    workspace = Path(WORKSPACES).expanduser() / str(number)
    taken = {f.name: getattr(made, f.name) for f in fields(Team) if hasattr(made, f.name)}
    return Team(
        **taken
        | {
            "private_paths": tuple(dict.fromkeys((*folders, *made.private_paths))),
            "repository": made.repository or workspace / "repository",
        },
        made=made.repository is None,
        project=project,
        server=server,
        lead=lead,
        path=Path.home() / ".orylunex" / "orbit" / str(number),
        number=number,
        workspace=workspace,
        socket=socket,
    )


def not_named(team: Team, folders: Any) -> str:
    """What to change in the configuration: `folders` are those where Orylunex says that its backups are, which may be
    newer than this team. Empty when the sessions can read none of them, or when it is on another machine."""
    wrong = _open_among(team, folders) if isinstance(folders, list) else ""
    return wrong if wrong and on_this_machine(team.server) else ""


def _open_among(team: Team, folders: list[Any]) -> str:
    # As they are written: of a link the sandbox may close the link alone. The server sends the folders themselves.
    closed = [Path(p).expanduser() for p in (*PRIVATE, *team.private_paths)]
    opened = [Path(p).resolve() for p in team.allow_read]
    for path in (Path(str(folder)) for folder in folders):
        if not path.is_dir():  # its disk is not connected, or it is in a container, with paths of its own
            continue
        if not any(path.is_relative_to(p) for p in closed):
            return (
                f"Orylunex keeps backups of its data in {path}, which the sessions could read: add that folder to"
                f" private_paths in the configuration"
            )
        if any(path.is_relative_to(p) or p.is_relative_to(path) for p in opened):
            return (
                f"allow_read opens {path}, where Orylunex keeps backups of its data: take that out of the configuration"
            )
    return ""
