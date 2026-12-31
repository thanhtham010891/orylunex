from datetime import datetime

from orylunex.core.repository import Repository, dt, iso
from orylunex.orbit.models import OrbitConfiguration


class OrbitRepository(Repository):
    def configuration(self, project_id: int) -> OrbitConfiguration:
        rows = self._db.query(
            "SELECT c.text, c.version, c.updated_at, a.id AS actor_id, a.name, a.kind"
            " FROM orbit_configurations c LEFT JOIN actors a ON a.id = c.updated_by WHERE c.project_id = ?",
            (project_id,),
        )
        if not rows:
            return OrbitConfiguration(project_id)
        row = rows[0]
        by = None if row["actor_id"] is None else {"id": row["actor_id"], "name": row["name"], "kind": row["kind"]}
        return OrbitConfiguration(project_id, row["text"], row["version"], dt(row["updated_at"]), by)

    def save(self, project_id: int, text: str, expected_version: int, by: int | None, at: datetime) -> bool:
        """Stores the text as the version after `expected_version` (0: there was none), if that is still the last."""
        with self._db.transaction() as conn:
            if expected_version == 0:
                cur = conn.execute(
                    "INSERT INTO orbit_configurations (project_id, text, updated_at, updated_by) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT DO NOTHING",
                    (project_id, text, iso(at), by),
                )
            else:
                cur = conn.execute(
                    "UPDATE orbit_configurations SET text = ?, updated_at = ?, updated_by = ?, version = version + 1"
                    " WHERE project_id = ? AND version = ?",
                    (text, iso(at), by, project_id, expected_version),
                )
        return cur.rowcount > 0
