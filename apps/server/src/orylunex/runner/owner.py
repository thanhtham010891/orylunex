"""What the runner says, and what it asks the admins. An answer holds for one content, named by its digest. A yes is
kept in the state, and so is a no, until somebody does something about what it stopped."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from orylunex.runner.material import Material
from orylunex.runner.state import State

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


class SaidNoError(Exception):
    """An admin refused it: what the question was."""


def plain(text: str) -> str:
    """Without what a terminal obeys: agents and packages wrote some of what is shown."""
    return _CONTROL.sub("?", text.replace("\t", "    "))


def _add(kept: list[str], digest: str) -> None:
    if digest not in kept:
        kept.append(digest)


def _drop(kept: list[str], digest: str) -> None:
    if digest in kept:
        kept.remove(digest)


@dataclass
class Question:
    title: str
    shown: str = ""
    waits: bool = True  # whether something waits for it
    tasks: set[int] = field(default_factory=set)  # those that do


@dataclass
class Owner:
    state: State
    questions: dict[str, Question] = field(default_factory=dict)
    about: int | None = None  # the task whose start asks
    answers: int = 0  # how many it heard: what waited for one is looked at again
    _said: dict[str, str] = field(default_factory=dict)

    def say(self, text: str, *, who: str = "", task: int | None = None, bad: bool = False, then: str = "") -> None:
        """`who`: the teammate that did it. `task`: the one it is about, else the one whose start asks. `bad`: somebody
        should look at it. `then`: what they can do. Never what a program or an agent wrote."""

    def step(self, text: str, who: str, task: int | None, *, failed: bool, how: str = "") -> None:
        """Something a session did, from any thread. `failed`, and `how`: it did not work, and may be done another way:
        no error of the team."""

    def trace(self, text: str) -> None:
        """Of an error nobody foresaw, for whoever corrects it."""

    def once(self, text: str, about: str = "", *, task: int | None = None, bad: bool = False, then: str = "") -> None:
        """Said the first time only; `about` names what it is about, until `over`."""
        if self._said.get(about or text) != text:
            self._said[about or text] = text
            self.say(text, task=task, bad=bad, then=then)

    def over(self, about: str) -> None:
        """It is no longer so: said again the next time."""
        self._said.pop(about, None)

    def stands(self, text: str, about: str) -> bool:
        """Whether there is something to say of `about`: said once, until `text` is empty."""
        if text:
            self.once(text, about, bad=True)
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
            question = self.questions[digest] = Question(title.replace("\n", "?"), shown, waits)
            question.tasks |= {self.about} if waits and self.about is not None else set()
            self._ask(digest, question, more)
            self._note()
        if waits and self.about is not None:
            self.questions[digest].tasks.add(self.about)
        return False

    def _ask(self, digest: str, question: Question, more: Callable[[], Material] | None) -> None:
        """It is new, or was asked again."""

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
        self.answers += 1
        question = self.questions.pop(digest)
        if yes:
            _add(self.state.agreed, digest)
            _drop(self.state.to_undo, digest)
        else:
            _add(self.state.refused if question.waits else self.state.passed_over, digest)
        for task in self.state.tasks.values():  # looked at again: what else waits is asked again
            task.waits_owner = False
        self._note()
