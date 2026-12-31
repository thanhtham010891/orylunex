"""The sessions a killed runner left, each known by the lock of its folder."""

import signal
import time
from collections.abc import Callable
from pathlib import Path

from orylunex.runner.processes import descendants, holders, kill_left, signal_group, started_at
from orylunex.runner.state import Lock


def end_leftovers(locks: Path, say: Callable[[str], None]) -> None:
    for path in sorted(locks.glob("*.lock")):
        lock = Lock(path)
        if not lock.take():
            _end(lock, say)
        lock.free()


def _end(lock: Lock, say: Callable[[str], None]) -> None:
    pid, _, began = lock.read().partition(" ")
    name = lock.path.stem
    if not pid.isdecimal() or not began or started_at(int(pid)) != began:
        say(f"{name}: {who_holds(lock)} still works there and is not known: end it yourself")
        return
    say(f"{name}: ends the session a killed runner left")
    left = descendants(int(pid))
    for number in (signal.SIGTERM, signal.SIGKILL):
        signal_group(int(pid), number)
        for _ in range(50):
            if lock.take():
                kill_left(left)
                return
            time.sleep(0.1)
    kill_left(left)


def who_holds(lock: Lock) -> str:
    """What holds a lock: the processes, when that can be told."""
    found = [str(pid) for pid in holders(lock.path)]
    return f"process {', '.join(found)}" if found else "something"
