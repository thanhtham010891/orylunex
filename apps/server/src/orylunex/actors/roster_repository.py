"""The SQL of a project's teammates: who they are, what the project allows, and their changes."""

import json
from dataclasses import dataclass
from datetime import datetime

from orylunex.actors.models import Role
from orylunex.core.repository import Repository, inserted_id


@dataclass(frozen=True)
class Teammate:
    id: int
    name: str
    specialty: str | None
    about: str
    model: str | None
    made_by_project: int | None


@dataclass(frozen=True)
class TeamLimits:
    """What an admin allows a project's PM: teammates at once, their models; and how many were ever made there."""

    code: str
    teammates: int
    models: tuple[str, ...]
    made: int


class RosterRepository(Repository):
    def limits(self, project_id: int) -> TeamLimits | None:
        rows = self._db.query(
            "SELECT code, max_teammates, team_models, teammates_made FROM projects WHERE id = ?", (project_id,)
        )
        if not rows:
            return None
        r = rows[0]
        return TeamLimits(r["code"] or "", r["max_teammates"], tuple(json.loads(r["team_models"])), r["teammates_made"])

    def teammates(self, project_id: int) -> list[Teammate]:
        """In the order they joined."""
        rows = self._db.query(
            "SELECT a.id, a.name, m.specialty, m.about, m.model, a.made_by_project"
            " FROM actor_projects m JOIN actors a ON a.id = m.actor_id"
            " WHERE m.project_id = ? AND m.role = ? ORDER BY a.id",
            (project_id, Role.TEAMMATE.value),
        )
        return [Teammate(*r) for r in rows]

    def is_mentioned(self, actor_id: int) -> bool:
        """Whether a comment names the actor by its id, which would show no name without it."""
        return bool(self._db.query("SELECT 1 FROM actor_mentions WHERE actor_id = ? LIMIT 1", (actor_id,)))

    def add(
        self,
        project_id: int,
        name: str,
        public_id: str,
        at: datetime,
        *,
        specialty: str | None,
        about: str,
        model: str,
    ) -> int:
        """A new agent without a token, made for this project."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO actors (name, kind, created_at, public_id, made_by_project) VALUES (?, 'agent', ?, ?, ?)",
                (name, at.isoformat(), public_id, project_id),
            )
            actor_id = inserted_id(cur)
            conn.execute(
                "INSERT INTO actor_projects (actor_id, project_id, role, specialty, about, model)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (actor_id, project_id, Role.TEAMMATE.value, specialty, about, model),
            )
            conn.execute("UPDATE projects SET teammates_made = teammates_made + 1 WHERE id = ?", (project_id,))
        return actor_id

    def change(self, project_id: int, actor_id: int, *, specialty: str | None, about: str, model: str) -> None:
        """What a teammate is; its actor's version moves on, so that an edit of the agent as it was is refused."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE actor_projects SET specialty = ?, about = ?, model = ? WHERE actor_id = ? AND project_id = ?",
                (specialty, about, model, actor_id, project_id),
            )
            conn.execute("UPDATE actors SET version = version + 1 WHERE id = ?", (actor_id,))

    def end(self, project_id: int, actor_id: int) -> None:
        """Ends a membership, with its seen mark."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM actor_projects WHERE actor_id = ? AND project_id = ?", (actor_id, project_id))
            conn.execute("DELETE FROM agent_seen WHERE actor_id = ? AND project_id = ?", (actor_id, project_id))
            conn.execute("UPDATE actors SET version = version + 1 WHERE id = ?", (actor_id,))
