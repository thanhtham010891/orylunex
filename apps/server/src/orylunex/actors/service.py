"""Who works on the tasks: the people, and the AI agents an admin adds, each connecting with its id and its token."""

import builtins
import hashlib
import hmac
import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from orylunex.actors.models import PUBLIC_ID_PATTERN, Actor, ActorKind, Role, clean_name, clean_role, clean_specialty
from orylunex.actors.repository import ActorRepository
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.patch import changed_by_someone, expect_version
from orylunex.core.repository import unit_of_work

MAX_ACTORS = 200
"""How many actors there can be: each agent is one, kept for its history."""

MAX_PROJECT_ROLES = 100
"""In how many projects one agent can be a member."""

ISSUED_PREFIX = "oryl_"
"""How every token starts: one pasted in the wrong place is known for what it is."""
_ID_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"


class ActorNameTakenError(ConflictError):
    code = "actor_name_taken"


class AgentHasWorkError(ConflictError):
    """An agent named in the history, on a task or by a question: it is disabled, not removed."""

    code = "agent_has_work"


class OnePmError(ConflictError):
    """A project has at most one PM."""

    code = "one_pm"


TEAMMATES_BY_PM = "Only the PM of a project makes its teammates"
NO_DEPUTY = "No project can have a deputy yet"
MADE_FOR_ONE = "{name} was made by the PM of its project: it can only be taken out of it"
CANNOT_CONNECT = "{name} was made by the PM of its project: it has no token of its own"
ONE_PM = "Project {code} already has a PM: {name}. Make that agent something else first."


class NotAllowedError(Exception):
    """A connection refused: an unknown id, a wrong token, a disabled agent. The message does not say which, so that
    trying ids or tokens teaches nothing."""


@dataclass(frozen=True)
class AddedAgent:
    actor: Actor
    token: str
    """Shown once: only its SHA-256 is kept."""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def free_public_id(actors: ActorRepository) -> str:
    while True:
        public_id = "act_" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))
        if actors.by_public_id(public_id) is None:
            return public_id


def _new_token() -> str:
    return ISSUED_PREFIX + secrets.token_urlsafe(32)


