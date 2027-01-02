"""What the runner remembers between two starts, in one JSON file replaced whole before each session; and the locks,
held as long as the processes that opened them live. Losing the file costs memory, not work."""

import fcntl
import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder, write_private
from orylunex.core.machine import on_this_machine
from orylunex.runner.team import Team

VERSION = 2
LOCK = "orbit.lock"
"""In the folder of a team, held while it works. Its first line is the process, the second says when it is `managed`."""


class OldStateError(InvalidError):
    """The state of a runner from before, which this one cannot go on from."""

    def __init__(self, folder: Path):
        super().__init__(
            f"{folder} is of an older Orylunex, whose team merged by itself. Finish or drop that work first: merge"
            " the branches orylunex/m-… you want to keep into your base branch, and keep under another name each"
            " orylunex/task-… whose commits are in none of them (git branch --no-merged). Then remove their worktrees"
            f" (git worktree list), delete every branch orylunex/…, move {folder}/state.json away, only that file,"
            " and start again"
        )


@dataclass
class Last:
    """The last run of a teammate on a task: the turn it began with, and how it ended. `end`: "" while it runs, "done"
    (or nothing to do again), "cut" (ended from outside), "again" (one more try, from `after` on)."""

    turn: int
    end: str = ""
    tries: int = 0
    after: float = 0
    away: bool = False  # the task left the agent's list since
    install: bool = False  # it ended to have a package installed


@dataclass
class Talk:
    """A Claude Code session: its id, and how many times it was resumed."""

    id: str
    resumed: int = 0
    begun: bool = True  # not yet: only named, to say that the task is stuck


@dataclass
class TaskState:
    milestone: int | None = None  # the milestone whose branch it goes into, None: the base branch
    base: str = ""  # the commit its branch was made from
    runs: int = 0  # since it last came unstuck
    installs: int = 0  # sessions resumed only because a package was added
    closed: bool = False  # finished or trashed
    # Of what a session left uncommitted when it handed over: "asked" (it was told once to commit it), "left" (it did
    # not: whoever has the task next finds it), "" (nothing known).
    leftover: str = ""
    conflict: list[str] = field(default_factory=list)  # the files its last merge met a conflict in
    unmerged: str = ""  # closed with this commit in no branch of a milestone: still to say in Orylunex
    stuck: dict[str, Any] | None = None  # why, how the task was then, and who frees it (choose.stick)
    stuck_at: str | None = None  # the tip of its branch when it was last stuck, until a person does something
    waits_owner: bool = False
    waited: dict[str, Any] | None = None  # how the task was when it began to wait for the owner
    last: dict[str, Last] = field(default_factory=dict)  # by agent id
    talks: dict[str, Talk] = field(default_factory=dict)  # by agent id
    log: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class LeadState:
    """What the lead's last session began with, and how it ended."""

    turn: int = -1
    reported: bool = False  # the code of a task it has was told since: until then it could not finish it
    decided: int = 0  # the number of the last decision on a proposal of its own
    activity: int = 0
    brief: str = ""
    handover: list[int] = field(default_factory=list)
    at: float = 0
    end: str = "never"
    tries: int = 0
    after: float = 0
    held_again: bool = False
    log: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class State:
    tasks: dict[int, TaskState] = field(default_factory=dict)
    lead: LeadState = field(default_factory=LeadState)
    names: dict[str, list[Any]] = field(default_factory=dict)  # agent id -> its name and number, as last heard
    order: list[int] = field(default_factory=list)  # the milestones whose branches were made, in that order
    merging: str = ""  # the branch the runner is moving now
    # What a milestone's branch could not take in, by "milestone:commit": {"milestone", "commit", "of", "files", "told"}
    apart: dict[str, dict[str, Any]] = field(default_factory=dict)
    setups: dict[str, str] = field(default_factory=dict)  # worktree -> digest of the packages `setup` last ran with
    waiting: list[str] = field(default_factory=list)  # what the owner is asked, in words
    tips: dict[str, str] = field(default_factory=dict)  # branch -> its commit as the runner last left it
    base: str = ""  # the commit of the base branch the owner agreed to
    seen: str = ""  # the commit of the base branch `base` was made from, empty: `base` itself
    merged: list[str] = field(default_factory=list)  # milestones that are, or were, in the base branch: their commits
    merged_at: dict[str, str] = field(default_factory=dict)  # each of them -> the commit of the base branch it was in
    dropped: list[str] = field(default_factory=list)  # commits of the base branch from before it was rewritten
    agreed: list[str] = field(default_factory=list)  # digests of what the owner agreed to
    refused: list[str] = field(default_factory=list)  # and of what they refused, while a task is stuck on it
    to_undo: list[str] = field(default_factory=list)  # of those, what a teammate is to be told to do without
    passed_over: list[str] = field(default_factory=list)  # what the team goes on without
    quota: dict[str, Any] = field(default_factory=dict)
    service: dict[str, float] = field(default_factory=dict)  # {"after", "tries"} while Claude does not answer
    probe: str = ""  # what the sandbox was last tried with
    repository: str = ""  # whose state this is
    server: str = ""
    copy: str = ""  # the id of orbit's own copy of the repository, once the team works in one

    def task(self, task_id: int) -> TaskState:
        return self.tasks.setdefault(task_id, TaskState())

    def name(self, agent_id: str) -> str:
        return str(self.names[agent_id][0]) if agent_id in self.names else agent_id


