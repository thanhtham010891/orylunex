from collections.abc import Collection, Iterable, Sequence

from orylunex.core.repository import Repository, id_chunks, scalar_int
from orylunex.tasks.models import Task, projects_in_sql
from orylunex.tasks.repository import TASK_COLUMNS, WITH_CONTENT, row_to_task


class MentionRepository(Repository):
    """Reads `content_mentions` (migration 4), which the contents repository writes with each text."""

    def mentioned(self, task: Task) -> list[Task]:
        """The tasks the description of `task` mentions, trashed ones included, by number; a number that names no
        task (not made yet, or deleted for good) is left out, and so is the task itself."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.id = m.task_id {WITH_CONTENT}"
            " WHERE m.content_id = ? AND t.id <> ? ORDER BY t.id",
            (task.content_id, task.id),
        )
        return [row_to_task(r) for r in rows]

    def named(self, ids: Sequence[int]) -> list[Task]:
        """The tasks of these numbers, trashed ones included, by number; a number that names no task is left out."""
        marks = ",".join("?" * len(ids))
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM tasks t {WITH_CONTENT} WHERE t.id IN ({marks}) ORDER BY t.id", tuple(ids)
        )
        return [row_to_task(r) for r in rows]

    def count_mentioned_in(self, task_id: int) -> int:
        """How many active tasks mention `task_id`."""
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id"
                " WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL",
                (task_id, task_id),
            )
        )

    def mentioned_in(self, task_id: int, limit: int) -> list[Task]:
        """Active tasks whose description mentions `task_id`, the newest first: every run of a schedule whose text
        mentions it, as each run reads that text."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id {WITH_CONTENT}"
            " WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL ORDER BY t.id DESC LIMIT ?",
            (task_id, task_id, limit),
        )
        return [row_to_task(r) for r in rows]

    def mentioned_in_within(self, task_id: int, projects: Collection[int], limit: int) -> list[Task]:
        """As `mentioned_in`, of the tasks of `projects` only."""
        inside, params = projects_in_sql(frozenset(projects), "t.project_id")
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id {WITH_CONTENT}"
            f" WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL AND {inside} ORDER BY t.id DESC LIMIT ?",
            (task_id, task_id, *params, limit),
        )
        return [row_to_task(r) for r in rows]

    def count_mentioned_in_within(self, task_id: int, projects: Collection[int]) -> tuple[int, int]:
        """How many active tasks mention `task_id`: (of `projects`, elsewhere, Home included)."""
        inside, params = projects_in_sql(frozenset(projects), "t.project_id")
        rows = self._db.query(
            f"SELECT COALESCE(SUM(COALESCE({inside}, 0)), 0), COUNT(*) FROM content_mentions m"
            " JOIN tasks t ON t.content_id = m.content_id WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL",
            (*params, task_id, task_id),
        )
        within, total = rows[0][0], rows[0][1]
        return within, total - within

    def mentioned_in_outside(self, task_ids: Iterable[int], projects: Collection[int]) -> dict[int, int]:
        """For those of `task_ids` that have any: how many active tasks not of `projects` (Home included) mention
        each."""
        inside, params = projects_in_sql(frozenset(projects), "t.project_id")
        result: dict[int, int] = {}
        for marks, chunk in id_chunks(task_ids):
            for r in self._db.query(
                "SELECT m.task_id, COUNT(*) FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id"
                f" WHERE m.task_id IN ({marks}) AND t.id <> m.task_id AND t.deleted_at IS NULL"
                f" AND NOT COALESCE({inside}, 0) GROUP BY m.task_id",
                (*chunk, *params),
            ):
                result[r[0]] = r[1]
        return result
