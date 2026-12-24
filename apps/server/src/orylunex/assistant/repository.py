"""The SQL of the assistant's own tables: the changes each agent made today (`agent_changes`) and its seen marks
(`agent_seen`).

Seen marks: per agent and member project, the newest history event, the Brief's hash and
the agent's role that its last `my_work` covered there. `has_work` tells what is new since; only `my_work` moves a
mark, after its answer is built, in a write of its own that never fails the call (Access.later)."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

from orylunex.core.clock import Clock
from orylunex.core.db import Database
from orylunex.core.repository import Repository, scalar_int, utc_iso


class ChangeRepository(Repository):
    """How many changes each agent made with each token, per org day."""

    def count(self, actor_id: int, token_generation: int, day: date) -> int:
        rows = self._db.query(
            "SELECT count FROM agent_changes WHERE actor_id = ? AND token_generation = ? AND day = ?",
            (actor_id, token_generation, day.isoformat()),
        )
        return scalar_int(rows) if rows else 0

    def add(self, actor_id: int, token_generation: int, day: date, count: int, keep_from: date) -> None:
        """Adds to the count of `day`, and deletes the counts of the days before `keep_from`."""
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO agent_changes (actor_id, token_generation, day, count) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (actor_id, token_generation, day) DO UPDATE SET count = count + excluded.count",
                (actor_id, token_generation, day.isoformat(), count),
            )
            conn.execute("DELETE FROM agent_changes WHERE day < ?", (keep_from.isoformat(),))


@dataclass(frozen=True)
class Mark:
    event_id: int
    brief_hash: str
    role: str
    seen_at: datetime


class SeenMarks:
    """The marks of one database (an agent's toolbox holds one)."""

    def __init__(self, db: Database, clock: Clock):
        self._db = db
        self.clock = clock

    def of(self, actor_id: int) -> dict[int, Mark]:
        """Project id -> the agent's mark there."""
        rows = self._db.query(
            "SELECT project_id, event_id, brief_hash, role, seen_at FROM agent_seen WHERE actor_id = ?", (actor_id,)
        )
        return {
            r["project_id"]: Mark(r["event_id"], r["brief_hash"], r["role"], datetime.fromisoformat(r["seen_at"]))
            for r in rows
        }

    def newest_event_id(self) -> int:
        """The last id the history gave, even when that event was deleted since: MAX(id) would go back after a
        cascade, and tell old work as new."""
        rows = self._db.query("SELECT seq FROM sqlite_sequence WHERE name = 'events'")
        return int(rows[0][0]) if rows else 0

    @staticmethod
    def record(conn: sqlite3.Connection, actor_id: int, marks: Mapping[int, Mark]) -> None:
        """Writes the marks that are still memberships with the same role: a project the agent left between its
        `my_work` and this write gets no mark back, and a role changed meanwhile keeps the old mark (`joined`)."""
        conn.executemany(
            "INSERT INTO agent_seen (actor_id, project_id, event_id, brief_hash, role, seen_at)"
            " SELECT ?, ?, ?, ?, ?, ? FROM actor_projects"
            " WHERE actor_id = ? AND project_id = ? AND role = ? AND role <> 'viewer'"
            " ON CONFLICT (actor_id, project_id) DO UPDATE SET event_id = excluded.event_id,"
            " brief_hash = excluded.brief_hash, role = excluded.role, seen_at = excluded.seen_at",
            [
                (actor_id, p, m.event_id, m.brief_hash, m.role, utc_iso(m.seen_at), actor_id, p, m.role)
                for p, m in marks.items()
            ],
        )
