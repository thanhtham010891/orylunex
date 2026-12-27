"""What the runner tells Orylunex of its sessions, for the people who look at the tasks. Nothing depends on it."""

from collections.abc import Callable
from typing import Any

from orylunex.runner.choose import Start
from orylunex.runner.orbitfile import Team
from orylunex.runner.server import Client, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import State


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