class ActorService:
    def __init__(
        self, actors: ActorRepository, clock: Clock = utcnow, project_exists: Callable[[int], bool] | None = None
    ):
        """`project_exists` says whether a project is there (actors know nothing else of projects); without it, the
        database refuses a role in a project that is not."""
        self._actors = actors
        self._unit = actors.atomic
        self._clock = clock
        self._project_exists = project_exists

    def list(self) -> list[Actor]:
        return self._actors.list()

    def get(self, actor_id: int) -> Actor | None:
        return self._actors.get(actor_id)

    def many(self, ids: set[int]) -> builtins.list[Actor]:
        return self._actors.many(ids)

    def agent(self, public_id: str) -> Actor:
        """The agent of this id; NotFoundError if there is none."""
        actor = self._actors.by_public_id(public_id.strip().lower())
        if actor is None or actor.kind != ActorKind.AGENT:
            raise NotFoundError(f"No agent has the id {public_id.strip()}")
        return actor

    def memberships(self, actor_id: int) -> builtins.list[tuple[int, str, str]]:
        """(project id, role, project code) of each project the actor is a member of, read now: what an agent may
        reach."""
        return self._actors.memberships(actor_id)

    def project_states(self, project_ids: Iterable[int]) -> dict[int, tuple[int | None, bool]]:
        """{project id: (its active PM's actor id, None if none; whether its agents are paused)}, read now."""
        return self._actors.project_states(project_ids)

    @unit_of_work
    def add_agent(
        self, name: str, projects: Mapping[int, str] | None = None, specialties: Mapping[int, str] | None = None
    ) -> AddedAgent:
        """A new agent, with its id and its token, and the projects it is a member of, with its role in each (it may
        have none yet: it then reaches nothing) and its specialty in some. A name already taken, by an agent or by the
        person, is refused: an agent never acts under another's name."""
        name = clean_name(name)
        project_roles = self._clean_access(projects or {}, None)
        kept = _clean_specialties(specialties, project_roles)
        taken = self._actors.by_name(name)
        if taken is not None:
            raise ActorNameTakenError(f"'{taken.name}' is already the name of an actor")
        if len(self._actors.list()) >= MAX_ACTORS:
            raise InvalidError(f"There are already {MAX_ACTORS} actors")
        token = _new_token()
        actor = self._actors.add_agent(
            name, project_roles, free_public_id(self._actors), _digest(token), self._clock(), specialties=kept
        )
        return AddedAgent(actor, token)

    def _clean_access(self, projects: Mapping[int, str], actor: Actor | None) -> dict[int, str]:
        """The memberships an admin gives, checked: a project has at most one PM, and `actor` (None: a new agent) may be
        it only where no other agent is. A teammate stays one where it is, and nobody becomes one here."""
        if len(projects) > MAX_PROJECT_ROLES:
            raise InvalidError(f"An agent is a member of {MAX_PROJECT_ROLES} projects at most")
        project_roles = {project_id: clean_role(r).value for project_id, r in projects.items()}
        for project_id in project_roles:
            if self._project_exists is not None and not self._project_exists(project_id):
                raise NotFoundError(f"Project {project_id} not found")
        for project_id, role in project_roles.items():
            if role == Role.DEPUTY.value:
                raise InvalidError(NO_DEPUTY)
            if role == Role.TEAMMATE.value and (actor is None or actor.projects.get(project_id) != role):
                raise InvalidError(TEAMMATES_BY_PM)
            if role != Role.TEAMMATE.value and actor is not None and actor.made_by_project is not None:
                raise InvalidError(MADE_FOR_ONE.format(name=actor.name))
        managed = [p for p, r in project_roles.items() if r == Role.PM.value]
        for _project, (pm_id, name, code) in sorted(self._actors.pms_of(managed).items()):
            if actor is None or pm_id != actor.id:
                raise OnePmError(ONE_PM.format(code=code, name=name), project=code, pm=name)
        return project_roles

    def authenticate(self, public_id: str, token: str) -> Actor:
        """The agent that connects with this id and this token: refused if the id is no agent's, if the token is not
        its own (or it has none yet), or if it is disabled."""
        refused = NotAllowedError("Unknown agent id or wrong token")
        public_id = public_id.strip().lower()
        if not PUBLIC_ID_PATTERN.fullmatch(public_id) or not token:
            raise refused
        actor = self._actors.by_public_id(public_id)
        stored = self._actors.token_hash(actor.id) if actor is not None else None
        # Compared even when there is nothing to compare with, so that an unknown id takes as long as a wrong token.
        matches = hmac.compare_digest(_digest(token), stored or _digest(_new_token()))
        if actor is None or actor.kind != ActorKind.AGENT or stored is None or not matches:
            raise refused
        if actor.disabled_at is not None:
            raise refused
        return actor

    def _edited(self, public_id: str, expected_version: int | None) -> Actor:
        """The agent to change, refused with VersionConflictError if it is no longer at `expected_version` (None: the
        caller edits whatever is there now, as the command line does)."""
        actor = self.agent(public_id)
        expect_version(actor, expected_version, actor.name)
        return actor

    def _connecting(self, public_id: str, expected_version: int | None) -> Actor:
        """The agent to give a token, refused if the PM of its project made it."""
        actor = self._edited(public_id, expected_version)
        if actor.made_by_project is not None:
            raise InvalidError(CANNOT_CONNECT.format(name=actor.name))
        return actor

    def _saved(self, public_id: str, done: bool) -> Actor:
        """The agent after a change; VersionConflictError if another write moved its version on first."""
        actor = self.agent(public_id)
        if not done:
            raise changed_by_someone(actor.name, actor)
        return actor

    @unit_of_work
    def set_access(
        self,
        public_id: str,
        *,
        projects: Mapping[int, str],
        specialties: Mapping[int, str] | None = None,
        expected_version: int | None = None,
    ) -> Actor:
        """Sets the projects an agent is a member of, with its role in each and its specialty in some, which replace
        the ones before."""
        actor = self._edited(public_id, expected_version)
        project_roles = self._clean_access(projects, actor)
        kept = _clean_specialties(specialties, project_roles)
        if project_roles == actor.projects and kept == actor.specialties:
            return actor
        saved = self._saved(public_id, self._actors.set_access(actor.id, actor.version, project_roles, kept))
        ended = [p for p, r in actor.projects.items() if r == Role.PM.value and project_roles.get(p) != Role.PM.value]
        if ended:  # its tenure as PM ended there: what waited for it waits for the people, for good
            self._actors.escalate_questions_to(actor.id, ended, self._clock())
        return saved

    @unit_of_work
    def new_token(self, public_id: str, expected_version: int | None = None) -> str:
        """A new token for the agent: the one before stops working at once."""
        actor = self._connecting(public_id, expected_version)
        token = _new_token()
        self._saved(public_id, self._actors.set_token_hash(actor.id, actor.version, _digest(token)))
        return token

    @unit_of_work
    def new_tokens(self, wanted: Iterable[tuple[str, int]]) -> dict[str, str]:
        """New tokens for several agents, {public id: token}, all or none: every version is checked before any token
        changes, and one agent no longer at its version refuses them all (VersionConflictError, that agent as it is
        now). The tokens before stop working at once."""
        agents = [self._connecting(public_id, version) for public_id, version in wanted]
        tokens: dict[str, str] = {}
        for agent in agents:
            token = _new_token()
            self._saved(agent.public_id or "", self._actors.set_token_hash(agent.id, agent.version, _digest(token)))
            tokens[agent.public_id or ""] = token
        return tokens

    @unit_of_work
    def set_disabled(self, public_id: str, disabled: bool, expected_version: int | None = None) -> Actor:
        """A disabled agent cannot connect; it stays in the history and on its tasks."""
        actor = self._edited(public_id, expected_version)
        if (actor.disabled_at is not None) == disabled:
            return actor
        at = self._clock() if disabled else None
        saved = self._saved(public_id, self._actors.set_disabled(actor.id, actor.version, at))
        if at is not None:  # a disabled PM is no PM: what waited for it waits for the people, for good
            self._actors.escalate_questions_to(actor.id, None, at)
        return saved

    @unit_of_work
    def remove(self, public_id: str) -> Actor:
        """Removes an agent that did nothing. One named in the history, on a task or by a question is refused
        (AgentHasWorkError), and left as it is: an admin disables it, so that what it did keeps its name."""
        actor = self.agent(public_id)
        if self._actors.has_traces(actor.id):
            raise AgentHasWorkError(f"{actor.name} has done some work: disable it instead (orylunex actor disable)")
        self._actors.remove(actor.id)
        return actor


def _clean_specialties(specialties: Mapping[int, str] | None, projects: Mapping[int, str]) -> dict[int, str]:
    """The specialties of the memberships, checked; one of a project the agent is not a member of is refused."""
    kept: dict[int, str] = {}
    for project_id, specialty in (specialties or {}).items():
        if project_id not in projects:
            raise InvalidError(f"A specialty is for a project the agent is a member of, not project {project_id}")
        cleaned = clean_specialty(specialty)
        if cleaned is not None:
            kept[project_id] = cleaned
    return kept
