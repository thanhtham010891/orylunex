"""The processes a run started: which they are, and their end. A command may leave the process group of its session, so
the group alone does not name them all."""

import os
import signal
import subprocess
from contextlib import suppress


def _ps(*args: str) -> list[str]:
    """Nothing when it cannot be started, on a machine out of processes or files: what is to be ended still is."""
    env = {**os.environ, "LC_ALL": "C"}
    try:
        return subprocess.run(["ps", *args], capture_output=True, text=True, check=False, env=env).stdout.splitlines()
    except OSError:
        return []


def whole_paths(path: str) -> str:
    """A `PATH` without the folders that depend on where a program starts, such as `.` or `./bin`: in a worktree, those
    are the sessions' to fill."""
    return os.pathsep.join(p for p in path.split(os.pathsep) if p.startswith("/"))


def started_at(pid: int) -> str:
    """When a process began, as `ps` says it: with its id, it names one process. Empty when it is gone."""
    return "".join(_ps("-o", "lstart=", "-p", str(pid))).strip()


def descendants(pid: int) -> dict[int, str]:
    """Every process that `pid` started, directly or not, whatever its group: its id and when it began."""
    children: dict[int, list[tuple[int, str]]] = {}
    for line in _ps("-axo", "pid=,ppid=,lstart="):
        words = line.split(None, 2)
        if len(words) == 3 and words[0].isdecimal() and words[1].isdecimal():
            children.setdefault(int(words[1]), []).append((int(words[0]), words[2].strip()))
    found: dict[int, str] = {}
    todo = [pid]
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
    for pid, began in known.items():
        if started_at(pid) == began:
            with suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
