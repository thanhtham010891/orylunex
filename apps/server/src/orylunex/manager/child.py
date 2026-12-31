"""One orbit as a child of the manager: a process of the runner, told what to do through a pipe, and heard through
another."""

import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from queue import SimpleQueue
from typing import Any

from orylunex.manager.watch import GONE_WITHIN, Left, Watch, end_all
from orylunex.runner.pipe import LONGEST


class Child:
    """`hear`: takes each thing it says, and None once it says nothing more, which is its end; from a thread of its
    own."""

    def __init__(
        self,
        begin: Mapping[str, Any],
        env: Mapping[str, str],
        watch: Watch,
        hear: Callable[["Child", dict[str, Any] | None], None],
    ):
        self._watch, self._hear = watch, hear
        self._commands: SimpleQueue[bytes | None] = SimpleQueue()
        self.process = subprocess.Popen(  # -P: a file of the home folder is no module of Python
            [sys.executable, "-P", "-m", "orylunex.runner.managed"],
            cwd=Path.home(),
            env=dict(env),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
        watch.add(self.process.pid)
        for run in (self._write, self._read):
            threading.Thread(target=run, daemon=True, name=f"orbit {self.process.pid}").start()
        self.tell("begin", **begin)

    def tell(self, kind: str, **fields: Any) -> None:
        """Never waits: an orbit that hangs does not read."""
        self._commands.put(json.dumps({"kind": kind} | fields).encode() + b"\n")

    def _write(self) -> None:
        pipe = self.process.stdin
        while pipe is not None and (line := self._commands.get()) is not None:
            try:
                pipe.write(line)
                pipe.flush()
            except (OSError, ValueError):  # it is gone, which the other pipe says
                return

    def _read(self) -> None:
        pipe = self.process.stdout
        while pipe is not None and (line := pipe.readline(LONGEST * 4)):
            with suppress(ValueError):
                said = json.loads(line)
                if isinstance(said, dict):
                    self._hear(self, said)
        self._hear(self, None)

    def end(self, locks: Path) -> Left:
        """Ends it with everything it started, however far it is; only then its id is given back to the system."""
        pid = self.process.pid
        with suppress(ProcessLookupError):  # no method of Popen: each looks first, which gives the id back
            os.kill(pid, signal.SIGSTOP)  # before the list is made: that takes a while
        left = end_all(pid, "", self._watch.remove(pid), locks)
        self._commands.put(None)
        try:
            self.process.wait(GONE_WITHIN)
        except subprocess.TimeoutExpired:  # it hangs in the system, on a disk that does not answer
            threading.Thread(target=self.process.wait, daemon=True).start()
            return Left((*left.pids, pid), sure=left.sure)
        return left
