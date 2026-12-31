"""The terminal: what the runner says, and what it asks the owner. An answer holds for one content, named by its
digest. A yes is kept in the state, and so is a no, until somebody does something about what it stopped."""

import re
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from queue import Queue

from orylunex.runner.material import Material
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


def _add(kept: list[str], digest: str) -> None:
    if digest not in kept:
        kept.append(digest)


def _drop(kept: list[str], digest: str) -> None:
    if digest in kept:
        kept.remove(digest)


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

    def agrees(
        self,
        digest: str,
        title: str,
        shown: str = "",
        *,
        waits: bool = True,
        more: Callable[[], Material] | None = None,
    ) -> bool:
        """Whether the owner agreed to this content; asked when they were not yet. Refused, it raises SaidNoError, or is
        False when nothing `waits` for it. `more`: what the web shows in place of `shown`, read once it is asked."""
        if digest in self.state.agreed:
            return True
        if digest in self.state.passed_over:
            return False
        if digest in self.state.refused:
            raise SaidNoError(title)
        if digest not in self.questions:
            self._asked += 1
            title = title.replace("\n", "?")
            question = self.questions[digest] = Question(self._asked, title, shown, waits)
            question.tasks |= {self.about} if waits and self.about is not None else set()
            self._ask(digest, question, more)
            self._note()
        if waits and self.about is not None:
            self.questions[digest].tasks.add(self.about)
        return False

    def _ask(self, digest: str, question: Question, more: Callable[[], Material] | None) -> None:
        number = question.number
        self.say(
            f"[{number}] {question.title}. Agree with: yes {number}, refuse with: no {number}"
            + (f", see it: show {number}" * bool(question.shown))
        )

    def withdraw(self, kind: str, *but: str) -> None:
        """What was asked of this `kind`, the beginning of its digest, was about something that is no longer so."""
        if over := [d for d in self.questions if d.startswith(kind) and d not in but]:
            for digest in over:
                del self.questions[digest]
            self._note()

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
        for digest in self.state.refused:
            _add(self.state.to_undo, digest)
        self.state.refused.clear()

    def let_undo(self, digest: str) -> None:
        """Refused, and the task goes back to a teammate, who goes on without it."""
        _drop(self.state.refused, digest)
        _add(self.state.to_undo, digest)

    def is_to_undo(self, digest: str) -> bool:
        """Refused before, and the task goes on."""
        return digest in self.state.to_undo

    def told(self, digest: str) -> None:
        """The teammate goes on without it. Met once more, it is asked about."""
        _drop(self.state.to_undo, digest)

    def _note(self) -> None:
        self.state.waiting = [q.title for q in self.questions.values()]

    def decide(self, digest: str, *, yes: bool) -> None:
        """The owner answered a question that is open."""
        question = self.questions.pop(digest)
        if yes:
            _add(self.state.agreed, digest)
            _drop(self.state.to_undo, digest)
        else:
            _add(self.state.refused if question.waits else self.state.passed_over, digest)
        for task in self.state.tasks.values():  # looked at again: what else waits is asked again
            task.waits_owner = False
        self._note()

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
            self.decide(found[0], yes=words[0] == "yes")
            self.say(f"[{found[1].number}] {'agreed' if words[0] == 'yes' else 'refused'}")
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
