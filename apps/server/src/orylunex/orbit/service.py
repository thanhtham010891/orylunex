"""The configuration of a project's orbit: stored only when nothing is wrong with it."""

from collections.abc import Sequence
from dataclasses import asdict

from orylunex.core import orbit_config
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import InvalidError, VersionConflictError
from orylunex.core.repository import unit_of_work
from orylunex.history.repository import EventRepository
from orylunex.orbit.models import OrbitConfiguration
from orylunex.orbit.repository import OrbitRepository
from orylunex.projects.service import ProjectService


class WrongConfigurationError(InvalidError):
    """`problems` says what is wrong and where, without any value of the text."""

    code = "orbit_configuration"

    def __init__(self, problems: Sequence[orbit_config.Problem]):
        super().__init__("The configuration was not saved", problems=[asdict(p) for p in problems])


class OrbitService:
    def __init__(
        self, orbit: OrbitRepository, projects: ProjectService, events: EventRepository, clock: Clock = utcnow
    ):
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