def _task(data: dict[str, Any]) -> TaskState:
    data = dict(data)
    data["last"] = {k: Last(**v) for k, v in data.get("last", {}).items()}
    data["talks"] = {k: Talk(**v) for k, v in data.get("talks", {}).items()}
    return TaskState(**data)


def decode(text: str, folder: Path | None = None, *, keeps_no: bool = False) -> State:
    """The state of a file. A session that ran when it was written was cut, as whoever wrote it is gone.
    `keeps_no`: what the team goes on without is not asked again."""
    data = json.loads(text)
    version = data.pop("version", None)
    if version == 1:
        raise OldStateError(folder or Path("state.json"))
    if version != VERSION:
        raise ValueError("another version")
    data["tasks"] = {int(k): _task(v) for k, v in data["tasks"].items()}
    data["lead"] = LeadState(**data["lead"])
    state = State(**data)
    for task in state.tasks.values():
        for last in task.last.values():
            if not last.end:  # it counts against nothing, as any run that is cut
                last.end, task.runs = "cut", max(0, task.runs - 1)
        task.waits_owner = False  # asked again
    if not keeps_no:
        state.passed_over = []  # asked again too: a no may have been a mistake
    state.lead.end = state.lead.end or "cut"
    state.waiting = []
    return state


def locks_folder() -> Path:
    return Path.home() / ".orylunex" / "orbit-locks"


def lock_of(team: Team) -> Path:
    """The file the runner of a project locks, whatever the repository: two would each end the other's sessions."""
    where = urlsplit(team.server)
    server = f"here:{where.port}" if on_this_machine(team.server) else team.server
    name = f"{team.project}_{hashlib.sha256(server.encode()).hexdigest()[:8]}.lock"
    return locks_folder() / name


def folder_before(team: Team) -> Path:
    """Where the state of a team is that was started in a terminal, up to 0.2.4: a second repository whose project has
    the same code had its own, and kept it also once the first one's was gone."""
    usual = Path.home() / ".orylunex" / "orbit" / team.project
    if team.made:  # it names none: an admin is asked about the one of before
        return usual
    real = team.repository.resolve()
    own = usual.with_name(f"{team.project}_{hashlib.sha256(str(real).encode()).hexdigest()[:8]}")
    if (own / "state.json").exists():
        return own
    try:
        kept = json.loads((usual / "state.json").read_text()).get("repository", "")
    except (OSError, ValueError, AttributeError):
        kept = ""
    return usual if not kept or Path(kept).resolve() == real else own


class Store:
    """The runner's folder of one project."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.file = folder / "state.json"
        self._written = ""  # what the file holds, once it was written here
        private_folder(folder)

    def load(self, *, keeps_no: bool = False) -> tuple[State, bool]:
        """The state, and whether a file was there that could not be read: it is kept aside. OldStateError for one of
        an older Orylunex, which stays where it is."""
        try:
            return decode(self.file.read_text(), self.folder, keeps_no=keeps_no), False
        except FileNotFoundError:
            return State(), False
        except OldStateError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError):
            self.file.replace(self.folder / "state.unreadable.json")
            return State(), True

    def save(self, state: State) -> None:
        """Nothing is written when nothing changed: it is saved after each round."""
        text = json.dumps({"version": VERSION, **asdict(state)}, indent=1)
        if text == self._written and self.file.exists():
            return
        draft = self.folder / f"state.{os.getpid()}.tmp"
        draft.unlink(missing_ok=True)
        write_private(draft, text.encode())
        draft.replace(self.file)
        self._written = text


class Lock:
    """An exclusive lock on a file, held by every process that inherited its descriptor: it is free again only once
    all of them are gone, however they ended."""

    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None

    def take(self) -> bool:
        if self.fd is not None:
            return False
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def note(self, text: str) -> None:
        """Written in the lock's file: who holds it."""
        if self.fd is not None:
            os.ftruncate(self.fd, 0)
            os.pwrite(self.fd, text.encode(), 0)

    def read(self) -> str:
        try:
            return self.path.read_text()
        except OSError:
            return ""

    def free(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


@contextmanager
def held(path: Path, note: str = "") -> Iterator[bool]:
    """Whether the lock is ours meanwhile. `note`: who holds it, written in its file."""
    lock = Lock(path)
    try:
        taken = lock.take()
        if taken and note:
            lock.note(note)
        yield taken
    finally:
        lock.free()
