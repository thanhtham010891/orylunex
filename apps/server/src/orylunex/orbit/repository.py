import json
from collections.abc import Mapping
from datetime import datetime
from sqlite3 import Row
from typing import Any

from orylunex.core.acting import EventActor
from orylunex.core.repository import Repository, dt, iso
from orylunex.orbit.models import Orbit, OrbitConfiguration, OrbitQuestion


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


_QUESTION = (
    "SELECT q.id, q.project_id, q.key, q.title, q.tasks, q.waits, q.state, q.asked_at, q.closed_at,"
    " a.id AS actor_id, a.name, a.kind FROM orbit_questions q LEFT JOIN actors a ON a.id = q.closed_by"
)


def _question(r: Row) -> OrbitQuestion:
    asked, closed = datetime.fromisoformat(r["asked_at"]), dt(r["closed_at"])
    of, tasks = (r["id"], r["project_id"], r["key"], r["title"]), json.loads(r["tasks"])
    return OrbitQuestion(*of, tasks, bool(r["waits"]), r["state"], asked, closed, _by(r))


class OrbitQuestionRepository(Repository):
    """What a question shows (`about`) can be long: it is read for one alone, and goes once that is closed."""

    def unsettled(self, project_id: int) -> list[OrbitQuestion]:
        """The open ones, and those whose answer the team did not take yet, the oldest first."""
        rows = self._db.query(f"{_QUESTION} WHERE q.project_id = ? AND q.settled = 0 ORDER BY q.id", (project_id,))
        return [_question(r) for r in rows]

    def open(self, project_id: int | None) -> list[OrbitQuestion]:
        """Those of a project, or of every one."""
        where = "q.settled = 0 AND q.state = 'open' AND (? IS NULL OR q.project_id = ?)"
        return [_question(r) for r in self._db.query(f"{_QUESTION} WHERE {where} ORDER BY q.id", (project_id,) * 2)]

    def count_open(self, project_id: int) -> int:
        sql = "SELECT COUNT(*) FROM orbit_questions WHERE settled = 0 AND state = 'open' AND project_id = ?"
        return int(self._db.query(sql, (project_id,))[0][0])

    def open_by_project(self) -> dict[int, int]:
        rows = self._db.query(
            "SELECT project_id, COUNT(*) FROM orbit_questions WHERE settled = 0 AND state = 'open' GROUP BY project_id"
        )
        return {row[0]: row[1] for row in rows}

    def get(self, question_id: int) -> OrbitQuestion | None:
        return next((_question(r) for r in self._db.query(f"{_QUESTION} WHERE q.id = ?", (question_id,))), None)

    def about(self, question_id: int) -> dict[str, Any]:
        rows = self._db.query("SELECT about FROM orbit_questions WHERE id = ?", (question_id,))
        found: dict[str, Any] = json.loads(rows[0][0]) if rows else {}
        return found

    def add(
        self,
        project_id: int,
        key: str,
        title: str,
        about: Mapping[str, Any],
        tasks: list[int],
        waits: bool,
        at: datetime,
    ) -> None:
        """Once more for the same key: what it says now, in the same row."""
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO orbit_questions (project_id, key, title, about, tasks, waits, asked_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (project_id, key) WHERE settled = 0 DO UPDATE SET"
                " title = excluded.title, about = excluded.about, tasks = excluded.tasks, waits = excluded.waits",
                (project_id, key, title, json.dumps(about), json.dumps(tasks), waits, iso(at)),
            )

    def note_tasks(self, project_id: int, key: str, tasks: list[int]) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE orbit_questions SET tasks = ? WHERE project_id = ? AND key = ? AND settled = 0",
                (json.dumps(tasks), project_id, key),
            )

    def answer(self, question_id: int, state: str, by: int | None, at: datetime) -> bool:
        """Whether it was open."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE orbit_questions SET state = ?, about = '{}', closed_at = ?, closed_by = ?"
                " WHERE id = ? AND state = 'open'",
                (state, iso(at), by, question_id),
            )
        return cur.rowcount > 0

    def settle(self, project_id: int, key: str, state: str, at: datetime) -> None:
        """The team is done with it. `state`: what becomes of one that is still open."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE orbit_questions SET settled = 1, about = '{}', closed_at = coalesce(closed_at, ?),"
                " state = CASE state WHEN 'open' THEN ? ELSE state END"
                " WHERE project_id = ? AND key = ? AND settled = 0",
                (iso(at), state, project_id, key),
            )
