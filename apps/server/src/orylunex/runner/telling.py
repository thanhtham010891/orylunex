"""What the runner tells Orylunex of its sessions, for the people who look at the tasks. Nothing depends on it."""

import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from orylunex.runner.choose import WORK, Start, View, open_tasks
from orylunex.runner.orbitfile import Team
from orylunex.runner.runs import Live
from orylunex.runner.server import Client, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import State, Talk, TaskState

LEAD_WITHIN = 300.0
"""How many seconds the lead has to begin after a person did something on a task whose merge fails."""
TRY_AGAIN = "Write a comment on the task, or change it, and they try again."
_WHY = (
    ("runs without an end", "The agents worked on it several times and did not finish it."),
    ("its session keeps failing", "The agent's session fails each time."),
    ("its session stops before handing over", "The agent stops each time before it says that it is done."),
    ("setup failed", "The setup command of the project fails."),
    ("you refused", "Something it needs was refused in orbit."),
    ("not committed", "An agent left changes that it did not commit."),
    (": end it", "Another program uses the folder of this task."),
)
"""What people read on the web, by what the reason holds. The reason itself is for the terminal: it may hold paths, and
what a command printed."""


_ASKED = "Orbit asks you something in its terminal, on the computer where it runs."
_UNMERGED = (
    "Its finished code cannot be merged. The terminal of orbit says why. If that does not help, give the task to a"
    " teammate, or call the PM in a comment."
)


_ASKED_ON_THE_WEB = "Orbit asks an admin something, in Waiting for you."


def why_a_person(task: TaskState, *, asked: bool, unmerged: bool, on_the_web: bool = False) -> str:
    """Why a task needs a person now, in fixed words; empty when it does not. `asked`: the terminal asks something it
    waits for. `unmerged`: its merge failed, and is tried again in vain. `on_the_web`: there is no terminal."""
    said = _why(task, asked=asked, unmerged=unmerged)
    if not on_the_web:
        return said
    return _ASKED_ON_THE_WEB if said == _ASKED else said.replace("The terminal of orbit says", "The log of orbit says")


def _why(task: TaskState, *, asked: bool, unmerged: bool) -> str:
    if task.closed or any(not last.end for last in task.last.values()):  # an agent works on it
        return ""
    if task.stuck is not None:
        reason = str(task.stuck["reason"])
        words = next(
            (said for part, said in _WHY if part in reason), "Orbit cannot go on with it on the computer where it runs."
        )
        return f"{words} The terminal of orbit says more. {TRY_AGAIN}" if task.stuck["shown"] else ""
    return _ASKED if asked else _UNMERGED if unmerged else ""


@dataclass
class _Told:
    """A task said to need a person: under whom, in which session, why, what a person did last on it, and when the
    lead last started."""

    start: Start
    talk: str
    why: str
    person: int
    lead_at: float
    until: float | None = None
    """Until when the lead has time to begin, once a person did something more on it."""


