"""The environment of an orbit. A service has a short `PATH` and none of what a terminal sets, so the login shell of the
user is asked for it."""

import json
import os
import pwd
import selectors
import signal
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping
from pathlib import Path

from orylunex.runner.processes import signal_group

WITHIN = 10
_MARK = "--orylunex-environment--"  # a shell may print more, before and after
_ASK = f"import json, os; print({_MARK!r} + json.dumps(dict(os.environ)) + {_MARK!r})"
KEPT = ("HOME", "USER", "LOGNAME", "SHELL", "TMPDIR")


def environment(names: Iterable[str], ours: Mapping[str, str] = os.environ) -> dict[str, str]:
    """`PATH`, the language, and what the configuration `names`, as a terminal of the user has them; as this process
    has them when the shell does not answer. Nothing else of the shell is passed on."""
    told = _of_the_shell(ours.get("SHELL") or pwd.getpwuid(os.getuid()).pw_shell, ours) or dict(ours)
    wanted = {"PATH", "LANG", *names}
    found = {name: ours[name] for name in KEPT if name in ours}
    return found | {n: v for n, v in told.items() if n in wanted or n.startswith("LC_")}


def _read(process: subprocess.Popen[bytes]) -> str:
    """Until the answer is whole: a program that the shell left in the background may hold its output open."""
    said, end = b"", time.monotonic() + WITHIN
    with selectors.DefaultSelector() as ready:
        if process.stdout is None:
            return ""
        ready.register(process.stdout, selectors.EVENT_READ)
        while said.count(_MARK.encode()) < 2 and (left := end - time.monotonic()) > 0:
            if ready.select(left):
                got = os.read(process.stdout.fileno(), 65536)
                if not got:
                    break
                said += got
        process.stdout.close()
    return said.decode(errors="surrogateescape")


def _of_the_shell(shell: str, ours: Mapping[str, str]) -> dict[str, str]:
    """Interactive too: many write their `PATH` in a file that only such a shell reads."""
    command = f"'{sys.executable}' -I -c '{_ASK.replace(chr(39), chr(34))}'"
    try:
        process = subprocess.Popen(
            [shell, "-ilc", command],
            cwd=Path.home(),
            env=dict(ours),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # no terminal, which it could stop itself for
        )
    except OSError:
        return {}
    try:
        said = _read(process)
    finally:
        signal_group(process.pid, signal.SIGKILL)
        process.kill()
        process.wait()
    parts = said.split(_MARK)
    try:
        found = json.loads(parts[1]) if len(parts) == 3 else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}
