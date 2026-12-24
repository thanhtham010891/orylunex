"""What the runner tells Orylunex of its sessions, for the people who look at the tasks. Nothing depends on it."""

from collections.abc import Callable, Mapping
from typing import Any

from orylunex.runner.choose import Start
from orylunex.runner.orbitfile import Team
from orylunex.runner.server import Client, RefusedError, UnavailableError


class Telling:
    def __init__(
        self,
        team: Team,
        clients: Mapping[str, Client],
        closed_to: Callable[[str], bool],
        steady: Callable[[], float],
        wait: float,
    ):
        self._team, self._clients, self._closed_to = team, clients, closed_to
        self._steady, self._wait = steady, wait
        self.quiet_until = 0.0  # no steps are said before

    def send(self, start: Start, talk: str, state: str, steps: list[dict[str, Any]] | None = None) -> None:
        """`steps`: the last ones of the session; None leaves those Orylunex has."""
        if self._closed_to(start.agent):
            return
        about: dict[str, Any] = {
            "project": self._team.project,
            "task": start.task,
            "step": start.step,
            "state": state,
        }
        if steps is not None:
            about["steps"] = steps
        try:
            self._clients[start.agent].session(talk, about)
        except UnavailableError:
            self.quiet_until = self._steady() + self._wait
        except RefusedError:
            pass