class Telling:
    def __init__(
        self,
        team: Team,
        state: State,
        client: Client,
        closed: Callable[[], bool],
        steady: Callable[[], float],
        wait: float,
    ):
        self._team, self._state, self._client, self._closed = team, state, client, closed
        self._steady, self._wait = steady, wait
        self.quiet_until = 0.0  # no steps are said before
        self._needs: dict[int, _Told] = {}  # by task

    def send(self, start: Start, talk: str, state: str, steps: list[dict[str, Any]] | None = None) -> bool:
        """`steps`: the last ones of the session; None leaves those Orylunex has. `stuck` says that a person is needed;
        one the lead is started for has `failed`. False when it is worth saying again."""
        if self._closed() or start.agent not in self._state.names:
            return True
        about: dict[str, Any] = {
            "project": self._team.project,
            "actor": self._state.names[start.agent][1],
            "task": start.task,
            "step": start.kind,
            "state": state,
        }
        if steps is not None:
            about["steps"] = steps
        try:
            self._client.session(talk, about)
        except (UnavailableError, PausedError):
            self.quiet_until = self._steady() + self._wait
            return False
        except RefusedError:
            pass
        return True

    def has_news(self, live: Live) -> bool:
        """Whether its steps changed since they were said. Not while Orylunex does not answer: the run is said each
        minute anyway."""
        return live.steps.changes != live.told_steps and self._steady() >= self.quiet_until

    def of(self, live: Live, state: str) -> None:
        """Orylunex shows it on the task's card. Nothing depends on it."""
        live.told, live.told_steps = self._steady(), live.steps.changes
        if not live.commits_only:
            self.send(live.start, live.talk, state, live.steps.last())

    def people(self, view: View | None, asked: set[int], unmerged: set[int]) -> None:
        """Says each task that needs a person, with why, until Orylunex took it, and takes it back once the agents go
        on. After a start of the runner each is said once more. `asked`, `unmerged`: as in `why_a_person`."""
        if view is None or self._closed():
            return
        needs = {}
        for task_id in self._state.tasks.keys() | asked | unmerged:
            task = self._state.task(task_id)
            if why := why_a_person(
                task,
                asked=task_id in asked,
                unmerged=task_id in unmerged,
                on_the_web=self._team.workspace is not None,
            ):
                needs[task_id] = why
        for task_id in [i for i in self._needs if i not in needs]:
            told = self._needs[task_id]
            last = self._state.task(task_id).last.get(told.start.agent)
            works_again = last is not None and not last.end  # it was said to
            if not works_again and (self._steady() < self.quiet_until or not self.send(told.start, told.talk, "ended")):
                return
            del self._needs[task_id]
        if view["paused"]:  # what people did meanwhile is not looked at yet
            return
        tasks = open_tasks(view)
        for task_id, why in sorted(needs.items()):
            whose, person = self._whose(task_id, view), int(tasks.get(task_id, {}).get("person", 0))
            if not whose or self._is_known(task_id, whose, why, person):
                continue
            talk = self._state.task(task_id).talks.setdefault(whose, Talk(str(uuid.uuid4()), begun=False))
            start, step = Start(whose, WORK, task_id), {"at": int(time.time()), "state": "failed", "text": why}
            if self._steady() < self.quiet_until or not self.send(start, talk.id, "stuck", [step]):
                return
            self._needs[task_id] = _Told(start, talk.id, why, person, self._state.lead.at)

    def no_terminal(self, view: View | None, unmerged: set[int]) -> None:
        """The runner stops: nobody can answer in its terminal any more. The sessions are ended by now, so nothing may
        fail here."""
        with suppress(Exception):
            self.people(view, set(), unmerged)

    def _is_known(self, task_id: int, whose: str, why: str, person: int) -> bool:
        """Whether Orylunex lists the task as it is. It drops a task once a person did something on it: said again when
        that did not help. No comment answers the terminal; after one on a failed merge the lead comes first, if it
        begins soon: a comment that does not call it starts nobody."""
        told, lead = self._needs.get(task_id), self._state.lead
        if told is None or (told.start.agent, told.why) != (whose, why):
            return False
        if told.person == person:
            told.lead_at = lead.at
            return True
        if not why.startswith(_UNMERGED[:40]):
            return False
        if told.until is None:
            told.until = self._steady() + LEAD_WITHIN
        return not lead.end or (told.lead_at == lead.at and self._steady() < told.until)

    def _whose(self, task_id: int, view: View) -> str:
        """Under whom a task that needs a person is said: who has it now, the lead too, or had it last."""
        for mate in view["team"]["teammates"]:
            if any(t["id"] == task_id for t in mate["tasks"]):
                return str(mate["agent"])
        if open_tasks(view).get(task_id, {}).get("assignee") == view["actor"]:
            return self._team.lead.id
        return next(reversed(self._state.task(task_id).last), "")
