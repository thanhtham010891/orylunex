import builtins
import sqlite3
from datetime import datetime

from orylunex.accounts.models import Link, LinkKind
from orylunex.actors.models import Access
from orylunex.core.repository import Repository, dt_required, inserted_id, scalar_int, utc_iso

PURGE_BATCH = 500

# A person who may sign in, from `actors a`.
_ACTIVE = "a.kind = 'human' AND a.access IS NOT NULL AND a.disabled_at IS NULL"
# A link that still works (`?`: now), from `links l`: its maker must still be an active admin, and the person of a
# reset link still an active member (an admin's password is set on the command line only).
_OPEN = (
    "l.used_at IS NULL AND l.withdrawn_at IS NULL AND l.expires_at > ?"
    " AND EXISTS (SELECT 1 FROM actors a WHERE a.id = l.made_by AND a.access = 'admin' AND a.disabled_at IS NULL)"
    " AND (l.actor_id IS NULL OR EXISTS (SELECT 1 FROM actors m WHERE m.id = l.actor_id"
    " AND m.access = 'member' AND m.disabled_at IS NULL))"
)


def row_to_link(row: sqlite3.Row) -> Link:
    return Link(
        id=row["id"],
        kind=LinkKind(row["kind"]),
        person=(row["actor_id"], row["name"]) if row["actor_id"] is not None else None,
        created_at=dt_required(row["created_at"]),
        expires_at=dt_required(row["expires_at"]),
    )


