"""The orbit file: who leads the team, on which repository, and within which limits. Written once by the owner (or the
dialog Start orbit), checked here before anything runs, and never changed by the runner. It holds the token of the
lead; who else works, the lead decides in Orylunex."""

import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from orylunex.core.errors import InvalidError
from orylunex.core.files import readable_by_others
from orylunex.core.machine import (
    clean_branch,
    clean_check_command,
    clean_config_dir,
    clean_mcp_url,
    clean_repository,
    clean_setup,
    on_this_machine,
    one_command,
)

MODELS = ("opus", "sonnet", "haiku", "fable")
NOT_ON_THIS_MACHINE = "none"
# What would make a session led astray reach the owner's accounts, beside the private paths of the orbit file.
PRIVATE = (
    "~/.orylunex",
    "~/.ssh",
    "~/.aws",
    "~/.azure",
    "~/.kube",
    "~/.docker",
    "~/.gnupg",
    "~/.netrc",
    "~/.gitconfig",
    "~/.config/git",
    "~/.git-credentials",
    "~/.npmrc",
    "~/.config/gcloud",
    "~/.config/gh",
    "~/.claude",
    "~/.claude.json",
    "~/Library/Keychains",
)
# A key, a token, a base address or another provider: with one, `claude -p` is billed apart from the subscription.
_NEVER_PASSED = re.compile(r"(ANTHROPIC_|CLAUDE_CODE_USE_|CLAUDE_CODE_OAUTH|AWS_BEARER|ORYLUNEX_).*")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_AGENT_ID = re.compile(r"act_[0-9a-z]{8}")
_TOKEN = re.compile(r"oryl_[A-Za-z0-9_-]+")
_CODE = re.compile(r"[A-Z][A-Z0-9-]{1,9}")
_DOMAIN = re.compile(r"(\*\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class Limits:
    sessions: int = 3
    unfinished_tasks: int = 5
    minutes: int = 60
    turns: int = 200
    runs_per_task: int = 20
    pm_every_minutes: int = 60


@dataclass(frozen=True)
class QuotaLimits:
    """Shares in percent of the account's windows: the rest is the owner's own use."""

    no_new_work_from: int = 60
    stop_from: int = 80
    week_stop_from: int = 85
    week_ahead: int = 10


@dataclass(frozen=True)
class Lead:
    """The PM of the project: the one agent whose token the runner holds."""

    id: str
    token: str
    model: str = "sonnet"


@dataclass(frozen=True)
class Team:
    project: str
    server: str
    repository: Path
    base_branch: str
    lead: Lead
    path: Path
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
    limits: Limits = Limits()
    quota: QuotaLimits = QuotaLimits()

    @property
    def worktrees(self) -> Path:
        return self.repository.with_name(self.repository.name + "-team")


def _take[T](table: dict[str, Any], key: str, kind: type[T], default: T | None = None) -> T:
    value = table.pop(key, default)
    if value is None:
        raise InvalidError(f"{key} is missing")
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise InvalidError(f"{key} is not a {kind.__name__}")
    return value


def _texts(table: dict[str, Any], key: str) -> tuple[str, ...]:
    found = _take(table, key, list, [])
    if any(not isinstance(v, str) or not v.strip() or re.search(r"[\x00-\x1f]", v) for v in found):
        raise InvalidError(f"{key} is a list of texts")
    return tuple(v.strip() for v in found)


def _nothing_left(table: dict[str, Any], where: str) -> None:
    if table:
        raise InvalidError(f"{where} does not take: {', '.join(sorted(table))}")


def _numbers[N: (Limits, QuotaLimits)](table: dict[str, Any], kind: type[N], where: str, most: int) -> N:
    names = {f.name for f in fields(kind)}
    given = {k: _take(table, k, int) for k in list(table) if k in names}
    _nothing_left(table, where)
    if any(not 1 <= v <= most for v in given.values()):
        raise InvalidError(f"{where}: each number is 1 to {most}")
    return kind(**given)


def _lead(table: dict[str, Any]) -> Lead:
    lead = Lead(
        id=_take(table, "id", str), token=_take(table, "token", str), model=_take(table, "model", str, Lead.model)
    )
    _nothing_left(table, "lead")
    if not _AGENT_ID.fullmatch(lead.id):
        raise InvalidError(f"lead: {lead.id} is not the id of an agent")
    if lead.model not in MODELS:
        raise InvalidError(f"lead: model is one of {', '.join(MODELS)}")
    if not _TOKEN.fullmatch(lead.token):
        raise InvalidError("lead: its token is not an Orylunex token")
    return lead


def _absolute(paths: tuple[str, ...], what: str) -> tuple[str, ...]:
    found = [str(Path(p).expanduser()) for p in paths if p != NOT_ON_THIS_MACHINE]
    if any(not p.startswith("/") or p == "/" for p in found):
        raise InvalidError(f"{what}: each is an absolute folder, not /")
    if any({".", ".."} & set(p.split("/")) for p in found):  # they are compared as text
        raise InvalidError(f"{what}: each is written without . or .. between its /")
    return tuple(found)


def parse(text: str, path: Path) -> Team:
    try:
        table = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InvalidError(f"not an orbit file: {exc}") from None
    if "agents" in table:
        raise InvalidError(
            f"{path} is of an older Orylunex, which named every agent: the lead forms the team now. Write it again"
            " from Start orbit, in the project's Settings"
        )
    runs_scripts = _take(table, "setup_runs_scripts", bool, False)
    private = _texts(table, "private_paths")
    team = Team(
        path=path,
        project=_take(table, "project", str),
        server=clean_mcp_url(_take(table, "server", str)),
        repository=Path(clean_repository(_take(table, "repository", str))),
        base_branch=clean_branch(_take(table, "base_branch", str)),
        setup=clean_setup(_take(table, "setup", str, ""), runs_scripts),
        setup_runs_scripts=runs_scripts,
        check=clean_check_command(_take(table, "check", str, "")),
        allowed_tools=_texts(table, "allowed_tools"),
        claude_config_dir=clean_config_dir(_take(table, "claude_config_dir", str, "")),
        private_paths=_absolute(private, "private_paths"),
        guarded=_texts(table, "guarded"),
        sandbox=_take(table, "sandbox", bool, True),
        network=_texts(table, "network"),
        localhost=_take(table, "localhost", bool, False),
        allow_read=_absolute(_texts(table, "allow_read"), "allow_read"),
        env=_texts(table, "env"),
        limits=_numbers(_take(table, "limits", dict, {}), Limits, "limits", 1000),
        quota=_numbers(_take(table, "quota", dict, {}), QuotaLimits, "quota", 100),
        lead=_lead(_take(table, "lead", dict)),
    )
    _nothing_left(table, "The orbit file")
    _check(team, private)
    return team


def _check(team: Team, private: tuple[str, ...]) -> None:
    if not _CODE.fullmatch(team.project):
        raise InvalidError("project is a project's code, in capitals")
    one_command(team.check, "check")
    for name in team.env:
        if not _NAME.fullmatch(name) or _NEVER_PASSED.fullmatch(name):
            raise InvalidError(f"env: {name} is never passed on to a session")
    if any(not _DOMAIN.fullmatch(d) for d in team.network):
        raise InvalidError("network is a list of domains")
    if any(g.startswith("/") or ".." in Path(g).parts for g in team.guarded):
        raise InvalidError("guarded is a list of files and folders inside the repository")
    home = [str(Path(p).expanduser()) for p in (*PRIVATE, team.claude_config_dir) if p]
    for opened in team.allow_read:  # what it opens is open, private or not
        closed = [p for p in (str(team.path), *home, *team.private_paths) if Path(p).is_relative_to(opened)]
        if closed:
            raise InvalidError(
                f"allow_read: {opened} would open {closed[0]}, which is private: leave it out, or name what is inside"
            )
    if not private and on_this_machine(team.server):
        raise InvalidError(
            "private_paths: name the folder of Orylunex's database, which who opens it can change as you; or"
            f' ["{NOT_ON_THIS_MACHINE}"] when it is not on this machine'
        )


def not_named(team: Team, folders: Any) -> str:
    """What to change in the orbit file: `folders` are those where Orylunex says that its backups are, which may be
    newer than the file. Empty when the sessions can read none of them, or when it is on another machine."""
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
                f" private_paths in {team.path}"
            )
        if any(path.is_relative_to(p) or p.is_relative_to(path) for p in opened):
            return f"allow_read opens {path}, where Orylunex keeps backups of its data: take that out of {team.path}"
    return ""


def load(path: Path) -> Team:
    """The team of a file only its owner can read, and no repository holds: one `git add .` would commit its tokens."""
    inside = next((p for p in path.resolve().parents if (p / ".git").exists()), None)
    if inside is not None and path.exists():
        raise InvalidError(
            f"{path} holds tokens and is inside the git repository {inside}: move it to a folder of its own outside"
        )
    if readable_by_others(path) is not None:
        raise InvalidError(f"{path} holds tokens and other users can read it: run chmod 600 on it")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InvalidError(f"{path} cannot be read: {type(exc).__name__}") from None
    return parse(text, path.resolve())
