"""One project's orbit, from Start to its end. A thread of its own does all of it, one thing after the other, so that a
project whose disk or shell hangs holds up no other."""

import logging
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, SimpleQueue
from typing import Any

from orylunex.core.orbit_config import Configuration, check
from orylunex.manager.child import Child
from orylunex.manager.diary import Diary
from orylunex.manager.sharing import Sharing
from orylunex.manager.watch import Left, Watch, end_all
from orylunex.runner.loop import STOP_GRACE
from orylunex.runner.processes import descendants, started_at
from orylunex.runner.state import LOCK, Lock

log = logging.getLogger("orylunex.manager")


@dataclass(frozen=True)
class Times:
    """Seconds."""

    stop: float = 60  # an orbit that is not gone by then is ended by force
    again: tuple[float, ...] = (10, 30, 60)  # after an end nobody asked for; one more within the hour stops it
    hour: float = 3600
    missing: float = 20  # until a start nobody pressed is tried again
    missing_for: float = 600
    write: float = 5  # until a question is written down again


WAITED_FOR = ("server", "locked", "login", "copy")
"""Why a start fails that may be over soon, when every service of the machine begins at once."""
UNKNOWN = ("unknown", "stopped", "folders")
"""Ends that nobody asked for, and after which another start may do better. `folders`: another one of Orylunex came."""


@dataclass(frozen=True)
class Begin:
    """What an orbit is started with, read from the database just before."""

    text: str
    fields: Mapping[str, Any]


@dataclass
class Books:
    """What a keeper writes down, of its project."""

    begin: Callable[[], Begin | str]  # with a new token; "": it is wanted off; else why it cannot be, a code
    copy: Callable[[], str]  # the id of its copy of the repository, which its log is marked with
    ended: Callable[[], None]  # its token is good for nothing any more
    stopped_by_itself: Callable[[str, dict[str, Any]], None]
    environment: Callable[[Configuration], dict[str, str]]
    asks: Callable[[dict[str, Any]], bool | None]  # gives the answer it has already
    closed: Callable[[str, str], str]  # a question, and how; gives the name of who answered


@dataclass
class _Now:
    doing: str = "off"
    fields: dict[str, Any] = field(default_factory=dict)


