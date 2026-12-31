import json
from collections.abc import Mapping
from datetime import datetime
from sqlite3 import Row
from typing import Any

from orylunex.core.acting import EventActor
from orylunex.core.repository import Repository, dt, iso
from orylunex.orbit.models import Orbit, OrbitConfiguration


def _by(row: Row) -> EventActor | None:
    return None if row["actor_id"] is None else {"id": row["actor_id"], "name": row["name"], "kind": row["kind"]}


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
        by = _by(row)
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

    # ---------------- on or off ----------------

    def orbits(self, project_id: int | None = None) -> list[Orbit]:
        """That of a project, or every one that was started once."""
        rows = self._db.query(
            "SELECT o.*, a.id AS actor_id, a.name, a.kind FROM orbits o LEFT JOIN actors a ON a.id = o.changed_by"
            " WHERE ? IS NULL OR o.project_id = ? ORDER BY o.project_id",
            (project_id, project_id),
        )
        return [
            Orbit(
                r["project_id"],
                r["copy"],
                bool(r["wanted"]),
                r["text"],
                r["version"],
                r["reason"],
                json.loads(r["about"]),
                dt(r["changed_at"]),
                _by(r),
            )
            for r in rows
        ]

    def switch_on(self, stored: OrbitConfiguration, copy: str, by: int | None, at: datetime) -> None:
        """`copy`: the name of the copy, for a project that has none yet."""
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO orbits (project_id, copy, wanted, text, version, changed_at, changed_by)"
                " VALUES (?, ?, 1, ?, ?, ?, ?) ON CONFLICT (project_id) DO UPDATE SET wanted = 1,"
                " text = excluded.text, version = excluded.version, reason = '', about = '{}',"
                " changed_at = excluded.changed_at, changed_by = excluded.changed_by",
                (stored.project_id, copy, stored.text, stored.version, iso(at), by),
            )

    def switch_off(self, project_id: int, reason: str, about: Mapping[str, Any], by: int | None, at: datetime) -> bool:
        """Whether it was on."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE orbits SET wanted = 0, reason = ?, about = ?, changed_at = ?, changed_by = ?"
                " WHERE project_id = ? AND wanted = 1",
                (reason, json.dumps(about, ensure_ascii=False), iso(at), by, project_id),
            )
        return cur.rowcount > 0
