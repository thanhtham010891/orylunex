import builtins
import sqlite3
from collections.abc import Iterable
from datetime import datetime

from orylunex.actors.models import Access, Actor, ActorKind, Role
from orylunex.core.acting import FIRST_ADMIN
from orylunex.core.repository import Repository, dt, dt_required, id_chunks, inserted_id
from orylunex.core.status import UNFINISHED_SQL

COLUMNS = "id, name, kind, created_at, public_id, disabled_at, version, token_generation, access, made_by_project"


def row_to_actor(row: sqlite3.Row) -> Actor:
    return Actor(
        id=row["id"],
        name=row["name"],
        kind=ActorKind(row["kind"]),
        created_at=dt_required(row["created_at"]),
        public_id=row["public_id"],
        disabled_at=dt(row["disabled_at"]),
        version=row["version"],
        token_generation=row["token_generation"],
        access=Access(row["access"]) if row["access"] else None,
        made_by_project=row["made_by_project"],
    )


class ActorRepository(Repository):
    def get(self, actor_id: int) -> Actor | None:
        return self._one(f"SELECT {COLUMNS} FROM actors WHERE id = ?", (actor_id,))

    def by_name(self, name: str) -> Actor | None:
        """The actor of this name, in any case."""
        return self._one(f"SELECT {COLUMNS} FROM actors WHERE name = ? COLLATE NOCASE", (name,))

    def first_admin_id(self) -> int | None:
        """The person made by migration 5: what was recorded without an author, before people signed in, is theirs."""
        found: int | None = self._db.query(f"SELECT {FIRST_ADMIN}")[0][0]
        return found

    def many(self, ids: Iterable[int]) -> builtins.list[Actor]:
        found: list[Actor] = []
        for marks, chunk in id_chunks(ids):
            found += [
                row_to_actor(r) for r in self._db.query(f"SELECT {COLUMNS} FROM actors WHERE id IN ({marks})", chunk)
            ]
        return self._with_projects(found)

    def list(self) -> builtins.list[Actor]:
        """The people first, then the agents by name."""
        rows = self._db.query(f"SELECT {COLUMNS} FROM actors ORDER BY kind = 'agent', name COLLATE NOCASE")
        return self._with_projects([row_to_actor(r) for r in rows])

    def by_public_id(self, public_id: str) -> Actor | None:
        return self._one(f"SELECT {COLUMNS} FROM actors WHERE public_id = ?", (public_id,))

    def _one(self, sql: str, params: tuple[object, ...]) -> Actor | None:
        rows = self._db.query(sql, params)
        return self._with_projects([row_to_actor(rows[0])])[0] if rows else None

    def _with_projects(self, actors: builtins.list[Actor]) -> builtins.list[Actor]:
        """The actors, each with its roles in projects, and its specialty, what it is for and its model there."""
        by_id = {a.id: a for a in actors if a.kind == ActorKind.AGENT}
        for marks, chunk in id_chunks(by_id):
            for r in self._db.query(
                "SELECT actor_id, project_id, role, specialty, about, model FROM actor_projects"
                f" WHERE actor_id IN ({marks})"
                " ORDER BY actor_id, project_id",
                chunk,
            ):
                actor, project_id = by_id[r["actor_id"]], r["project_id"]
                actor.projects[project_id] = r["role"]
                if r["specialty"] is not None:
                    actor.specialties[project_id] = r["specialty"]
                if r["about"]:
                    actor.abouts[project_id] = r["about"]
                if r["model"] is not None:
                    actor.models[project_id] = r["model"]
        return actors

    def memberships(self, actor_id: int) -> builtins.list[tuple[int, str, str]]:
        """(project id, role, project code) of each project the actor is a member of, by project id. A project
        without a code (only in a database made by hand) is left out."""
        rows = self._db.query(
            "SELECT m.project_id, m.role, p.code FROM actor_projects m JOIN projects p ON p.id = m.project_id"
            " WHERE m.actor_id = ? AND p.code IS NOT NULL ORDER BY m.project_id",
            (actor_id,),
        )
        return [(r["project_id"], r["role"], r["code"]) for r in rows]

    def pms_of(self, project_ids: Iterable[int]) -> dict[int, tuple[int, str, str]]:
        """{project id: (actor id, name, project code)} of the PM of each of these projects that has one, disabled or
        not."""
        found: dict[int, tuple[int, str, str]] = {}
        for marks, chunk in id_chunks(project_ids):
            for r in self._db.query(
                "SELECT m.project_id, a.id, a.name, p.code FROM actor_projects m JOIN actors a ON a.id = m.actor_id"
                f" JOIN projects p ON p.id = m.project_id WHERE m.role = 'pm' AND m.project_id IN ({marks})",
                chunk,
            ):
                found[r[0]] = (r[1], r[2], r[3] or "")
        return found

    def project_states(self, project_ids: Iterable[int]) -> dict[int, tuple[int | None, bool]]:
        """{project id: (its active PM's actor id or None, whether its agents are paused)} of these projects, read
        now: a disabled PM is none."""
        found: dict[int, tuple[int | None, bool]] = {}
        for marks, chunk in id_chunks(project_ids):
            for r in self._db.query(
                "SELECT p.id, p.agents_paused_at IS NOT NULL AS paused,"
                " (SELECT m.actor_id FROM actor_projects m JOIN actors a ON a.id = m.actor_id"
                "  WHERE m.project_id = p.id AND m.role = 'pm' AND a.disabled_at IS NULL) AS pm"
                f" FROM projects p WHERE p.id IN ({marks})",
                chunk,
            ):
                found[r["id"]] = (r["pm"], bool(r["paused"]))
        return found

    def unfinished_tasks(self, project_id: int) -> dict[int, int]:
        """{actor id: how many unfinished tasks of the project are assigned to it}."""
        rows = self._db.query(
            "SELECT assignee_id, COUNT(*) AS tasks FROM tasks WHERE project_id = ? AND assignee_id IS NOT NULL"
            f" AND deleted_at IS NULL AND status IN {UNFINISHED_SQL} GROUP BY assignee_id",
            (project_id,),
        )
        return {r["assignee_id"]: r["tasks"] for r in rows}

    def escalate_questions_to(self, actor_id: int, project_ids: Iterable[int] | None, at: datetime) -> None:
        """The waiting questions sent to the agent (about the tasks of `project_ids`; None: of every project) wait
        for the people from now on, for good: its tenure as their PM ended."""
        where = "recipient_id = ? AND answer IS NULL AND escalated_at IS NULL"
        with self._db.transaction() as conn:
            if project_ids is None:
                conn.execute(f"UPDATE questions SET escalated_at = ? WHERE {where}", (at.isoformat(), actor_id))
                return
            for marks, chunk in id_chunks(project_ids):
                conn.execute(
                    f"UPDATE questions SET escalated_at = ? WHERE {where}"
                    f" AND task_id IN (SELECT id FROM tasks WHERE project_id IN ({marks}))",
                    (at.isoformat(), actor_id, *chunk),
                )

    def token_hash(self, actor_id: int) -> str | None:
        rows = self._db.query("SELECT token_hash FROM actors WHERE id = ?", (actor_id,))
        return rows[0]["token_hash"] if rows else None

    def add_agent(
        self,
        name: str,
        projects: dict[int, str],
        public_id: str,
        token_hash: str,
        created_at: datetime,
        specialties: dict[int, str] | None = None,
    ) -> Actor:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO actors (name, kind, created_at, public_id, token_hash) VALUES (?, 'agent', ?, ?, ?)",
                (name, created_at.isoformat(), public_id, token_hash),
            )
            actor_id = inserted_id(cur)
            _put_projects(conn, actor_id, projects, specialties or {})
        return Actor(
            id=actor_id,
            name=name,
            kind=ActorKind.AGENT,
            created_at=created_at,
            public_id=public_id,
            projects=dict(projects),
            specialties=dict(specialties or {}),
        )

    def set_access(
        self, actor_id: int, version: int, projects: dict[int, str], specialties: dict[int, str] | None = None
    ) -> bool:
        """The agent's memberships (project id -> role, and its specialty in some), replacing the ones before; False,
        changing nothing, if the agent is no longer at `version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE actors SET version = version + 1 WHERE id = ? AND version = ?", (actor_id, version)
            )
            if cur.rowcount == 0:
                return False
            marks = ", ".join("?" * len(projects))
            conn.execute(
                f"DELETE FROM actor_projects WHERE actor_id = ? AND project_id NOT IN ({marks})", (actor_id, *projects)
            )
            _put_projects(conn, actor_id, projects, specialties or {})
            # The seen marks of the projects it left, or only views now; a role changed
            # otherwise keeps its mark.
            kept = sorted(p for p, role in projects.items() if role != Role.VIEWER.value)
            conn.execute(
                f"DELETE FROM agent_seen WHERE actor_id = ? AND project_id NOT IN ({', '.join('?' * len(kept))})",
                (actor_id, *kept),
            )
        return True

    def set_token_hash(self, actor_id: int, version: int, token_hash: str) -> bool:
        """A new token, of the next generation."""
        with self._db.transaction() as conn:
            _end_sessions(conn, actor_id)
            return _next_version(
                conn, actor_id, version, "token_hash = ?, token_generation = token_generation + 1", token_hash
            )

    def set_disabled(self, actor_id: int, version: int, at: datetime | None) -> bool:
        with self._db.transaction() as conn:
            _end_sessions(conn, actor_id)
            return _next_version(conn, actor_id, version, "disabled_at = ?", at.isoformat() if at else None)

    def has_traces(self, actor_id: int) -> bool:
        """Whether anything names the actor: an event it made, a task assigned to it (in the trash too), a question
        it asked, a report or a proposal it made."""
        rows = self._db.query(
            "SELECT EXISTS (SELECT 1 FROM events WHERE actor_id = ?)"
            " OR EXISTS (SELECT 1 FROM tasks WHERE assignee_id = ?)"
            " OR EXISTS (SELECT 1 FROM questions WHERE asked_by = ? OR recipient_id = ? OR answered_by = ?)"
            " OR EXISTS (SELECT 1 FROM project_reports WHERE author_id = ?)"
            " OR EXISTS (SELECT 1 FROM proposals WHERE proposer_id = ?) AS used",
            (actor_id,) * 7,
        )
        return bool(rows[0]["used"])

    def remove(self, actor_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM actors WHERE id = ?", (actor_id,))


def _next_version(conn: sqlite3.Connection, actor_id: int, version: int, assignment: str, value: object) -> bool:
    """Sets one column of the actor (`assignment`, e.g. "token_hash = ?") and moves its version on, if it is at
    `version`."""
    cur = conn.execute(
        f"UPDATE actors SET {assignment}, version = version + 1 WHERE id = ? AND version = ?",
        (value, actor_id, version),
    )
    return cur.rowcount > 0


def _end_sessions(conn: sqlite3.Connection, actor_id: int) -> None:
    """Ends its sessions and those it opened, for good: they cannot be renewed once it is enabled again."""
    conn.execute("DELETE FROM session_tokens WHERE actor_id = ? OR opened_by = ?", (actor_id, actor_id))


def _put_projects(
    conn: sqlite3.Connection, actor_id: int, projects: dict[int, str], specialties: dict[int, str]
) -> None:
    """The memberships, new or changed: what a teammate is for and its model stay."""
    conn.executemany(
        "INSERT INTO actor_projects (actor_id, project_id, role, specialty) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (actor_id, project_id) DO UPDATE SET role = excluded.role, specialty = excluded.specialty",
        [(actor_id, project_id, role, specialties.get(project_id)) for project_id, role in projects.items()],
    )
