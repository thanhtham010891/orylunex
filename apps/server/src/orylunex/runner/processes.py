"""The processes a run started: which they are, and their end. A command may leave the process group of its session, so
the group alone does not name them all."""

import os
import signal
import subprocess
from collections.abc import Iterable, Mapping
from contextlib import suppress
from pathlib import Path
from types import MappingProxyType

PATIENCE = 10
"""Seconds for `ps` and `lsof`: one thread decides everything, and a slow network disk can hold them."""

type Processes = dict[int, tuple[int, str]]
"""By id: who started it, and when it began."""


def _ps(*args: str) -> list[str]:
    """Nothing when it cannot be started, on a machine out of processes or files: what is to be ended still is."""
    env = {**os.environ, "LC_ALL": "C", "TZ": "UTC"}  # a start time stays the same when the time zone changes
    try:
        return subprocess.run(
            ["ps", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=PATIENCE,
        ).stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return []


def whole_paths(path: str) -> str:
    """A `PATH` without the folders that depend on where a program starts, such as `.` or `./bin`: in a worktree, those
    are the sessions' to fill."""
    return os.pathsep.join(p for p in path.split(os.pathsep) if p.startswith("/"))


def started_at(pid: int) -> str:
    """When a process began, as `ps` says it: with its id, it names one process. Empty when it is gone."""
    return "".join(_ps("-o", "lstart=", "-p", str(pid))).strip()


def states(pids: Iterable[int]) -> dict[int, str]:
    """What `ps` calls the state of each that is there: `T` stopped, `Z` ended while nobody asked how, or another."""
    found: dict[int, str] = {}
    if not (asked := ",".join(map(str, pids))):
        return found
    for line in _ps("-o", "pid=,stat=", "-p", asked):
        pid, _, state = line.strip().partition(" ")
        if pid.isdecimal():
            found[int(pid)] = state.strip()[:1]
    return found


def this_one() -> str:
    """This process, as the note of a lock names it."""
    return f"{os.getpid()} {started_at(os.getpid())}"


def processes() -> Processes:
    """Every process of the machine now; none when `ps` does not answer."""
    found = {}
    for line in _ps("-axo", "pid=,ppid=,lstart="):
        words = line.split(None, 2)
        if len(words) == 3 and words[0].isdecimal() and words[1].isdecimal():
            found[int(words[0])] = (int(words[1]), words[2].strip())
    return found


def descendants(
    pid: int, known: Mapping[int, str] = MappingProxyType({}), now: Processes | None = None
) -> dict[int, str]:
    """Every process that `pid` started, directly or not, whatever its group: its id and when it began. Those `known`
    from before are among them while they live, also when who started them is gone."""
    now = processes() if now is None else now
    if not now:
        return dict(known)
    children: dict[int, list[tuple[int, str]]] = {}
    for child, (parent, began) in now.items():
        children.setdefault(parent, []).append((child, began))
    found = {p: began for p, began in known.items() if p in now and now[p][1] == began}
    todo = [pid, *found]
    while todo:
        for child, began in children.get(todo.pop(), []):
            if child not in found:
                found[child] = began
                todo.append(child)
    return found


def signal_group(pid: int, number: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, number)


def kill_left(known: dict[int, str]) -> None:
    """Ends those of `known` that still live: the start time tells them from a later process with the same id."""
    now = processes() if known else {}
    for pid, began in known.items():
        if pid in now and now[pid][1] == began:
            with suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)


def holders(path: Path) -> list[int]:
    """The processes that have a file open, but this one: who holds a lock. None when that cannot be told."""
    found = set()
    if Path("/proc/self/fd").is_dir():
        for link in Path("/proc").glob("[0-9]*/fd/*"):
            with suppress(OSError):  # it ended, or is another user's
                if os.readlink(link) == str(path.resolve()):
                    found.add(int(link.parts[2]))
    else:
        with suppress(OSError, subprocess.TimeoutExpired):
            said = subprocess.run(
                ["lsof", "-t", "--", str(path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
                timeout=PATIENCE,
            ).stdout
            found = {int(word) for word in said.split() if word.isdecimal()}
    return sorted(found - {os.getpid()})
