"""What a keeper writes in the log of its project: what its orbit says, who pressed what, and why it ended."""

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from orylunex.orbit.journal import FOLDER, Journal

_STEPS = {
    "project": "reads the project",
    "login": "checks the login of Claude Code",
    "copy": "reads the repository",
    "first-copy": "copies the repository for the first time, which can take some minutes",
    "sandbox": "looks whether the sandbox has to be tried",
}
_ENDS = {
    "pm": ("the project has no PM agent", "Give an agent that role in the settings of the project, then start again"),
    "stopped": ("it ended, and nobody asked for that", ""),
}
_UNKNOWN = ("it ended without a word", "The log of the service may say why: orylunex service logs")


class Diary:
    def __init__(self, folder: Path):
        """`folder`: that of the project."""
        self._journal = Journal(folder / FOLDER)
        self._step = ""
        self._asked: dict[str, str] = {}  # the titles of what waits for an answer, as this run said it
        self._before: list[str] = []  # what went wrong before the run begins

    def begins(self, by: str, copy: str) -> None:
        """`copy`: the id of the project's copy of its repository."""
        self._journal.begin(by, copy)
        self._asked = {}
        self._own("starts" if by else "starts again, as the service was started", who=by)
        before, self._before = self._before, []
        for words in before:
            self.left(words)

    def tries(self, copy: str, asked: Iterable[Mapping[str, Any]]) -> None:
        """A start, the first of its run or one more. `asked`: the questions that are still open."""
        if not self._journal.is_open:
            self._journal.begin("", copy)
        self._step = ""
        for question in asked:
            self.asks(question)

    def pressed(self, what: str, by: str) -> None:
        self._own(what, who=by)

    def starting(self, said: Mapping[str, Any]) -> None:
        """A state while it starts."""
        step, waits = str(said.get("step", "")), str(said.get("waits") or "")
        if (now := f"{step} {waits}") == self._step:
            return
        self._step = now
        if waits:
            self._own("Claude does not answer: tried again" if waits == "claude" else f"waits: {waits}")
        elif step in _STEPS:
            self._own(_STEPS[step])

    def said(self, said: Mapping[str, Any]) -> None:
        """A line of the orbit itself."""
        task = said.get("task")
        self._journal.write(
            str(said.get("text", "")),
            who=str(said.get("who", "")),
            task=task if type(task) is int else None,
            bad=said.get("bad") is True,
            then=str(said.get("then", "")),
            step=said.get("step") is True,
            failed=said.get("failed") is True,
            how=str(said.get("how", "")),
        )

    def asks(self, said: Mapping[str, Any]) -> None:
        """Once for each question: later it is said only with other tasks."""
        key, title = str(said.get("key")), str(said.get("title") or "")
        if title and self._asked.get(key) != title:
            self._asked[key] = title
            self._own(f"asks: {title}", then="Answer it under Waiting for you" if said.get("waits") else "")

    def closed(self, said: Mapping[str, Any], by: str) -> None:
        """`by`: who answered, if anybody did."""
        if title := self._asked.pop(str(said.get("key")), ""):
            self._own(f"{said.get('how')}: {title}", who=by)

    def again(self, code: str, about: Mapping[str, Any], seconds: float) -> None:
        text, _ = _why(code, about)
        self._own(text, bad=True, then=f"It is started again in {round(seconds)} seconds")

    def stopped(self, code: str, about: Mapping[str, Any]) -> None:
        text, then = _why(code, about)
        self._own(f"stopped: {text}", bad=True, then=then)
        self._journal.close()

    def off(self) -> None:
        """Somebody asked for that, or the service ends."""
        self._own("stopped")
        self._journal.close()

    def left(self, words: str) -> None:
        if self._journal.is_open:
            self._own(words, bad=True)
        else:
            self._before = [*self._before, words][-5:]

    def _own(self, text: str, *, who: str = "", bad: bool = False, then: str = "") -> None:
        self._journal.write(text, who=who, bad=bad, then=then, own=True)


def _why(code: str, about: Mapping[str, Any]) -> tuple[str, str]:
    if code == "configuration":
        wrong = [
            f"line {p['line']}: {p['text']}" if p.get("line") else str(p["text"]) for p in about.get("problems", [])
        ]
        return f"the configuration is not right: {'; '.join(wrong)}", "Correct it under Configuration, then start again"
    if why := str(about.get("why") or ""):
        return why, ""
    return _ENDS.get(code, _UNKNOWN)
