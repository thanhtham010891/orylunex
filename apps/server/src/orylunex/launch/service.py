"""The file of Start orbit, from the project and its lead as they are now: the only change a request makes is the new
token of the lead."""

import sqlite3
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass

from orylunex.actors.models import Actor, ActorKind, Role
from orylunex.actors.service import ActorService
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import InvalidError, NotFoundError
from orylunex.core.machine import on_this_machine
from orylunex.core.repository import unit_of_work
from orylunex.launch import orbitfile
from orylunex.launch.models import FileLead, Machine, Model
from orylunex.projects.service import ProjectService

NOT_THE_LEAD = "{name} is not the project manager of this project"


@dataclass(frozen=True)
class Written:
    """`other_projects`: the codes of the other projects the lead works in."""

    text: str
    filename: str
    other_projects: list[str]


class LaunchService:
    def __init__(
        self,
        actors: ActorService,
        projects: ProjectService,
        unit: Callable[[], AbstractContextManager[sqlite3.Connection]],
        clock: Clock = utcnow,
    ):
        self._actors = actors
        self._projects = projects
        self._unit = unit  # the transaction of each request (unit_of_work)
        self._clock = clock

    def file(
        self, project_id: int, machine: Machine, lead: tuple[str, int, Model], data_folders: Sequence[str]
    ) -> Written:
        """The orbit file of a project, with a new token for its lead: the lead's other files stop working. `lead`: its
        id, the version the dialog read, and its model. `data_folders`: where this server keeps its data, which no
        session may read on the same machine."""
        # Before the transaction: it may ask the network for a name, and every other write would wait for that.
        private = data_folders if on_this_machine(machine.mcp_url) else ()
        return self._file(project_id, machine, lead, private)

    @unit_of_work
    def _file(self, project_id: int, machine: Machine, lead: tuple[str, int, Model], private: Sequence[str]) -> Written:
        project = self._projects.get(project_id)
        public_id, version, model = lead
        agent = self._lead(public_id, project_id)
        token = self._actors.new_tokens([(public_id, version)])[public_id]
        written = orbitfile.build(
            machine, project.code, FileLead(public_id, model, token), private, self._clock().date()
        )
        return Written(written, "orbit.toml", self._others(project_id, agent))

    def _lead(self, public_id: str, project_id: int) -> Actor:
        try:
            agent = self._actors.agent(public_id)
        except NotFoundError:
            raise InvalidError(NOT_THE_LEAD.format(name=public_id)) from None
        is_pm = agent.projects.get(project_id) == Role.PM.value
        if agent.kind != ActorKind.AGENT or agent.disabled_at is not None or not is_pm:
            raise InvalidError(NOT_THE_LEAD.format(name=agent.name))
        return agent

    def _others(self, project_id: int, agent: Actor) -> list[str]:
        return sorted(p.code for p in self._projects.many({p for p in agent.projects if p != project_id}))
