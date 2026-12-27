"""What the sessions of a runner are doing, as the runner says it: one row per agent and task, and one per agent and
project for its PM. Best-effort and in a table of its own, as presence: it changes no task, and moves no version."""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from orylunex.core.repository import Repository, dt, utc_iso
from orylunex.core.status import UNFINISHED_SQL

SessionKind = Literal["lead", "work"]
"""The PM of a project, or a teammate on a task."""
SessionState = Literal["running", "ended", "failed", "stuck"]
SESSION_STATES: tuple[str, ...] = get_args(SessionState)
UNHEARD_AFTER = timedelta(minutes=3)
"""A runner says every minute that a session runs."""


StepState = Literal["running", "done", "failed"]
MAX_STEPS = 50
MAX_STEP_TEXT = 300
MAX_AT = 32_503_680_000
"""The year 3000: a later second is no date."""


@dataclass(frozen=True)
class SessionStep:
    """One tool a session used, in the runner's words: `$ npm test`, `Edit app/db.py`."""

    at: int  # seconds since 1970, by the runner's clock
    state: StepState
    text: str

    @property
    def began(self) -> datetime:
        return datetime.fromtimestamp(self.at, UTC)


@dataclass(frozen=True)
class SessionNote:
    id: str
    actor_id: int
    project_id: int
    task_id: int | None  # None: the PM's
    step: str
    state: str
    steps: list[SessionStep] | None = None  # the last ones, the newest last; None: as they were


@dataclass(frozen=True)
class ShownSession:
    """A session people should know of: it runs, or was last heard of running, or needs somebody."""

    id: str
    actor_id: int
    project_id: int
    task_id: int | None
    step: str
    state: SessionState
    started_at: datetime
    seen_at: datetime
    doing: SessionStep | None  # its newest step


class SessionRepository(Repository):
    def owner(self, session_id: str) -> int | None:
        """The agent that first sent this id."""
        rows = self._db.query("SELECT actor_id FROM agent_sessions WHERE id = ?", (session_id,))
        return rows[0][0] if rows else None

    @staticmethod
    def note(conn: sqlite3.Connection, note: SessionNote, now: datetime) -> None:
        """Keeps the newest session of the agent there. Another one takes its place when it runs or is stuck: the late
        end of an older one changes nothing. It started when it last began to run. Its steps go once it ended:
        they are for those who follow it."""
        at = utc_iso(now)
        kept = [] if note.state in ("ended", "failed") else note.steps
        steps = None if kept is None else json.dumps([[s.at, s.state, s.text] for s in kept], ensure_ascii=False)
        place = (note.actor_id, note.project_id, note.task_id or 0)
        there = "actor_id = ? AND project_id = ? AND COALESCE(task_id, 0) = ?"
        row = conn.execute(f"SELECT id, state FROM agent_sessions WHERE {there}", place).fetchone()
        if row is not None and row[0] == note.id:
            begins = note.state == "running" and row[1] != "running"
            conn.execute(
                "UPDATE agent_sessions SET step = ?, state = ?, seen_at = ?, steps = COALESCE(?, steps),"
                " started_at = CASE WHEN ? THEN ? ELSE started_at END WHERE id = ?",
                (note.step, note.state, at, steps, begins, at, note.id),
            )
            return
        if row is not None:
            if note.state not in ("running", "stuck"):
                return
            conn.execute("DELETE FROM agent_sessions WHERE id = ?", (row[0],))
        conn.execute(
            "INSERT INTO agent_sessions (id, actor_id, project_id, task_id, step, state, started_at, seen_at, steps)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
            (note.id, note.actor_id, note.project_id, note.task_id, note.step, note.state, at, at, steps or "[]"),
        )

    def shown(self, now: datetime) -> list[ShownSession]:
        """Those that run; while their task is unfinished and still that agent's, those not heard of since and those
        that are stuck; and a PM that is stuck."""
        rows = self._db.query(
            "SELECT s.id, s.actor_id, s.project_id, s.task_id, s.step, s.state, s.started_at, s.seen_at,"
            " json_extract(s.steps, '$[#-1]')"
            " FROM agent_sessions s LEFT JOIN tasks t ON t.id = s.task_id WHERE s.state IN ('running', 'stuck')"
            " AND ((s.state = 'running' AND s.seen_at > ?) OR (s.state = 'stuck' AND s.task_id IS NULL)"
            f" OR (t.assignee_id = s.actor_id AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL}))"
            " ORDER BY s.started_at, s.id",
            (utc_iso(now - UNHEARD_AFTER),),
        )
        return [
            ShownSession(r[0], r[1], r[2], r[3], r[4], r[5], started, seen, _step(json.loads(r[8])) if r[8] else None)
            for r in rows
            if (started := dt(r[6])) is not None and (seen := dt(r[7])) is not None
        ]

    def steps(self, session_id: str) -> list[SessionStep]:
        """The last steps of a session, the newest last; none for one that ended or is not known."""
        rows = self._db.query("SELECT steps FROM agent_sessions WHERE id = ?", (session_id,))
        return [_step(kept) for kept in json.loads(rows[0][0])] if rows else []

    def at_work(self, actor_ids: Iterable[int], now: datetime) -> set[int]:
        """The agents among `actor_ids` a session of which runs now."""
        rows = self._db.query(
            "SELECT DISTINCT actor_id FROM agent_sessions WHERE state = 'running' AND seen_at > ?",
            (utc_iso(now - UNHEARD_AFTER),),
        )
        return {r[0] for r in rows} & set(actor_ids)


def _step(kept: list[Any]) -> SessionStep:
    at, state, text = kept
    return SessionStep(at, state, text)
