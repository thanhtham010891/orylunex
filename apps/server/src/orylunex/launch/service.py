"""The file of Start orbit, from the project's agents as they are now: the only change a request makes is their new
tokens, all in one transaction."""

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
from orylunex.launch.models import Does, FileAgent, Machine, Model
from orylunex.projects.service import ProjectService

NOT_IN_TEAM = "{name} is not in this project's team"


@dataclass(frozen=True)
class Chosen:
    """The owner's choices for one agent, as the dialog sends them; `version` is the one it read."""

    public_id: str
    version: int
    does: Does
    model: Model


@dataclass(frozen=True)
class Written:
    """`other_projects`: the codes of the other projects its agents work in."""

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

    def _member(self, public_id: str, project_id: int) -> Actor:
        """The agent, if it is in the project's team: an agent of it, not disabled, whose role there is not viewer."""
        try:
            agent = self._actors.agent(public_id)
        except NotFoundError:
            raise InvalidError(NOT_IN_TEAM.format(name=public_id)) from None
        role = agent.projects.get(project_id)
        if agent.kind != ActorKind.AGENT or agent.disabled_at is not None or role in (None, Role.VIEWER.value):
            raise InvalidError(NOT_IN_TEAM.format(name=agent.name))
        return agent

    def file(self, project_id: int, machine: Machine, chosen: Sequence[Chosen], data_folders: Sequence[str]) -> Written:
        """The orbit file of the chosen agents of the project, each with a new token: their other files stop working.
        `data_folders`: where this server keeps its data, which no session may read on the same machine."""
        # Before the transaction: it may ask the network for a name, and every other write would wait for that.
        private = data_folders if on_this_machine(machine.mcp_url) else ()
        return self._file(project_id, machine, chosen, private)

    @unit_of_work
    def _file(self, project_id: int, machine: Machine, chosen: Sequence[Chosen], private: Sequence[str]) -> Written:
        project = self._projects.get(project_id)
        agents = [self._member(c.public_id, project_id) for c in chosen]
        for agent, choice in zip(agents, chosen, strict=True):
            if (agent.projects[project_id] == Role.PM.value) != (choice.does == "plan"):
                raise InvalidError(f"{agent.name}: the PM of the project plans, and nobody else")
        does = [c.does for c in chosen]
        if does.count("plan") != 1 or "develop" not in does:
            raise InvalidError("A team has exactly one agent that plans, and at least one that develops")
        if machine.merge_status not in {
            s.name for s in self._projects.statuses(project_id) if s.category == "in_progress"
        }:  # in another category nobody could merge there: a pending task waits, and only the PM finishes one
            raise InvalidError(
                f"{project.code} has no status {machine.merge_status!r} in progress: add it in the project's settings"
            )
        tokens = self._actors.new_tokens([(c.public_id, c.version) for c in chosen])
        written = orbitfile.build(
            machine,
            project.code,
            [
                FileAgent(c.public_id, agent.name, c.does, c.model, tokens[c.public_id])
                for agent, c in zip(agents, chosen, strict=True)
            ],
            private,
            self._clock().date(),
        )
        return Written(written, "orbit.toml", self._others(project_id, agents))

    def _others(self, project_id: int, agents: Sequence[Actor]) -> list[str]:
        others = {p for a in agents for p in a.projects if p != project_id}
        return sorted(p.code for p in self._projects.many(others))
