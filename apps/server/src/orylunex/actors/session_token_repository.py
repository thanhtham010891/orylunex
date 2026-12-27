"""The SQL of the tokens a runner opens its sessions with."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from orylunex.core.repository import Repository, dt_required, inserted_id, utc_iso

SessionKind = Literal["lead", "deputy", "work"]


@dataclass(frozen=True)
class SessionToken:
    """What one session may do: act as `actor_id` in one project and, of kind `work`, write on one task."""

    id: int
    actor_id: int
    project_id: int
    kind: SessionKind
    task_id: int | None
    opened_by: int
    created_at: datetime
    expires_at: datetime


# A session holds while its agent still has the role of its kind there, and whoever opened it still leads the project.
_VALID = (
    " FROM session_tokens s"
    " JOIN actors a ON a.id = s.actor_id AND a.disabled_at IS NULL"
    " JOIN actor_projects m ON m.actor_id = s.actor_id AND m.project_id = s.project_id"
    " AND m.role = CASE s.kind WHEN 'lead' THEN 'pm' WHEN 'deputy' THEN 'deputy' ELSE 'teammate' END"
    " JOIN actors o ON o.id = s.opened_by AND o.disabled_at IS NULL"
    " JOIN actor_projects l ON l.actor_id = s.opened_by AND l.project_id = s.project_id"
    " AND l.role IN ('pm', 'deputy')"
)
_COLUMNS = "s.id, s.actor_id, s.project_id, s.kind, s.task_id, s.opened_by, s.created_at, s.expires_at"


class SessionTokenRepository(Repository):
    def by_hash(self, token_hash: str, now: datetime) -> SessionToken | None:
        """The session of a token, if it still holds."""
        rows = self._db.query(
            f"SELECT {_COLUMNS}{_VALID} WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, utc_iso(now))
        )
        if not rows:
            return None
        r = rows[0]
        return SessionToken(r[0], r[1], r[2], r[3], r[4], r[5], dt_required(r[6]), dt_required(r[7]))

    def add(
        self,
        token_hash: str,
        *,
        actor_id: int,
        project_id: int,
        kind: SessionKind,
        task_id: int | None,
        opened_by: int,
        now: datetime,
        expires_at: datetime,
    ) -> int:
        """A new session, in place of the one on the same task, or of the same PM in the project."""
        with self._db.transaction() as conn:
            if task_id is None:
                conn.execute(
                    "DELETE FROM session_tokens WHERE actor_id = ? AND project_id = ? AND task_id IS NULL",
                    (actor_id, project_id),
                )
            else:
                conn.execute("DELETE FROM session_tokens WHERE task_id = ?", (task_id,))
            cur = conn.execute(
                "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, task_id, opened_by, created_at,"
                " expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (token_hash, actor_id, project_id, kind, task_id, opened_by, utc_iso(now), utc_iso(expires_at)),
            )
        return inserted_id(cur)

    def renew(self, session_id: int, opened_by: int, expires_at: datetime) -> bool:
        """False if this agent opened no such session, or if it no longer holds. One whose time passed is renewed: the
        machine of its runner may have slept."""
        with self._db.transaction() as conn:
            held = self._db.query(f"SELECT s.id{_VALID} WHERE s.id = ? AND s.opened_by = ?", (session_id, opened_by))
            if held:
                conn.execute("UPDATE session_tokens SET expires_at = ? WHERE id = ?", (utc_iso(expires_at), session_id))
        return bool(held)

    def end(self, session_id: int, opened_by: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM session_tokens WHERE id = ? AND opened_by = ?", (session_id, opened_by))
        return cur.rowcount > 0

    def purge(self, before: datetime) -> int:
        """Removes the sessions whose time passed before an instant."""
        with self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM session_tokens WHERE expires_at < ?", (utc_iso(before),))
        return cur.rowcount
