import builtins
import sqlite3

from orylunex.core.repository import Repository, dt_required, inserted_id
from orylunex.reports.models import Report

COLUMNS = "r.id, r.project_id, r.title, r.body, r.created_at, a.id AS author_id, a.name AS author_name, a.kind"


def row_to_report(row: sqlite3.Row) -> Report:
    author = {"id": row["author_id"], "name": row["author_name"], "kind": row["kind"]} if row["author_id"] else None
    return Report(
        id=row["id"],
        project_id=row["project_id"],
        author=author,
        title=row["title"],
        body=row["body"],
        created_at=dt_required(row["created_at"]),
    )


class ReportRepository(Repository):
    def add(self, project_id: int, author_id: int | None, title: str, body: str, created_at: str) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO project_reports (project_id, author_id, title, body, created_at) VALUES (?, ?, ?, ?, ?)",
                (project_id, author_id, title, body, created_at),
            )
            return inserted_id(cur)

    def get(self, report_id: int) -> Report | None:
        rows = self._db.query(
            f"SELECT {COLUMNS} FROM project_reports r LEFT JOIN actors a ON a.id = r.author_id WHERE r.id = ?",
            (report_id,),
        )
        return row_to_report(rows[0]) if rows else None

    def list(self, project_id: int, limit: int, offset: int) -> builtins.list[Report]:
        """The reports of a project, the newest first."""
        rows = self._db.query(
            f"SELECT {COLUMNS} FROM project_reports r LEFT JOIN actors a ON a.id = r.author_id"
            " WHERE r.project_id = ? ORDER BY r.id DESC LIMIT ? OFFSET ?",
            (project_id, limit, offset),
        )
        return [row_to_report(r) for r in rows]

    def count(self, project_id: int, since: str | None = None) -> int:
        """How many reports the project has, posted at or after `since` (an ISO instant) if given."""
        rows = self._db.query(
            "SELECT COUNT(*) FROM project_reports WHERE project_id = ? AND created_at >= ?",
            (project_id, since or ""),
        )
        return int(rows[0][0])
