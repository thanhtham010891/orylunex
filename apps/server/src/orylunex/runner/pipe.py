"""Between a runner and the program that manages it: one JSON object a line, each way. What a command printed, or an
agent wrote, leaves here only without the tokens and the values that nobody may see."""

import json
import os
import re
import signal
import threading
from collections.abc import Callable, Iterable
from contextlib import suppress
from queue import SimpleQueue
from typing import Any

from orylunex.core.orbit import TOKEN
from orylunex.runner.owner import Owner, Question, plain
from orylunex.runner.state import State

LONGEST = 1_000_000
MOST_SHOWN = 200_000
SHORTEST = 6
"""Characters of a value that is hidden: a shorter one, such as `1` or `true`, is in every other word."""


class Out:
    """What the runner says. A thread writes it: a pipe nobody reads must not hold what the runner does."""

    def __init__(self, fd: int):
        self._fd, self._hidden = fd, TOKEN
        self._waiting: SimpleQueue[bytes | None] = SimpleQueue()
        self._writer = threading.Thread(target=self._write, daemon=True)
        self._writer.start()

    def hide(self, values: Iterable[str]) -> None:
        """Also these, from now on."""
        long = sorted({v for v in values if len(v) >= SHORTEST}, key=len, reverse=True)
        self._hidden = re.compile("|".join([*map(re.escape, long), TOKEN.pattern]))

    def hidden(self, text: str) -> str:
        return self._hidden.sub(lambda found: f"({len(found[0])} characters hidden)", text)

    def send(self, kind: str, **fields: Any) -> None:
        self._waiting.put(json.dumps({"kind": kind} | self._clean(fields)).encode() + b"\n")

    def _clean(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.hidden(value)
        if isinstance(value, dict):
            return {k: v if k == "key" else self._clean(v) for k, v in value.items()}
        return [self._clean(v) for v in value] if isinstance(value, (list, tuple)) else value

    def _write(self) -> None:
        while (line := self._waiting.get()) is not None:
            try:
                while line:
                    line = line[os.write(self._fd, line) :]
            except OSError:  # nobody reads any more: the end of the other pipe says so too
                return

    def close(self, within: float = 5) -> None:
        self._waiting.put(None)
        self._writer.join(within)


class Stopper:
    """Stop, Cancel and the end of the pipe become one interrupt of the main thread, as Ctrl-C is: it is heard at once,
    whatever the runner waits for. Never a second one, which would end the sessions without time to commit."""

    def __init__(self) -> None:
        self.asked = threading.Event()
        self._raised = False
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, self._interrupt)

    def _interrupt(self, *_: object) -> None:
        self.asked.set()
        if not self._raised:
            self._raised = True
            raise KeyboardInterrupt

    def ask(self) -> None:
        if not self.asked.is_set():
            self.asked.set()
            signal.pthread_kill(threading.main_thread().ident or 0, signal.SIGINT)

    def stopping(self) -> None:
        """It stops already, for whatever reason: nothing interrupts that any more."""
        self._raised = True

    def look(self) -> None:
        """The interrupt can come where Python drops it, such as in a destructor: looked at now and then too."""
        if self.asked.is_set() and not self._raised:
            self._raised = True
            raise KeyboardInterrupt


def listen(lines: Iterable[bytes], take: Callable[[dict[str, Any]], None], stopper: Stopper) -> None:
    """Hands each command to `take`, from a thread of its own; the end of the pipe is a Stop."""

    def read() -> None:
        try:
            for line in lines:
                try:
                    said = json.loads(line)
                except ValueError:
                    continue
                if isinstance(said, dict):
                    with suppress(TypeError, ValueError):  # one that is not as it should be ends nothing
                        take(said)
        finally:
            stopper.ask()

    threading.Thread(target=read, daemon=True).start()


class Reports(Owner):
    """The owner is on the web: what the runner says and asks goes out, and the answers come in."""

    def __init__(self, state: State, out: Out, given: dict[str, bool]):
        """`given`: answers to questions of the last time, by digest, which hold once the same is asked again."""
        super().__init__(state, lambda text: out.send("said", text=plain(text)))
        self._out, self._given = out, given
        self._how: dict[str, str] = {}  # of the questions that were answered
        self._shown: dict[str, list[int]] = {}

    def say(self, text: str) -> None:
        self.write(text)

    def agrees(self, digest: str, title: str, shown: str = "", *, waits: bool = True) -> bool:
        if (yes := self._given.pop(digest, None)) is not None:
            self.questions[digest] = Question(0, title, shown, waits)
            self.decide(digest, yes=yes)
        return super().agrees(digest, title, shown, waits=waits)

    def decide(self, digest: str, *, yes: bool) -> None:
        self._how[digest] = "allowed" if yes else "refused"
        super().decide(digest, yes=yes)

    def heard(self, digest: str, *, yes: bool) -> None:
        """An answer. The question may come up only later, once its task is tried."""
        if digest in self.questions:
            self.decide(digest, yes=yes)
        else:
            self._given[digest] = yes

    def _ask(self, question: Question) -> None:
        """Sent with the others that changed."""

    def _note(self) -> None:
        super()._note()
        self.sync()

    def sync(self) -> None:
        """Each question once, again when other tasks wait for it, and its end."""
        for digest in [d for d in self._shown if d not in self.questions]:
            del self._shown[digest]
            self._out.send("closed", key=digest, how=self._how.pop(digest, "withdrawn"))
        for digest, question in self.questions.items():
            tasks = sorted(question.tasks)
            if self._shown.get(digest) != tasks:
                self._shown[digest] = tasks
                shown = self._out.hidden(plain(question.shown))  # before it is cut: half a value would not be known
                about = {"title": plain(question.title), "shown": shown[:MOST_SHOWN], "whole": len(shown) <= MOST_SHOWN}
                self._out.send("asks", key=digest, tasks=tasks, waits=question.waits, **about)
