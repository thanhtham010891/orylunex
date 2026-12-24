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

from orylunex.core.files import private_folder, write_private
from orylunex.runner.orbitfile import Team

VERSION = 1


@dataclass
class Last:
    """The last run of an agent on a task: the pair (turn, step) it began with, and how it ended. `end`: "" while it
    runs, "done" (or nothing to do again), "cut" (ended from outside), "again" (one more try, from `after` on)."""

    turn: int
    step: str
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
    milestone: int | None = None  # the milestone whose branch it goes into
    base: str = ""  # the commit its branch was made from
    runs: int = 0  # since it last came unstuck
    installs: int = 0  # sessions resumed only because a package was added
    clean: str = ""  # the commit its worktree goes back to: a session that may change nothing works there
    closed: bool = False  # finished or trashed
    asked_commit: bool = False  # its developer was once told to commit what it left
    stuck: dict[str, Any] | None = None
    waits_owner: bool = False
    waited: dict[str, Any] | None = None  # how the task was when it began to wait for the owner
    last: dict[str, Last] = field(default_factory=dict)  # by agent id
    talks: dict[str, Talk] = field(default_factory=dict)  # by "agent id:step"
    log: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PmState:
    turn: int = -1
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
    pm: PmState = field(default_factory=PmState)
    order: list[int] = field(default_factory=list)  # the milestones whose branches were made, in that order
    handed: list[int] = field(default_factory=list)  # milestones all of whose tasks were once finished
    merging: str = ""  # the branch a merge session may move now
    setups: dict[str, str] = field(default_factory=dict)  # worktree -> digest of the packages `setup` last ran with
    waiting: list[str] = field(default_factory=list)  # what the owner is asked, in words
    tips: dict[str, str] = field(default_factory=dict)  # branch -> its commit as the runner last left it
    base: str = ""  # the commit of the base branch the owner agreed to
    agreed: list[str] = field(default_factory=list)  # digests of what the owner agreed to
    quota: dict[str, Any] = field(default_factory=dict)
    service: dict[str, float] = field(default_factory=dict)  # {"after", "tries"} while Claude does not answer
    probe: str = ""  # what the sandbox was last tried with
    repository: str = ""  # whose state this is
    server: str = ""

    def task(self, task_id: int) -> TaskState:
        return self.tasks.setdefault(task_id, TaskState())


def _task(data: dict[str, Any]) -> TaskState:
    data = dict(data)
    data["last"] = {k: Last(**v) for k, v in data.get("last", {}).items()}
    data["talks"] = {k: Talk(**v) for k, v in data.get("talks", {}).items()}
    return TaskState(**data)


def decode(text: str, *, at_work: bool = False) -> State:
    """The state of a file. A session that ran when it was written was cut, as whoever wrote it is gone; unless it is
    still `at_work`, and the state is only looked at."""
    data = json.loads(text)
    if data.pop("version", None) != VERSION:
        raise ValueError("another version")
    data["tasks"] = {int(k): _task(v) for k, v in data["tasks"].items()}
    data["pm"] = PmState(**data["pm"])
    state = State(**data)
    if at_work:
        return state
    for task in state.tasks.values():
        for last in task.last.values():
            if not last.end:  # it counts against nothing, as any run that is cut
                last.end, task.runs = "cut", max(0, task.runs - 1)
        task.waits_owner = False  # asked again
    state.pm.end = state.pm.end or "cut"
    state.waiting = []
    return state


def folder_of(team: Team) -> Path:
    """The runner's folder of a project: a second repository whose project has the same code has its own, and keeps it
    also once the first one's is gone."""
    usual = Path.home() / ".orylunex" / "orbit" / team.project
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
        private_folder(folder)

    def load(self) -> tuple[State, bool]:
        """The state, and whether a file was there that could not be read: it is kept aside."""
        try:
            return decode(self.file.read_text()), False
        except FileNotFoundError:
            return State(), False
        except (ValueError, TypeError, KeyError, AttributeError):
            self.file.replace(self.folder / "state.unreadable.json")
            return State(), True

    def save(self, state: State) -> None:
        text = json.dumps({"version": VERSION, **asdict(state)}, indent=1)
        draft = self.folder / f"state.{os.getpid()}.tmp"
        draft.unlink(missing_ok=True)
        write_private(draft, text.encode())
        draft.replace(self.file)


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
def held(path: Path) -> Iterator[bool]:
    lock = Lock(path)
    try:
        yield lock.take()
    finally:
        lock.free()
