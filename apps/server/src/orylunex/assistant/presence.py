"""When each agent was seen, noted by `orylunex mcp`: after its answer is built or
sent, best-effort, at most once a minute per agent unless its state changes. A note never fails or slows
a call: a write that cannot be made is dropped, and the process writes none for a while."""

import logging
import sqlite3
import threading
from dataclasses import replace
from datetime import datetime, timedelta

from orylunex.assistant.gateway import AgentSession
from orylunex.core.clock import Clock, utcnow
from orylunex.team.models import Presence, PresenceState
from orylunex.team.queries import presence_state
from orylunex.team.repository import PresenceRepository

log = logging.getLogger("orylunex.assistant")

REWRITE_AFTER = timedelta(minutes=1)
"""A note whose state is the one written is written again only this long after."""
QUIET_AFTER_FAILURE = timedelta(seconds=30)
"""After a write that failed, the process writes no presence for this long: a busy web server costs one short wait."""
WAIT_MS = 250


class PresenceNotes:
    """In memory per agent: its newest values, and the state and time of its last write. Starts empty with the
    process, so the first note of each agent is written."""

    def __init__(self, clock: Clock = utcnow):
        self._clock = clock
        self._rows: dict[int, Presence] = {}
        self._written: dict[int, tuple[PresenceState, datetime]] = {}
        self._quiet_until: datetime | None = None
        self._lock = threading.Lock()

    def safe_note(
        self,
        session: AgentSession,
        *,
        asked: bool = False,
        tool: bool = False,
    ) -> None:
        """`note`, whose every failure is logged and dropped: bookkeeping never fails a call."""
        try:
            self.note(session, asked=asked, tool=tool)
        except Exception as exc:
            log.error("the presence of an agent failed: %s", type(exc).__name__)

    def note(
        self,
        session: AgentSession,
        *,
        asked: bool = False,
        tool: bool = False,
    ) -> None:
        """A served call of the agent: `asked` when its runner asked what it may start, `tool` for a
        tool call. Runs in the worker thread, after the answer."""
        now = self._clock()
        actor_id = session.membership.agent.id
        with self._lock:
            row = self._rows.get(actor_id) or Presence(actor_id)
            row = replace(
                row,
                called_at=now,
                asked_at=now if asked else row.asked_at,
                tool_at=now if tool else row.tool_at,
            )
            self._rows[actor_id] = row
            state = presence_state(row, now)
            written = self._written.get(actor_id)
            if written is not None and written[0] == state and now - written[1] < REWRITE_AFTER:
                return
            if self._quiet_until is not None and now < self._quiet_until:
                return
        db = session.database
        if not db.writes:  # a read-only connection (an agent in no project, over stdio): nothing is ever written
            return
        try:
            with db.try_write(WAIT_MS) as conn:
                if conn is None:
                    raise sqlite3.OperationalError("database is locked")
                PresenceRepository.note(conn, row)
        except sqlite3.Error as exc:  # its type only
            log.info("the presence of an agent was not written: %s", type(exc).__name__)
            with self._lock:
                self._quiet_until = now + QUIET_AFTER_FAILURE
            return
        with self._lock:
            self._written[actor_id] = (state, now)
