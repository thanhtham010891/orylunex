"""The terminal: what the runner says, and what it asks the owner. An answer holds for one content, named by its
digest. A yes is kept in the state; a no holds until somebody does something about what it stopped."""

import re
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from queue import Queue

from orylunex.runner.state import State

HELP = "yes N: agree to question N · no N: refuse it · show N: what it is about · status · help"
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


class SaidNoError(Exception):
    """The owner refused it: what the question was."""


def plain(text: str) -> str:
    """Without what a terminal obeys: agents and packages wrote some of what is shown."""
    return _CONTROL.sub("?", text.replace("\t", "    "))


def in_lines(text: str) -> str:
    """Of several lines, each but the first is marked: none passes for one the runner says itself."""
    return text.replace("\n", "\n    | ")


def to_terminal(text: str) -> None:
    """Best-effort: the window may be closed, and the sessions must still be ended."""
    with suppress(OSError, ValueError):
        sys.stdout.write(plain(text) + "\n")
        sys.stdout.flush()


@dataclass
class Question:
    number: int
    title: str
    shown: str = ""
    waits: bool = True  # whether something waits for it
    tasks: set[int] = field(default_factory=set)  # those that do


@dataclass
class Owner:
    state: State
    write: Callable[[str], None] = to_terminal
    questions: dict[str, Question] = field(default_factory=dict)
    about: int | None = None  # the task whose start asks
    _asked: int = 0
    _said: dict[str, str] = field(default_factory=dict)
    _refused: set[str] = field(default_factory=set)  # what a task waited for
    _to_undo: set[str] = field(default_factory=set)  # of those, what its teammate is told to do without
    _passed_over: set[str] = field(default_factory=set)  # what the team goes on without

    def say(self, text: str) -> None:
        self.write(f"{datetime.now().astimezone():%H:%M:%S} {in_lines(text)}")

    def once(self, text: str, about: str = "") -> None:
        """Said the first time only; `about` names what it is about, until `over`."""
        if self._said.get(about or text) != text:
            self._said[about or text] = text
            self.say(text)

    def over(self, about: str) -> None:
        """It is no longer so: said again the next time."""
        self._said.pop(about, None)

    def stands(self, text: str, about: str) -> bool:
        """Whether there is something to say of `about`: said once, until `text` is empty."""
        if text:
            self.once(text, about)
        else:
            self.over(about)
        return bool(text)

    def agrees(self, digest: str, title: str, shown: str = "", *, waits: bool = True) -> bool:
        """Whether the owner agreed to this content; asked when they were not yet. Refused, it raises SaidNoError, or is
        False when nothing `waits` for it."""
        if digest in self.state.agreed:
            return True
        if digest in self._passed_over:
            return False
        if digest in self._refused:
            raise SaidNoError(title)
        if digest not in self.questions:
            self._asked += 1
            title = title.replace("\n", "?")
            self.questions[digest] = Question(self._asked, title, shown, waits)
            self._note()
            self.say(
                f"[{self._asked}] {title}. Agree with: yes {self._asked}, refuse with: no {self._asked}"
                + (f", see it: show {self._asked}" * bool(shown))
            )
        if waits and self.about is not None:
            self.questions[digest].tasks.add(self.about)
        return False

    def holds_back(self) -> set[int]:
        """The tasks that wait for an answer."""
        return {task for question in self.questions.values() for task in question.tasks}

    def forget(self, task_id: int) -> None:
        """What was asked for a task is asked again if it is still so."""
        for digest, question in list(self.questions.items()):
            if task_id in question.tasks:
                question.tasks.discard(task_id)
                if not question.tasks:
                    del self.questions[digest]
        self._note()

    def ask_again(self) -> None:
        """Somebody did something about a task that a no stopped."""
        self._to_undo |= self._refused
        self._refused.clear()

    def let_undo(self, digest: str) -> None:
        """Refused, and the task goes back to a teammate, who goes on without it."""
        self._refused.discard(digest)
        self._to_undo.add(digest)

    def is_to_undo(self, digest: str) -> bool:
        """Refused before, and the task goes on."""
        return digest in self._to_undo

    def told(self, digest: str) -> None:
        """The teammate goes on without it. Met once more, it is asked about."""
        self._to_undo.discard(digest)

    def _note(self) -> None:
        self.state.waiting = [q.title for q in self.questions.values()]

    def answer(self, line: str) -> bool:
        """Takes a line typed in the terminal. True when it answered something."""
        words = line.split()
        found = None
        if len(words) == 2 and words[1].isdecimal():
            found = next(((d, q) for d, q in self.questions.items() if q.number == int(words[1])), None)
            if found is None:
                self.write(f"There is no question {words[1]}")
                return False
        if found and words[0] == "show":
            self.write(in_lines(f"[{found[1].number}]\n{found[1].shown or found[1].title}"))
        elif found and words[0] in ("yes", "no"):
            digest, question = found
            if words[0] == "yes":
                self.state.agreed.append(digest)
                self._to_undo.discard(digest)
            else:
                (self._refused if question.waits else self._passed_over).add(digest)
            del self.questions[digest]
            self._note()
            for task in self.state.tasks.values():  # looked at again: what else waits is asked again
                task.waits_owner = False
            self.say(f"[{question.number}] {'agreed' if words[0] == 'yes' else 'refused'}")
            return True
        elif words:
            self.write(HELP)
        return False


def listen(events: "Queue[tuple[str, str]]") -> None:
    """Puts each line typed in the queue, from a thread of its own."""

    def read() -> None:
        with suppress(OSError, ValueError):
            for line in sys.stdin:
                events.put(("line", line))

    threading.Thread(target=read, daemon=True).start()
