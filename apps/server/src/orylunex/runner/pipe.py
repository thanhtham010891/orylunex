"""Between a runner and the program that manages it: one JSON object a line, each way. What a command printed, or an
agent wrote, leaves here only without the tokens and the values that nobody may see."""

import json
import os
import re
import signal
import sys
import threading
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from queue import SimpleQueue
from typing import Any

from orylunex.core.orbit import TOKEN
from orylunex.runner.commits import GitError
from orylunex.runner.material import Material, cut, nothing_known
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
        # Not as `\\ud83d\\ude00`, which is three times as long: the reader takes a line up to a size.
        line = json.dumps({"kind": kind} | self._clean(fields), ensure_ascii=False)
        self._waiting.put(line.encode(errors="backslashreplace") + b"\n")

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
    """The owner is on the web: what the runner says and asks goes out, and the answers come in. A question goes out
    once with all it is about, and later only with the tasks that wait for it."""

    def __init__(self, state: State, out: Out, given: dict[str, bool], save: Callable[[], None] = lambda: None):
        """`given`: answers to questions of the last time, by digest, which hold once the same is asked again. `save`:
        keeps the state. Outside, an answer is let go of once it was taken."""
        super().__init__(state)
        self._out, self._given, self._save = out, given, save
        self._how: dict[str, str] = {}  # of the questions that were answered
        self._taken: dict[str, str] = {}  # the same, until the same is asked again
        self._told: dict[str, list[int]] = {}  # the questions that are known outside, with their tasks
        self._new: dict[str, Material] = {}  # those whose content is still to be sent
        self._old: set[str] = set()  # those of the last time, not asked again yet

    def say(self, text: str, *, who: str = "", task: int | None = None, bad: bool = False, then: str = "") -> None:
        task = self.about if task is None else task
        self._out.send("said", text=plain(text), who=plain(who), task=task, bad=bad, then=plain(then))

    def step(self, text: str, who: str, task: int | None, *, failed: bool, how: str = "") -> None:
        self._out.send("said", text=plain(text), who=plain(who), task=task, step=True, failed=failed, how=how)

    def trace(self, text: str) -> None:
        """To the log of the service."""
        with suppress(OSError):
            sys.stderr.write(self._out.hidden(text))
            sys.stderr.flush()

    def goes_on_with(self, asked: Iterable[Mapping[str, Any]]) -> None:
        """The questions that were open when the last orbit of the project ended (`key`, `title`, `tasks`, `waits`).
        They stay open until what they are about is tried, which may be hours from now. Those of tasks this state does
        not know are over."""
        for each in asked:
            digest, tasks = str(each["key"]), {int(t) for t in each["tasks"]}
            self._told[digest] = sorted(tasks)
            if how := self._decided(digest):
                self._how[digest] = how
            elif not tasks or tasks & self.state.tasks.keys():
                self.questions[digest] = Question(str(each["title"]), "", each["waits"] is True, tasks)
                self._old.add(digest)
        for digest in [d for d in self._given if self._decided(d) or d in self.state.to_undo]:
            self.heard(digest, yes=self._given.pop(digest))
        self._note()

    def _decided(self, digest: str) -> str:
        """How it was answered, as far as the state remembers it. Not what is still to be undone: that is asked about
        again when it comes back before."""
        no = (self.state.refused, self.state.passed_over)
        return "allowed" if digest in self.state.agreed else "refused" if any(digest in kept for kept in no) else ""

    def agrees(
        self,
        digest: str,
        title: str,
        shown: str = "",
        *,
        waits: bool = True,
        more: Callable[[], Material] | None = None,
    ) -> bool:
        if (yes := self._given.pop(digest, None)) is not None:
            self.questions[digest] = Question(title, shown, waits)
            self._told.setdefault(digest, [])  # it is, as it was answered
            self.decide(digest, yes=yes)
        elif digest in self._old and digest in self.questions:
            self.questions[digest].title, self.questions[digest].shown = title, shown
            self._ask(digest, self.questions[digest], more)
        self._old.discard(digest)
        return super().agrees(digest, title, shown, waits=waits, more=more)

    def decide(self, digest: str, *, yes: bool) -> None:
        self._how[digest] = "allowed" if yes else "refused"
        super().decide(digest, yes=yes)

    def heard(self, digest: str, *, yes: bool) -> None:
        """An answer, perhaps once more. The question may come up only later, once its task is tried."""
        if digest in self.questions:
            self.decide(digest, yes=yes)
        elif digest in self.state.to_undo:
            if yes:
                self.state.to_undo.remove(digest)
                self.state.agreed.append(digest)
            self._close(digest, "allowed" if yes else "refused")
        elif how := self._decided(digest) or self._taken.get(digest, ""):
            self._close(digest, how)
        else:
            self._given[digest] = yes

    def _close(self, digest: str, how: str) -> None:
        with suppress(OSError):  # the runner says so when it saves next
            self._save()
        self._taken[digest] = how
        self._out.send("closed", key=digest, how=how)

    def _ask(self, digest: str, question: Question, more: Callable[[], Material] | None) -> None:
        self._taken.pop(digest, None)
        try:
            self._new[digest] = Material(question.shown) if more is None else more()
        except (GitError, OSError) as exc:
            self._new[digest] = nothing_known(exc, question.shown)

    def _note(self) -> None:
        super()._note()
        self.sync()

    def sync(self) -> None:
        """What changed of the questions, and the end of each."""
        for digest in [d for d in self._told if d not in self.questions]:
            del self._told[digest]
            self._new.pop(digest, None)
            how = self._how.pop(digest, "")
            self._close(digest, how or "withdrawn")
            if not how:  # an answer that is under way holds once the same is asked again
                self._taken.pop(digest)
        for digest, question in self.questions.items():
            tasks, new = sorted(question.tasks), self._new.pop(digest, None)
            if new is None and self._told.get(digest) == tasks:
                continue
            self._told[digest] = tasks
            about = {} if new is None else self._about(question, new)
            self._out.send("asks", key=digest, tasks=tasks, **about)

    def _about(self, question: Question, new: Material) -> dict[str, Any]:
        text = "\r".join(map(plain, new.text.split("\r")))  # the web names a carriage return
        text = self._out.hidden(text)  # before it is cut: half a value would not be known
        return {
            "title": plain(question.title),
            "waits": question.waits,
            "shown": text[:MOST_SHOWN],
            "whole": new.whole and len(text) <= MOST_SHOWN,
            "is_diff": new.is_diff,
            "commits": [plain(c) for c in new.commits],
            "files": [cut(plain(f)) for f in new.files],
            "more_commits": new.more_commits,
            "more_files": new.more_files,
            "undone": new.undone,
            "command": plain(new.command),
        }
