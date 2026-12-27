"""What the runner tells Orylunex of its sessions, for the people who look at the tasks. Nothing depends on it."""

import uuid
from collections.abc import Callable
from typing import Any

from orylunex.runner.choose import WORK, Start, View
from orylunex.runner.orbitfile import Team
from orylunex.runner.runs import Live
from orylunex.runner.server import Client, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import State, Talk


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

    def send(self, start: Start, talk: str, state: str, steps: list[dict[str, Any]] | None = None) -> None:
        """`steps`: the last ones of the session; None leaves those Orylunex has. `stuck` says that a person is needed;
        one the lead is started for has `failed`."""
        if self._closed() or start.agent not in self._state.names:
            return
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
        except UnavailableError:
            self.quiet_until = self._steady() + self._wait
        except (PausedError, RefusedError):
            pass

    def has_news(self, live: Live) -> bool:
        """Whether its steps changed since they were said. Not while Orylunex does not answer: the run is said each
        minute anyway."""
        return live.steps.changes != live.told_steps and self._steady() >= self.quiet_until

    def of(self, live: Live, state: str) -> None:
        """Orylunex shows it on the task's card. Nothing depends on it."""
        live.told, live.told_steps = self._steady(), live.steps.changes
        if not live.commits_only:
            self.send(live.start, live.talk, state, live.steps.last())

    def stuck(self, task_id: int, view: View | None, agent: str = "") -> None:
        """On the card of a task that needs a person, under who has it or had it last."""
        task = self._state.task(task_id)
        rows = {t["id"]: m["agent"] for m in (view or {})["team"]["teammates"] for t in m["tasks"]}
        whose = agent or rows.get(task_id) or next(reversed(task.last), "")
        if whose:
            talk = task.talks.setdefault(whose, Talk(str(uuid.uuid4()), begun=False))
            self.send(Start(whose, WORK, task_id), talk.id, "stuck")