class Keeper:
    def __init__(
        self,
        project: int,
        folder: Path,
        books: Books,
        watch: Watch,
        sharing: Sharing,
        changed: Callable[[int], None],
        times: Times,
    ):
        """`folder`: that of the project, where the runner keeps its state and its locks."""
        self.project, self._folder, self._books = project, folder, books
        self._watch, self._sharing, self._changed, self._times = watch, sharing, changed, times
        self._diary = Diary(folder)
        self._told: SimpleQueue[Callable[[], None]] = SimpleQueue()
        self._now = _Now()
        self._child: Child | None = None
        self._ended: dict[str, Any] | None = None  # the last thing the child said
        self._account = ""
        self._configuration: Configuration | None = None
        self._deadline: tuple[float, Callable[[], None]] | None = None
        self._ends: list[float] = []  # when it ended without being asked, within the last hour
        self._pressed = self._ran = False
        self._trying_since = 0.0
        self._decided: Mapping[str, Any] = {}
        self._asked: tuple[Mapping[str, Any], str] | None = None  # the last start: its decisions, and who pressed
        self._token_is_out = False
        self._unwritten: deque[dict[str, Any]] = deque()  # what it asks, until the database has it
        self.commands = threading.Lock()  # held by who writes down what is wanted, and tells it here
        self._stopping = self._closing = self._hurry = False
        self._look_for_old: Callable[[], None] | None = None  # while it waits for one
        self.closed = threading.Event()
        threading.Thread(target=self._run, daemon=True, name=f"project {project}").start()

    # ---------------- from any thread ----------------

    def state(self) -> dict[str, Any]:
        now = self._now
        return {"doing": now.doing, **now.fields}

    def start(self, decided: Mapping[str, Any], by: str) -> None:
        """`by`: the name of who pressed."""
        self._ask_for(decided, by)

    def go_on(self) -> None:
        """After a restart of the manager: nobody pressed."""
        self._ask_for({}, "")

    def _ask_for(self, decided: Mapping[str, Any], by: str) -> None:
        """Kept beside what is told: one that is ending begins again by itself, and must know this then."""
        self._asked = decided, by
        if self._now.doing == "off":  # whoever pressed must not read that once more
            self._show("starting", step="begin")
        self._told.put(self._start)

    def wait_for_old(self) -> None:
        """It is off; an orbit that a killed manager left may still be ending."""
        self._told.put(lambda: self._after_old(self._off))

    def stop(self, by: str) -> None:
        self._asked = None
        self._told.put(lambda: self._stop(by))

    def force(self, by: str) -> None:
        self._asked = None
        self._told.put(lambda: self._force(by))

    def fetch(self, by: str) -> None:
        self._told.put(lambda: self._fetch(by))

    def tell(self, kind: str, **fields: Any) -> None:
        self._told.put(lambda: self._child.tell(kind, **fields) if self._child is not None else None)

    def close(self) -> None:
        """The manager ends: the orbit stops, and stays wanted as it is."""
        self._told.put(self._close)

    # ---------------- its thread ----------------

    def _run(self) -> None:
        while not self.closed.is_set():
            due = self._deadline
            try:
                do = self._told.get(timeout=None if due is None else max(0.0, due[0] - time.monotonic()))
            except Empty:
                self._deadline, do = None, due[1] if due is not None else self._show_again
            try:
                do()
            except Exception:
                log.exception("project %s", self.project)
                self._failed()

    def _failed(self) -> None:
        """Such as a database that nobody can write in now."""
        try:
            self._end_child()
        except Exception:
            log.exception("project %s: what it started may not have ended", self.project)
        self._stopping = False
        try:
            self._finish("unknown", {})
        except Exception:
            log.exception("project %s", self.project)
            self._off()

    def _in(self, seconds: float, do: Callable[[], None]) -> None:
        self._deadline = (time.monotonic() + seconds, do)

    def _show(self, doing: str, **fields: Any) -> None:
        if (doing, fields) != (self._now.doing, self._now.fields):
            self._now = _Now(doing, fields)
            self._changed(self.project)

    def _show_again(self) -> None:
        self._changed(self.project)

    def _off(self) -> None:
        self._stopping, self._deadline = False, None
        try:
            self._end_token()
        except Exception:
            if not self._closing:  # the next manager ends it
                log.exception("project %s", self.project)
                self._in(5, self._off)
                return
        self._diary.off()
        self._show("off")
        if self._closing:
            self.closed.set()

    # ---------------- the start ----------------

    def _start(self) -> None:
        if self._child is None and not self._closing:
            self._after_old(self._begin)
        elif not self._stopping:
            self._asked = None  # it is on already, and stays as it is
        # Else it runs, or still stops: then it begins again once that is over (_gone), as it is wanted on.

    def _after_old(self, then: Callable[[], None]) -> None:
        """An orbit of a manager that was killed saw its input close, and stops: it is waited for, and ended by force
        when it is late. One in a terminal is nobody's to end here: the start says that it is there."""
        since = time.monotonic()

        def look() -> None:
            old = managed_by_another(self._folder / LOCK)
            if old is not None and not self._hurry and time.monotonic() - since < self._times.stop:
                self._look_for_old = look
                self._show("stopping", sessions=[])
                self._in(0.5, look)
                return
            self._look_for_old, self._hurry = None, False
            if old is not None:
                self._show("forcing")
                pid, began = old
                self._clean(end_all(pid, began, descendants(pid), self._folder / "locks"))
            then()

        look()

    def _begin(self) -> None:
        self._deadline = None
        begin = self._books.begin()
        if begin == "":
            self._off()
            return
        copy = self._books.copy()
        asked, self._asked = self._asked, None
        if asked is not None:
            (self._decided, by), self._ends = asked, []
            self._pressed, self._trying_since = bool(by), time.monotonic()
            self._diary.begins(by, copy)
        self._diary.tries(copy, () if isinstance(begin, str) else begin.fields["asked"])
        if isinstance(begin, str):
            self._stop_for(begin, {})
            return
        self._token_is_out = True
        self._show("starting", step="begin")
        found = check(begin.text, begin.fields["folders"])
        if found.configuration is None:
            wrong = [{"text": p.text, "key": p.key, "line": p.line} for p in found.problems]
            self._end_token()
            self._finish("configuration", {"problems": wrong})
            return
        self._configuration = found.configuration
        self._account = str(Path(found.configuration.claude_config_dir or "~/.claude").expanduser().resolve())
        self._ran, self._ended = False, None
        env = self._books.environment(found.configuration)
        self._child = Child(
            {**begin.fields, "text": begin.text, "decided": self._decided, "pressed": self._pressed},
            env,
            self._watch,
            self._hear,
        )

    # ---------------- while it runs ----------------

    def _hear(self, child: Child, said: dict[str, Any] | None) -> None:
        """From the thread that reads what it says."""
        if said is not None and said.get("kind") == "may-start" and self._configuration is not None:
            yes, why = self._sharing.ask(self.project, self._account, self._configuration.quota)
            child.tell("may-start", id=said.get("id"), yes=yes, why=why)
        elif said is not None and said.get("kind") == "gives-back":
            self._sharing.give_back(self.project)
        else:
            self._told.put(lambda: self._heard(child, said))

    def _heard(self, child: Child, said: dict[str, Any] | None) -> None:
        if child is not self._child:
            return
        if said is None:
            self._unwritten.clear()  # the next one is given what is open, and asks the rest again
            self._gone()
        elif said.get("kind") == "ended":
            self._ended = said
        elif said.get("kind") == "said":
            self._diary.said(said)
        elif said.get("kind") in ("asks", "closed"):
            if said["kind"] == "asks":
                self._diary.asks(said)
            self._unwritten.append(said)
            if len(self._unwritten) == 1:  # else it waits its turn
                self._write_down(child)
        elif said.get("kind") == "state":
            fields = {k: v for k, v in said.items() if k not in ("kind", "doing", "account")}
            if isinstance(said.get("account"), dict):
                self._sharing.note(self.project, self._account, said["account"])
            doing = str(said.get("doing"))
            if doing == "starting":
                self._diary.starting(fields)
            else:
                self._ran, self._decided = True, {}
            if self._stopping:
                self._show(self._now.doing, **self._now.fields | {"sessions": fields.get("sessions", [])})
            else:
                self._show(doing, **fields)

    def _write_down(self, child: Child) -> None:
        """What it asks, in the order it came. A database that nobody can write in now ends no team: tried again."""
        while child is self._child and self._unwritten:
            said = self._unwritten[0]
            try:
                if said["kind"] == "closed":
                    self._diary.closed(said, self._books.closed(str(said["key"]), str(said["how"])))
                elif (yes := self._books.asks(said)) is not None:
                    child.tell("answer", key=said["key"], yes=yes)
            except sqlite3.OperationalError:
                log.warning("project %s: a question is written down later", self.project, exc_info=True)
                again = threading.Timer(self._times.write, self._told.put, (lambda: self._write_down(child),))
                again.daemon = True
                again.start()
                return
            except Exception:  # such as a project that was deleted meanwhile
                log.exception("project %s", self.project)
            self._unwritten.popleft()

    # ---------------- the end ----------------

    def _fetch(self, by: str) -> None:
        if self._child is not None:
            self._diary.pressed("asks for new commits of the base branch now", by)
            self._child.tell("fetch")

    def _stop(self, by: str = "") -> None:
        if by and self._now.doing != "off":
            self._diary.pressed("stops it", by)
        if self._child is None:
            if self._look_for_old is None:  # nothing runs: a start that waits is over
                self._off()
            return
        if not self._stopping:
            self._stopping = True
            sessions = self._now.fields.get("sessions", [])
            self._show("stopping", until=int(time.time()) + STOP_GRACE, sessions=sessions)
            self._child.tell("stop")
            self._in(self._times.stop, self._force)

    def _force(self, by: str = "") -> None:
        if by and self._now.doing != "off":
            self._diary.pressed("stops it by force", by)
        elif self._child is not None:
            self._diary.left("it does not end by itself: ended by force")
        if self._child is None:
            if self._look_for_old is None:
                self._off()
            else:
                self._hurry = True
                self._look_for_old()
            return
        self._stopping = True
        self._show("forcing")
        self._gone()

    def _close(self) -> None:
        self._closing = True
        if self._child is None:
            self._off()
        else:
            self._stop()

    def _end_child(self) -> None:
        if self._child is not None:
            child, self._child = self._child, None
            try:
                self._clean(child.end(self._folder / "locks"))
            finally:
                self._sharing.drop(self.project)
            self._end_token()

    def _end_token(self) -> None:
        if self._token_is_out:
            self._books.ended()
            self._token_is_out = False

    def _clean(self, left: Left) -> None:
        if not left.sure:
            self._diary.left("nobody can tell whether all it started ended: ps does not answer")
            log.warning("project %s: ps does not answer: nobody can tell whether all of its orbit ended", self.project)
        elif left.pids:
            self._diary.left(f"could not be ended: process {', '.join(map(str, left.pids))}")
            log.warning("project %s: could not be ended: process %s", self.project, ", ".join(map(str, left.pids)))

    def _gone(self) -> None:
        """It said nothing more, or is ended by force: what it started is ended in any case."""
        asked, said = self._stopping, self._ended or {"code": "unknown", "why": "", "about": {}}
        self._end_child()
        self._stopping, self._deadline = False, None
        if self._closing or asked:
            self._off()
            if not self._closing:
                self._begin()  # Start may have been pressed while it stopped
            return
        self._finish(str(said.get("code")), {"why": str(said.get("why", "")), **(said.get("about") or {})})

    def _finish(self, code: str, about: dict[str, Any]) -> None:
        now = time.monotonic()
        if self._closing:
            self._off()
        elif code in WAITED_FOR and not self._pressed and not self._ran:
            if now - self._trying_since < self._times.missing_for:
                self._try_again(self._times.missing, code, about)
            else:
                self._stop_for(code, about)
        elif code in UNKNOWN:
            self._ends = [at for at in self._ends if now - at < self._times.hour] + [now]
            if len(self._ends) > len(self._times.again):
                self._stop_for("unknown" if code == "stopped" else code, about)
            else:
                self._pressed, self._trying_since = False, now
                self._try_again(self._times.again[len(self._ends) - 1], code, about)
        else:
            self._stop_for(code, about)

    def _try_again(self, seconds: float, why: str, about: dict[str, Any]) -> None:
        self._diary.again(why, about, seconds)
        self._show("restarting", until=int(time.time() + seconds), why=why)
        self._in(seconds, lambda: self._after_old(self._begin))

    def _stop_for(self, code: str, about: dict[str, Any]) -> None:
        try:
            self._books.stopped_by_itself(code, about)  # first: when that fails, the run goes on, and its log too
        except sqlite3.OperationalError:  # such as on the same full disk: its reason is kept until it can be written
            log.warning("project %s: why it stopped is written down later", self.project, exc_info=True)
            self._show("restarting", until=int(time.time() + self._times.write), why=code)
            self._in(self._times.write, lambda: self._stop_for(code, about))
            return
        self._diary.stopped(code, about)
        self._off()


def managed_by_another(path: Path) -> tuple[int, str] | None:
    """The orbit that works in a folder and was started by a manager, though not by this one: its process, and when it
    began. None also for one in a terminal."""
    lock = Lock(path)
    if not path.exists() or lock.take():
        lock.free()
        return None
    first, _, second = lock.read().partition("\n")
    pid, _, began = first.partition(" ")
    ours = second.strip() == "managed" and pid.isdecimal() and began and started_at(int(pid)) == began
    return (int(pid), began) if ours else None
