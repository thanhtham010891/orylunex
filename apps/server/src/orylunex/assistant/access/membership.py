"""What an agent reaches: the projects it is a member of, read from the database on every request.
Every check of the assistant asks one `Membership`."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from orylunex.actors.models import Actor, Role
from orylunex.assistant.errors import PAUSED, ROLE_REFUSED, PausedError, ToolError, not_found

ProjectSet = frozenset[int]

# What a teammate may write, on the task it works on; the rest is said in a comment (writes_view.py).
TEAMMATE_WRITES = frozenset({"update_tasks", "add_comment", "attach_text", "ask_human"})
# What only the PM of a project reads: its views of the project, and what became of its proposals.
PM_READS = frozenset({"get_proposal", "team_status", "project_health"})


def for_a_teammate(tool: str, writes: bool) -> bool:
    return tool in TEAMMATE_WRITES if writes else tool not in PM_READS


ProjectStates = Mapping[int, tuple[int | None, bool]]
"""{project id: (its active PM's actor id or None, whether its agents are paused)}, as ActorService.project_states
reads them."""


@dataclass(frozen=True)
class Membership:
    """`roles`: project id -> the agent's role there; `codes`: the code of each of those projects (upper case) -> its
    id. Home is never in them, and there is no role in the organization. `pms`: the active PM of each of those projects
    (None: none); `paused`: those whose agents a person paused. Both are read with the memberships, inside each call's
    transaction, and are not part of `key`."""

    agent: Actor
    roles: Mapping[int, str]
    codes: Mapping[str, int]
    pms: Mapping[int, int | None] = field(default_factory=dict)
    paused: frozenset[int] = frozenset()

    @classmethod
    def of(
        cls, agent: Actor, rows: Iterable[tuple[int, str, str]], states: ProjectStates | None = None
    ) -> "Membership":
        """From (project id, role, code) rows, as ActorService.memberships reads them, and the states of those
        projects."""
        found = list(rows)
        states = states or {}
        roles = {p: r for p, r, _ in found}
        return cls(
            agent,
            roles,
            {c.upper(): p for p, _, c in found},
            {p: states[p][0] if p in states else None for p in roles},
            frozenset(p for p in roles if p in states and states[p][1]),
        )

    @property
    def projects(self) -> ProjectSet:
        return frozenset(self.roles)

    @property
    def key(self) -> tuple[Any, ...]:
        """What the objects built for the agent depend on: any change of a membership, a role or a code, of the
        token or of the disabled state (both move the agent's version) gives another key."""
        found = frozenset((p, r, c) for c, p in self.codes.items() for r in [self.roles[p]])
        return (self.agent.id, self.agent.version, found)

    def role(self, project_id: int | None) -> str | None:
        return None if project_id is None else self.roles.get(project_id)

    def resolve_code(self, code: str) -> int:
        """The project of a code, in any case; not found if it is no member project's."""
        project_id = self.codes.get(code.strip().upper())
        if project_id is None:
            raise not_found("Project", code.strip().upper())
        return project_id

    def code_of(self, project_id: int) -> str:
        return next(c for c, p in self.codes.items() if p == project_id)

    def leads(self) -> bool:
        """Whether it is the PM of a project it reaches."""
        return Role.PM.value in self.roles.values()

    def pm_of(self, project_id: int | None) -> int | None:
        """The actor id of the active PM of a member project (None: it has none, or it is not a member project)."""
        return None if project_id is None else self.pms.get(project_id)

    def is_pm(self, project_id: int | None) -> bool:
        """Whether this agent is the active PM of a member project."""
        return project_id is not None and project_id in self.roles and self.pms.get(project_id) == self.agent.id

    def check_not_paused(self, project_id: int | None) -> None:
        """Refuses a change in a member project whose agents a person paused."""
        if project_id is not None and project_id in self.paused:
            raise PausedError(PAUSED.format(code=self.code_of(project_id)))

    def check_role(self, tool: str, writes: bool, project_id: int) -> None:
        """Refuses `tool` in a member project where the agent's role does not allow it: only its PM plans, forms the
        team and uses the PM's own tools; a teammate writes on its work only."""
        role = self.roles[project_id]
        if role != Role.PM.value and not for_a_teammate(tool, writes):
            raise ToolError(ROLE_REFUSED.format(role=role, code=self.code_of(project_id), tool=tool))
