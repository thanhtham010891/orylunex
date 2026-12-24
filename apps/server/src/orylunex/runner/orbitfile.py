"""The orbit file: who works, on which repository, and within which limits. Written once by the owner (or the dialog
Start orbit), checked here before anything runs, and never changed by the runner. It holds the agents' tokens."""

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
    clean_mcp_url,
    clean_repository,
    clean_setup,
    on_this_machine,
    one_command,
)

DOES = ("develop", "review", "test", "plan")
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
class TeamAgent:
    id: str
    name: str
    does: str
    token: str
    model: str = "sonnet"
    allowed_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class Team:
    project: str
    server: str
    repository: Path
    base_branch: str
    agents: tuple[TeamAgent, ...]
    path: Path
    setup: tuple[str, ...] = ()
    setup_runs_scripts: bool = False
    check: str = ""
    merge_status: str = "Ready to merge"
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
    def pm(self) -> TeamAgent:
        return next(a for a in self.agents if a.does == "plan")

    @property
    def merger(self) -> TeamAgent:
        """Who merges: the first reviewer, or the first developer of a team without one."""
        reviewers = [a for a in self.agents if a.does == "review"]
        return reviewers[0] if reviewers else next(a for a in self.agents if a.does == "develop")

    @property
    def worktrees(self) -> Path:
        return self.repository.with_name(self.repository.name + "-team")

    def merges(self, agent: TeamAgent) -> bool:
        """Whether a task in `merge_status` is a merge for this agent: for every reviewer, or for `merger`."""
        return agent.does == "review" or agent.id == self.merger.id

    def agent(self, agent_id: str) -> TeamAgent:
        return next(a for a in self.agents if a.id == agent_id)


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


def _agent(table: Any) -> TeamAgent:
    if not isinstance(table, dict):
        raise InvalidError("agents is a list of tables")
    agent = TeamAgent(
        id=_take(table, "id", str),
        name=_take(table, "name", str),
        does=_take(table, "does", str),
        token=_take(table, "token", str),
        model=_take(table, "model", str, "sonnet"),
        allowed_tools=_texts(table, "allowed_tools"),
    )
    _nothing_left(table, f"agent {agent.name}")
    if not _AGENT_ID.fullmatch(agent.id) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,39}", agent.name):
        raise InvalidError(f"agent {agent.id}: not the id and the name of an agent")
    if agent.does not in DOES:
        raise InvalidError(f"agent {agent.name}: does is one of {', '.join(DOES)}")
    if agent.model not in MODELS:
        raise InvalidError(f"agent {agent.name}: model is one of {', '.join(MODELS)}")
    if not _TOKEN.fullmatch(agent.token):
        raise InvalidError(f"agent {agent.name}: its token is not an Orylunex token")
    return agent


def _absolute(paths: tuple[str, ...], what: str) -> tuple[str, ...]:
    found = [str(Path(p).expanduser()) for p in paths if p != NOT_ON_THIS_MACHINE]
    if any(not p.startswith("/") or p == "/" for p in found):
        raise InvalidError(f"{what}: each is an absolute folder, not /")
    return tuple(found)


def parse(text: str, path: Path) -> Team:
    try:
        table = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InvalidError(f"not an orbit file: {exc}") from None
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
        merge_status=_take(table, "merge_status", str, Team.merge_status),
        claude_config_dir=_take(table, "claude_config_dir", str, ""),
        private_paths=_absolute(private, "private_paths"),
        guarded=_texts(table, "guarded"),
        sandbox=_take(table, "sandbox", bool, True),
        network=_texts(table, "network"),
        localhost=_take(table, "localhost", bool, False),
        allow_read=_absolute(_texts(table, "allow_read"), "allow_read"),
        env=_texts(table, "env"),
        limits=_numbers(_take(table, "limits", dict, {}), Limits, "limits", 1000),
        quota=_numbers(_take(table, "quota", dict, {}), QuotaLimits, "quota", 100),
        agents=tuple(_agent(a) for a in _take(table, "agents", list)),
    )
    _nothing_left(table, "The orbit file")
    _check(team, private)
    return team


def _check(team: Team, private: tuple[str, ...]) -> None:
    if not _CODE.fullmatch(team.project):
        raise InvalidError("project is a project's code, in capitals")
    one_command(team.check, "check")
    if [a.does for a in team.agents].count("plan") != 1 or not any(a.does == "develop" for a in team.agents):
        raise InvalidError("A team has exactly one agent that plans, and at least one that develops")
    if len({a.id for a in team.agents}) < len(team.agents):
        raise InvalidError("An agent is given twice")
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
            raise InvalidError(f"allow_read: {opened} would open {closed[0]}, which is private: name folders inside it")
    if not private and on_this_machine(team.server):
        raise InvalidError(
            "private_paths: name the folder of Orylunex's database, which who opens it can change as you; or"
            f' ["{NOT_ON_THIS_MACHINE}"] when it is not on this machine'
        )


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