class AccountRepository(Repository):
    """The passwords, sessions and links of people, and what only accounts change of `actors`: a person's name, access
    and disabled state. Instants are stored in UTC, as SQL compares them."""

    def cookie_name(self) -> str:
        name: str = self._db.query("SELECT cookie FROM org")[0]["cookie"]
        return name

    # ---------------- passwords ----------------

    def any_password(self) -> bool:
        return bool(self._db.query("SELECT EXISTS (SELECT 1 FROM credentials)")[0][0])

    def password_hash(self, actor_id: int) -> str | None:
        """The stored hash of an active person; None for anyone else."""
        rows = self._db.query(
            "SELECT c.password_hash FROM credentials c JOIN actors a ON a.id = c.actor_id"
            f" WHERE a.id = ? AND {_ACTIVE}",
            (actor_id,),
        )
        return rows[0]["password_hash"] if rows else None

    def set_password_hash(self, actor_id: int, password_hash: str, at: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO credentials (actor_id, password_hash, changed_at) VALUES (?, ?, ?)"
                " ON CONFLICT (actor_id) DO UPDATE SET password_hash = excluded.password_hash,"
                " changed_at = excluded.changed_at",
                (actor_id, password_hash, utc_iso(at)),
            )

    # ---------------- sessions ----------------

    def add_session(self, token_hash: str, key_hash: str, actor_id: int, at: datetime, expires_at: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, key_hash, actor_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (token_hash, key_hash, actor_id, utc_iso(at), utc_iso(expires_at)),
            )

    def session(self, token_hash: str, key_hash: str, now: datetime) -> sqlite3.Row | None:
        """The open session of these two secrets, with its active person: one statement, run on every request."""
        rows = self._db.query(
            "SELECT s.expires_at, a.id, a.name, a.kind, a.created_at, a.version, a.access"
            " FROM sessions s JOIN actors a ON a.id = s.actor_id"
            f" WHERE s.token_hash = ? AND s.key_hash = ? AND s.expires_at > ? AND {_ACTIVE}",
            (token_hash, key_hash, utc_iso(now)),
        )
        return rows[0] if rows else None

    def end_session(self, token_hash: str, actor_id: int) -> None:
        """Ends this session if it is this person's: a cookie alone says nothing of who sent it."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ? AND actor_id = ?", (token_hash, actor_id))

    def end_sessions_of(self, actor_id: int, but: str | None = None) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE actor_id = ? AND token_hash IS NOT ?", (actor_id, but))

    def purge_sessions(self, before: datetime) -> int:
        """Deletes a batch of the sessions that ended by `before`; how many."""
        with self._db.transaction() as conn:
            return conn.execute(
                "DELETE FROM sessions WHERE token_hash IN"
                " (SELECT token_hash FROM sessions WHERE expires_at <= ? LIMIT ?)",
                (utc_iso(before), PURGE_BATCH),
            ).rowcount

    # ---------------- links ----------------

    def add_link(
        self, secret_hash: str, kind: LinkKind, actor_id: int | None, made_by: int, at: datetime, expires_at: datetime
    ) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO links (secret_hash, kind, actor_id, made_by, created_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (secret_hash, kind.value, actor_id, made_by, utc_iso(at), utc_iso(expires_at)),
            )
        return inserted_id(cur)

    def open_links(self, now: datetime) -> builtins.list[Link]:
        """The newest first."""
        rows = self._db.query(
            "SELECT l.id, l.kind, l.actor_id, p.name, l.created_at, l.expires_at FROM links l"
            f" LEFT JOIN actors p ON p.id = l.actor_id WHERE {_OPEN} ORDER BY l.id DESC",
            (utc_iso(now),),
        )
        return [row_to_link(r) for r in rows]

    def open_link(self, secret_hash: str, now: datetime) -> Link | None:
        rows = self._db.query(
            "SELECT l.id, l.kind, l.actor_id, p.name, l.created_at, l.expires_at FROM links l"
            f" LEFT JOIN actors p ON p.id = l.actor_id WHERE l.secret_hash = ? AND {_OPEN}",
            (secret_hash, utc_iso(now)),
        )
        return row_to_link(rows[0]) if rows else None

    def use_link(self, link_id: int, at: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute("UPDATE links SET used_at = ? WHERE id = ?", (utc_iso(at), link_id))

    def withdraw_link(self, link_id: int, at: datetime) -> bool:
        """False when no open link has this id."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE links AS l SET withdrawn_at = ? WHERE l.id = ? AND {_OPEN}",
                (utc_iso(at), link_id, utc_iso(at)),
            )
        return cur.rowcount > 0

    def withdraw_links_of(self, actor_id: int, at: datetime) -> None:
        """The open reset links of a person end."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE links SET withdrawn_at = ? WHERE actor_id = ? AND used_at IS NULL AND withdrawn_at IS NULL",
                (utc_iso(at), actor_id),
            )

    def withdraw_links_made_by(self, actor_id: int, at: datetime) -> None:
        """The open links a person made end: they would work again were the person an admin again."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE links SET withdrawn_at = ? WHERE made_by = ? AND used_at IS NULL AND withdrawn_at IS NULL",
                (utc_iso(at), actor_id),
            )

    def purge_links(self, before: datetime) -> int:
        """Deletes a batch of the links that expired by `before`; how many."""
        with self._db.transaction() as conn:
            return conn.execute(
                "DELETE FROM links WHERE id IN (SELECT id FROM links WHERE expires_at <= ? LIMIT ?)",
                (utc_iso(before), PURGE_BATCH),
            ).rowcount

    # ---------------- people ----------------

    def add_member(self, name: str, at: datetime) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO actors (name, kind, created_at, access) VALUES (?, 'human', ?, ?)",
                (name, at.isoformat(), Access.MEMBER.value),
            )
        return inserted_id(cur)

    def update_person(
        self, actor_id: int, version: int, name: str, access: Access, disabled_at: datetime | None
    ) -> bool:
        """Moves the person's version on; False, changing nothing, if they are no longer at `version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE actors SET name = ?, access = ?, disabled_at = ?, version = version + 1"
                " WHERE id = ? AND version = ? AND kind = 'human'",
                (name, access.value, disabled_at.isoformat() if disabled_at else None, actor_id, version),
            )
        return cur.rowcount > 0

    def other_active_admins(self, actor_id: int) -> int:
        return scalar_int(
            self._db.query(
                f"SELECT COUNT(*) FROM actors a WHERE a.id <> ? AND a.access = 'admin' AND {_ACTIVE}", (actor_id,)
            )
        )

    def count_actors(self) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM actors"))
