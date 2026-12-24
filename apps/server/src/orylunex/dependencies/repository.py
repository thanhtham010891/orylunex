from collections.abc import Collection, Iterable
from datetime import datetime

from orylunex.core.repository import Repository, id_chunks, scalar_int
from orylunex.core.status import UNFINISHED_SQL
from orylunex.tasks.models import Task, projects_in_sql
from orylunex.tasks.repository import TASK_COLUMNS, WITH_CONTENT, row_to_task


class DependencyRepository(Repository):
    """ "Task A is blocked by task B" edges. Edges to trashed tasks are kept (they count again after
    a restore) and removed with the task when it is purged (ON DELETE CASCADE)."""

    def add(self, task_id: int, blocked_by_id: int, created_at: datetime) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO task_dependencies (task_id, blocked_by_id, created_at) VALUES (?, ?, ?)",
                (task_id, blocked_by_id, created_at.isoformat()),
            )

    def delete(self, task_id: int, blocked_by_id: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM task_dependencies WHERE task_id = ? AND blocked_by_id = ?", (task_id, blocked_by_id)
            )
        return cur.rowcount > 0

    def exists(self, task_id: int, blocked_by_id: int) -> bool:
        return bool(
            self._db.query(
                "SELECT 1 FROM task_dependencies WHERE task_id = ? AND blocked_by_id = ?", (task_id, blocked_by_id)
            )
        )

    def count_blockers(self, task_id: int, projects: frozenset[int] | None = None) -> int:
        """How many tasks block `task_id`, those in the trash included. With `projects`: those of `projects`, and the
        active ones of other projects, left out those in the trash elsewhere, which an agent of `projects` cannot
        know of."""
        if projects is None:
            return scalar_int(self._db.query("SELECT COUNT(*) FROM task_dependencies WHERE task_id = ?", (task_id,)))
        inside, params = projects_in_sql(projects, "b.project_id")
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM task_dependencies d JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE d.task_id = ? AND (b.deleted_at IS NULL OR COALESCE({inside}, 0))",
                (task_id, *params),
            )
        )

    def blockers(self, task_id: int) -> list[Task]:
        """Active tasks that block `task_id`."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM task_dependencies d JOIN tasks t ON t.id = d.blocked_by_id {WITH_CONTENT}"
            " WHERE d.task_id = ? AND t.deleted_at IS NULL ORDER BY d.created_at, t.id",
            (task_id,),
        )
        return [row_to_task(r) for r in rows]

    def dependents(self, task_id: int) -> list[Task]:
        """Active tasks blocked by `task_id`, all of them (moving the tasks that follow it walks every one)."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM task_dependencies d JOIN tasks t ON t.id = d.task_id {WITH_CONTENT}"
            " WHERE d.blocked_by_id = ? AND t.deleted_at IS NULL ORDER BY d.created_at, t.id",
            (task_id,),
        )
        return [row_to_task(r) for r in rows]

    def count_dependents(self, task_id: int) -> int:
        """How many active tasks `task_id` blocks."""
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM task_dependencies d JOIN tasks t ON t.id = d.task_id"
                " WHERE d.blocked_by_id = ? AND t.deleted_at IS NULL",
                (task_id,),
            )
        )

    def newest_dependents(self, task_id: int, limit: int) -> list[Task]:
        """The `limit` active tasks most recently made blocked by `task_id`, newest first: what a page lists."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM task_dependencies d JOIN tasks t ON t.id = d.task_id {WITH_CONTENT}"
            " WHERE d.blocked_by_id = ? AND t.deleted_at IS NULL ORDER BY d.created_at DESC, t.id DESC LIMIT ?",
            (task_id, limit),
        )
        return [row_to_task(r) for r in rows]

    def reaches(self, start_id: int, target_id: int) -> bool:
        """True if `target_id` is `start_id` or one of its blockers, directly or transitively
        (trashed tasks included, since they can be restored)."""
        rows = self._db.query(
            "WITH RECURSIVE chain(id) AS ("
            "  SELECT ? UNION"
            "  SELECT d.blocked_by_id FROM task_dependencies d JOIN chain c ON d.task_id = c.id"
            ") SELECT 1 FROM chain WHERE id = ? LIMIT 1",
            (start_id, target_id),
        )
        return bool(rows)

    def reaches_within(self, start_id: int, target_id: int, projects: Collection[int]) -> bool:
        """As `reaches`, walking only the tasks of `projects` (trashed ones included)."""
        inside, params = projects_in_sql(frozenset(projects), "b.project_id")
        rows = self._db.query(
            "WITH RECURSIVE chain(id) AS ("
            "  SELECT ? UNION"
            "  SELECT d.blocked_by_id FROM task_dependencies d JOIN chain c ON d.task_id = c.id"
            f"  JOIN tasks b ON b.id = d.blocked_by_id WHERE {inside}"
            ") SELECT 1 FROM chain WHERE id = ? LIMIT 1",
            (start_id, *params, target_id),
        )
        return bool(rows)

    def newest_dependents_within(self, task_id: int, projects: Collection[int], limit: int) -> list[Task]:
        """As `newest_dependents`, of the tasks of `projects` only."""
        inside, params = projects_in_sql(frozenset(projects), "t.project_id")
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM task_dependencies d JOIN tasks t ON t.id = d.task_id {WITH_CONTENT}"
            f" WHERE d.blocked_by_id = ? AND t.deleted_at IS NULL AND {inside}"
            " ORDER BY d.created_at DESC, t.id DESC LIMIT ?",
            (task_id, *params, limit),
        )
        return [row_to_task(r) for r in rows]

    def count_dependents_within(self, task_id: int, projects: Collection[int]) -> tuple[int, int]:
        """How many active tasks `task_id` blocks: (in `projects`, elsewhere, Home included)."""
        inside, params = projects_in_sql(frozenset(projects), "t.project_id")
        rows = self._db.query(
            f"SELECT COALESCE(SUM(COALESCE({inside}, 0)), 0), COUNT(*) FROM task_dependencies d"
            " JOIN tasks t ON t.id = d.task_id WHERE d.blocked_by_id = ? AND t.deleted_at IS NULL",
            (*params, task_id),
        )
        within, total = rows[0][0], rows[0][1]
        return within, total - within

    def outside_counts(
        self, task_ids: Iterable[int], projects: Collection[int]
    ) -> tuple[dict[int, int], dict[int, int]]:
        """For those of `task_ids` that have any: how many active tasks not of `projects` (Home included) block each,
        and how many each blocks."""
        inside_b, params_b = projects_in_sql(frozenset(projects), "b.project_id")
        inside_t, params_t = projects_in_sql(frozenset(projects), "t.project_id")
        blocked_by: dict[int, int] = {}
        blocks: dict[int, int] = {}
        for marks, chunk in id_chunks(task_ids):
            for r in self._db.query(
                "SELECT d.task_id, COUNT(*) FROM task_dependencies d JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE d.task_id IN ({marks}) AND b.deleted_at IS NULL AND NOT COALESCE({inside_b}, 0)"
                " GROUP BY d.task_id",
                (*chunk, *params_b),
            ):
                blocked_by[r[0]] = r[1]
            for r in self._db.query(
                "SELECT d.blocked_by_id, COUNT(*) FROM task_dependencies d JOIN tasks t ON t.id = d.task_id"
                f" WHERE d.blocked_by_id IN ({marks}) AND t.deleted_at IS NULL AND NOT COALESCE({inside_t}, 0)"
                " GROUP BY d.blocked_by_id",
                (*chunk, *params_t),
            ):
                blocks[r[0]] = r[1]
        return blocked_by, blocks

    def active_edges(self) -> list[tuple[int, int]]:
        """(task_id, blocked_by_id) pairs where both tasks are active, in order."""
        rows = self._db.query(
            "SELECT d.task_id, d.blocked_by_id FROM task_dependencies d"
            " JOIN tasks t ON t.id = d.task_id JOIN tasks b ON b.id = d.blocked_by_id"
            " WHERE t.deleted_at IS NULL AND b.deleted_at IS NULL ORDER BY d.task_id, d.blocked_by_id"
        )
        return [(r[0], r[1]) for r in rows]

    def active_edges_of(self, task_ids: Iterable[int]) -> list[tuple[int, int]]:
        """(task_id, blocked_by_id) pairs of the tasks among `task_ids`, where both tasks are active, in order."""
        result: list[tuple[int, int]] = []
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                "SELECT d.task_id, d.blocked_by_id FROM task_dependencies d"
                " JOIN tasks t ON t.id = d.task_id JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE d.task_id IN ({marks}) AND t.deleted_at IS NULL AND b.deleted_at IS NULL",
                chunk,
            )
            result.extend((r[0], r[1]) for r in rows)
        return sorted(result)

    def blocker_counts(self, task_ids: Iterable[int]) -> dict[int, dict[str, int]]:
        """{task_id: {"total": active blockers, "open": active blockers still open}}, for those of `task_ids`
        with at least one active blocker."""
        result: dict[int, dict[str, int]] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                f"SELECT d.task_id, COUNT(*) AS total, SUM(b.status IN {UNFINISHED_SQL}) AS open"
                " FROM task_dependencies d JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE d.task_id IN ({marks}) AND b.deleted_at IS NULL GROUP BY d.task_id",
                chunk,
            )
            result.update({r["task_id"]: {"total": r["total"], "open": r["open"]} for r in rows})
        return result
