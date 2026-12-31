"""Who calls: the one place that turns an id and a token into an agent and what it may reach. The token is the agent's
own, that of one session, which a runner opened with its PM's, or that of a project's orbit."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from orylunex.actors.models import PUBLIC_ID_PATTERN, Actor, Role
from orylunex.actors.service import ISSUED_PREFIX, ActorService, NotAllowedError
from orylunex.actors.session_token_repository import OrbitToken, SessionKind, SessionToken, SessionTokenRepository
from orylunex.core.clock import Clock, utcnow
from orylunex.core.repository import unit_of_work

SESSION_PREFIX = ISSUED_PREFIX + "session_"
ORBIT_PREFIX = ISSUED_PREFIX + "orbit_"
LIVES = timedelta(minutes=15)
"""How long a session's token is good for unless it is renewed: it ends by itself when its runner dies."""
KEPT_AFTER = timedelta(days=7)
"""How long after its time a session can still be renewed."""


@dataclass(frozen=True)
class Caller:
    """`session`: the one session its token is for. `orbit`: the token is that of a project's orbit. Neither: the
    agent's own token, good where it is the PM."""

    agent: Actor
    session: SessionToken | None = None
    orbit: OrbitToken | None = None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class CallerService:
    def __init__(self, sessions: SessionTokenRepository, actors: ActorService, clock: Clock = utcnow):
        self._sessions = sessions
        self._actors = actors
        self._unit = sessions.atomic
        self._clock = clock

    def authenticate(self, public_id: str, token: str) -> Caller:
        """The caller, or NotAllowedError, the same for every reason."""
        session, orbit = None, None
        if token.startswith(SESSION_PREFIX):
            session = self._sessions.by_hash(_digest(token), self._clock())
        elif token.startswith(ORBIT_PREFIX):
            orbit = self._sessions.orbit_by_hash(_digest(token))
        else:
            return Caller(self._actors.authenticate(public_id, token))
        public_id, held = public_id.strip().lower(), session or orbit
        agent = self._actors.get(held.actor_id) if held is not None else None
        if agent is None or not PUBLIC_ID_PATTERN.fullmatch(public_id) or agent.public_id != public_id:
            raise NotAllowedError("Unknown agent id or wrong token")
        return Caller(agent, session, orbit)

    def memberships(self, caller: Caller) -> list[tuple[int, str, str]]:
        """(project id, role, code) of what the caller reaches: a session and an orbit, their project only; an agent's
        own token, the projects where it is the PM. A teammate works through the sessions of a runner."""
        found = self._actors.memberships(caller.agent.id)
        held = caller.session or caller.orbit
        if held is None:
            return [m for m in found if m[1] == Role.PM.value]
        return [m for m in found if m[0] == held.project_id]

    @unit_of_work
    def open(
        self,
        opened_by: int,
        actor_id: int,
        project_id: int,
        kind: SessionKind,
        task_id: int | None,
        orbit_id: int | None = None,
    ) -> tuple[int, str]:
        """A session and its token, told once. Whoever calls this checked who may open what. The session before it on
        the same task, or of the same PM there, ends: its runner is gone. `orbit_id`: the orbit that opens it, and with
        which it ends."""
        token, now = SESSION_PREFIX + secrets.token_urlsafe(32), self._clock()
        made = self._sessions.add(
            _digest(token),
            actor_id=actor_id,
            project_id=project_id,
            kind=kind,
            task_id=task_id,
            opened_by=opened_by,
            now=now,
            expires_at=now + LIVES,
            orbit_id=orbit_id,
        )
        return made, token

    def renew(self, session_id: int, opened_by: int) -> datetime | None:
        """Until when it now holds; None if it ended, or is not this agent's."""
        until = self._clock() + LIVES
        return until if self._sessions.renew(session_id, opened_by, until) else None

    def end(self, session_id: int, opened_by: int) -> bool:
        return self._sessions.end(session_id, opened_by)

    @unit_of_work
    def begin_orbit(self, actor_id: int, project_id: int) -> str:
        """A token for the orbit of a project, told once, in place of the one before. It has no time limit: a machine
        that sleeps for a night would wake up to one that is refused. Whoever calls this checked who the PM is."""
        token = ORBIT_PREFIX + secrets.token_urlsafe(32)
        self._sessions.add_orbit(_digest(token), actor_id, project_id, self._clock())
        return token

    def end_orbit(self, project_id: int) -> None:
        self._sessions.end_orbit(project_id)

    def end_orbits(self) -> int:
        """What is left when no orbit runs."""
        return self._sessions.end_orbit(None)

    def purge(self) -> int:
        """Removes the sessions that can no longer be renewed (a job of the scheduler)."""
        return self._sessions.purge(self._clock() - KEPT_AFTER)
