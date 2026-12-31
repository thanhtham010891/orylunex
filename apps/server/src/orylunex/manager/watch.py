"""What the orbits started, looked at every second, and the end of all of it. A process that left its group and lost its
parent is only known by whoever saw it before."""

import os
import signal
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from orylunex.runner.processes import Processes, descendants, kill_left, processes, signal_group, states
from orylunex.runner.state import LOCK

EVERY = 1.0
STOPPED_WITHIN = 10.0
"""Seconds until all of it is stopped, and nothing new appears: a process told to stop still ends the call it is in, and
may have started another one by then."""
GONE_WITHIN = 5.0


class Watch:
    """One look serves all orbits, in a thread of its own, and only while there is one."""

    def __init__(self, look: Callable[[], Processes] = processes):
        self._look = look
        self._known: dict[int, dict[int, str]] = {}
        self._lock, self._any = threading.Lock(), threading.Event()
        threading.Thread(target=self._run, daemon=True, name="watch").start()

    def add(self, pid: int) -> None:
        with self._lock:
            self._known[pid] = {}
        self._any.set()

    def remove(self, pid: int) -> dict[int, str]:
        """What it started and that lived at the last look: the ids, and when each began."""
        with self._lock:
            found = self._known.pop(pid, {})
            if not self._known:
                self._any.clear()
        return found

    def _run(self) -> None:
        while self._any.wait():
            now = self._look()
            with self._lock:
                for pid, known in self._known.items():
                    self._known[pid] = descendants(pid, known, now)
            time.sleep(EVERY)


@dataclass(frozen=True)
class Left:
    """What could not be ended. `sure`: `ps` answered; else nobody can tell what is left."""

    pids: tuple[int, ...] = ()
    sure: bool = True


def noted(locks: Path, orbit: int) -> dict[int, str]:
    """The sessions named in the locks of a project's worktrees: one may be younger than the last look. Only when this
    `orbit` has the folder: another one may work there, in a terminal."""
    found: dict[int, str] = {}
    with suppress(OSError, UnicodeDecodeError):  # without one, nobody else has it
        if locks.with_name(LOCK).read_text().partition(" ")[0] != str(orbit):
            return found
    for path in locks.glob("*.lock"):
        with suppress(OSError, UnicodeDecodeError):
            pid, _, began = path.read_text().strip().partition(" ")
            if pid.isdecimal() and began:
                found[int(pid)] = began
    return found


def end_all(pid: int, began: str, known: dict[int, str], locks: Path) -> Left:
    """Ends an orbit and everything it started, at once. All of it is stopped first, until nothing new is found: a
    session that goes on would start commands faster than they are ended. `began`: when the orbit did, empty for a child
    of this process that nobody waited for yet, whose id is still its own."""
    found = {**noted(locks, pid), **known}
    if began:
        found[pid] = began
    else:
        signal_group(pid, signal.SIGSTOP)
    sure, end = False, time.monotonic() + STOPPED_WITHIN
    stopped: set[int] = set()
    while time.monotonic() < end:
        still = {
            p for p, state in states(stopped if began else {pid, *stopped}).items() if state not in "TZ"
        }  # before the list is made
        now = processes()
        if not now:
            break
        found = {p: at for p, at in descendants(pid, found, now).items() if p != os.getpid()}
        new = found.keys() - stopped
        if not new and not still:
            sure = True
            break
        for each in new:
            _signal(each, signal.SIGSTOP)
        stopped |= new
    if not began:  # its group too: what it started since the last look, and left behind in a crash
        signal_group(pid, signal.SIGKILL)
        _signal(pid, signal.SIGKILL)
    for each in stopped:  # they were looked at a moment ago, and are stopped: their ids are still theirs
        signal_group(each, signal.SIGKILL)
        _signal(each, signal.SIGKILL)
    kill_left(found)
    return _look_until_gone(found) if sure else Left(tuple(sorted(found)), sure=False)


def _look_until_gone(found: dict[int, str]) -> Left:
    end = time.monotonic() + GONE_WITHIN
    while True:
        now = processes()
        left = {p for p, began in found.items() if p in now and now[p][1] == began}
        left = {p for p, state in states(left).items() if state != "Z"} if left else left
        if (now and not left) or time.monotonic() > end:
            return Left(tuple(sorted(left)), sure=bool(now))
        time.sleep(0.05)


def _signal(pid: int, number: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.kill(pid, number)
