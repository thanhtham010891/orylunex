"""The configuration of a project's orbit, stored only when nothing is wrong with it, and whether orbit is wanted on.
What is wanted is written before anything happens: a manager that dies in the middle of a Stop starts no team again."""

import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any

from orylunex.core import orbit_config
from orylunex.core.acting import acting
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, InvalidError, VersionConflictError
from orylunex.core.repository import unit_of_work
from orylunex.history.repository import EventRepository
from orylunex.orbit.models import Orbit, OrbitConfiguration
from orylunex.orbit.repository import OrbitRepository
from orylunex.projects.service import ProjectService


class WrongConfigurationError(InvalidError):
    """`problems` says what is wrong and where, without any value of the text."""

    code = "orbit_configuration"

    def __init__(self, problems: Sequence[orbit_config.Problem]):
        super().__init__("The configuration was not saved", problems=[asdict(p) for p in problems])


class NotReadyError(ConflictError):
    """`missing`: `pm` or `configuration`."""

    code = "orbit_not_ready"


class OrbitOnError(ConflictError):
    code = "orbit_on"


class OrbitService:
    def __init__(
        self,
        orbit: OrbitRepository,
        projects: ProjectService,
        events: EventRepository,
        clock: Clock = utcnow,
        pm_of: Callable[[int], int | None] = lambda _: None,
    ):
        """`pm_of`: the agent that is the PM of a project, if there is one."""
        self._pm_of = pm_of
        self._orbit = orbit
        self._projects = projects
        self._events = events
        self._clock = clock
        self._unit = orbit.atomic  # the transaction of each write (unit_of_work)

    def configuration(self, project_id: int) -> OrbitConfiguration:
        with self._orbit.snapshot():
            self._projects.get(project_id)
            return self._orbit.configuration(project_id)

    def configure(
        self, project_id: int, text: str, expected_version: int, data_folders: Sequence[str]
    ) -> OrbitConfiguration:
        """Stores another text, word for word. `data_folders`: where Orylunex keeps its data."""
        self._projects.get(project_id)
        if problems := orbit_config.check(text, data_folders).problems:
            raise WrongConfigurationError(problems)
        return self._store(project_id, text, expected_version)

    @unit_of_work
    def _store(self, project_id: int, text: str, expected_version: int) -> OrbitConfiguration:
        stored = self.configuration(project_id)
        if stored.version != expected_version:
            raise VersionConflictError("The configuration was changed by someone else", current=stored)
        if stored.text == text:
            return stored
        now = self._clock()
        self._orbit.save(project_id, text, expected_version, self._events.actor_id, now)
        self._events.add_for_project(project_id, "orbit_configured", {}, now)
        return self._orbit.configuration(project_id)

    # ---------------- on or off ----------------

    def orbit(self, project_id: int) -> Orbit | None:
        """None when it was never started."""
        with self._orbit.snapshot():
            self._projects.get(project_id)
            return next(iter(self._orbit.orbits(project_id)), None)

    def copy_of(self, project_id: int) -> str | None:
        """The id of its copy of the repository, which stays the same; None when it was never started."""
        found = self.orbit(project_id)
        return None if found is None else found.copy

    def orbits(self) -> list[Orbit]:
        return self._orbit.orbits()

    def start(self, project_id: int, data_folders: Sequence[str]) -> Orbit:
        """Wanted on, with the configuration as it is now. One that is on stays as it is: of two admins who press at
        once, the second gets what the first made."""
        return self.switch_on(project_id, self.ready(project_id, data_folders))

    def ready(self, project_id: int, data_folders: Sequence[str], *, again: bool = False) -> OrbitConfiguration | None:
        """The configuration a start would take, looked at: raises for what is missing or wrong. It reads the disk,
        which can hang, so nothing is held meanwhile. None: it is on, and is not to begin `again`."""
        found = self.orbit(project_id)
        if found is not None and found.wanted and not again:
            return None
        stored = self._orbit.configuration(project_id)
        missing = "configuration" * (stored.version == 0) or "pm" * (self._pm_of(project_id) is None)
        if missing:
            what = "no PM" if missing == "pm" else "no configuration of orbit yet"
            raise NotReadyError(f"This project has {what}", missing=missing)
        if problems := orbit_config.check(stored.text, data_folders).problems:  # an earlier version took it
            raise WrongConfigurationError(problems)
        return stored

    @unit_of_work
    def switch_on(self, project_id: int, ready: OrbitConfiguration | None, *, again: bool = False) -> Orbit:
        """`again`: off and on, in one."""
        if again:
            self.stop(project_id)
        found = self.orbit(project_id)
        if found is not None and found.wanted:
            return found
        if ready is None or ready.version != self._orbit.configuration(project_id).version:
            raise ConflictError("Somebody else changed this meanwhile: try again")
        if self._pm_of(project_id) is None:
            raise NotReadyError("This project has no PM", missing="pm")
        now = self._clock()
        self._orbit.switch_on(ready, secrets.token_hex(8), self._events.actor_id, now)
        self._events.add_for_project(project_id, "orbit_started", {}, now)
        return self._orbit.orbits(project_id)[0]

    def pm(self, project_id: int) -> int | None:
        return self._pm_of(project_id)

    @unit_of_work
    def stop(self, project_id: int, *, force: bool = False) -> Orbit | None:
        """Wanted off, by an admin. `force` is noted also when it was wanted off already, and still runs."""
        self._projects.get(project_id)
        now = self._clock()
        was_on = self._orbit.switch_off(project_id, "", {}, self._events.actor_id, now)
        found = self.orbit(project_id)
        if was_on or (force and found is not None):
            self._events.add_for_project(project_id, "orbit_force_stopped" if force else "orbit_stopped", {}, now)
        return found

    @unit_of_work
    def stopped_by_itself(
        self, project_id: int, reason: str, about: Mapping[str, Any], since: datetime | None = None
    ) -> None:
        """It cannot go on: `reason` is a code, and `about` what an admin has to know or decide. `since`: when what
        ended was switched on. Nothing changes when an admin started it anew after that."""
        found = self.orbit(project_id)
        if since is not None and (found is None or found.changed_at != since):
            return
        now = self._clock()
        if self._orbit.switch_off(project_id, reason, about, None, now):
            with acting(via="scheduler"):  # nobody did it: without this, it reads as the first admin's
                self._events.add_for_project(project_id, "orbit_stopped", {"reason": reason}, now)

    def check_off(self, project_id: int) -> None:
        """OrbitOnError while it is wanted on: its team works by the project's code, under its PM."""
        if any(o.wanted for o in self._orbit.orbits(project_id)):
            raise OrbitOnError("Orbit works on this project: stop it first")
