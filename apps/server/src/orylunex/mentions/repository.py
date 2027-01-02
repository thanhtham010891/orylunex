import json
import sqlite3
from collections.abc import Iterable, Sequence

from orylunex.core.repository import Repository, id_chunks, scalar_int
from orylunex.core.status import NO_PAGE, PAGE_STATUS
from orylunex.tasks.models import ProjectsIn, Task, projects_in_sql
from orylunex.tasks.numbers import Numbered
from orylunex.tasks.repository import TASK_COLUMNS, WITH_CONTENT, row_to_task

# The text of the task or the page with a number, and a page as it is named.
_TEXT_OF = "(SELECT h.content_id FROM tasks h WHERE h.id = ?)"
_PAGE = (
    "SELECT t.id, c.title, t.project_id, t.deleted_at IS NOT NULL AS in_trash FROM tasks t"
    " JOIN contents c ON c.id = t.content_id"
)


def _page(row: sqlite3.Row) -> Numbered:
    return Numbered(row["id"], row["title"], row["project_id"], is_page=True, in_trash=bool(row["in_trash"]))


class MentionRepository(Repository):
    """Reads `content_mentions` (migration 4), which the contents repository writes with each text."""

    def mentioned(self, number: int) -> list[Task]:
        """The tasks the text of a task or a page mentions, trashed ones included, by number; a number that names no
        task (not made yet, or deleted for good) is left out, and so is the one that mentions."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.id = m.task_id {WITH_CONTENT}"
            f" WHERE m.content_id = {_TEXT_OF} AND t.id <> ? AND t.status {NO_PAGE} ORDER BY t.id",
            (number, number),
        )
        return [row_to_task(r) for r in rows]

    def pages_mentioned(self, number: int) -> list[Numbered]:
        """As `mentioned`, the pages."""
        rows = self._db.query(
            f"{_PAGE} JOIN content_mentions m ON m.task_id = t.id WHERE m.content_id = {_TEXT_OF} AND t.id <> ?"
            f" AND t.status = '{PAGE_STATUS}' ORDER BY t.id",
            (number, number),
        )
        return [_page(r) for r in rows]

    def pages_mentioned_in(self, number: int, limit: int, projects: Iterable[int] | None = None) -> list[Numbered]:
        """The active pages whose text mentions a task or a page, the newest first; of `projects`, when given."""
        of = "" if projects is None else " AND t.project_id IN (SELECT value FROM json_each(?))"
        rows = self._db.query(
            f"{_PAGE} JOIN content_mentions m ON m.content_id = t.content_id WHERE m.task_id = ? AND t.id <> ?"
            f" AND t.status = '{PAGE_STATUS}' AND t.deleted_at IS NULL{of} ORDER BY t.id DESC LIMIT ?",
            (number, number, *([] if projects is None else [json.dumps(list(projects))]), limit),
        )
        return [_page(r) for r in rows]

    def named(self, ids: Sequence[int]) -> list[Task]:
        """The tasks of these numbers, trashed ones included, by number; a number that names no task is left out."""
        marks = ",".join("?" * len(ids))
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM tasks t {WITH_CONTENT} WHERE t.id IN ({marks}) AND t.status {NO_PAGE}"
            " ORDER BY t.id",
            tuple(ids),
        )
        return [row_to_task(r) for r in rows]

    def count_mentioned_in(self, task_id: int) -> int:
        """How many active tasks mention `task_id`."""
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id"
                f" WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL AND t.status {NO_PAGE}",
                (task_id, task_id),
            )
        )

    def mentioned_in(self, task_id: int, limit: int) -> list[Task]:
        """Active tasks whose description mentions `task_id`, the newest first: every run of a schedule whose text
        mentions it, as each run reads that text."""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id {WITH_CONTENT}"
            f" WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL AND t.status {NO_PAGE}"
            " ORDER BY t.id DESC LIMIT ?",
            (task_id, task_id, limit),
        )
        return [row_to_task(r) for r in rows]

    def mentioned_in_within(self, task_id: int, projects: ProjectsIn, limit: int) -> list[Task]:
        """As `mentioned_in`, of the tasks of `projects` only."""
        inside, params = projects_in_sql(projects, "t")
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id {WITH_CONTENT}"
            f" WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL AND t.status {NO_PAGE} AND {inside}"
            " ORDER BY t.id DESC LIMIT ?",
            (task_id, task_id, *params, limit),
        )
        return [row_to_task(r) for r in rows]

    def count_mentioned_in_within(self, task_id: int, projects: ProjectsIn) -> tuple[int, int]:
        """How many active tasks mention `task_id`: (of `projects`, elsewhere, Home included)."""
        inside, params = projects_in_sql(projects, "t")
        rows = self._db.query(
            f"SELECT COALESCE(SUM(COALESCE({inside}, 0)), 0), COUNT(*) FROM content_mentions m"
            " JOIN tasks t ON t.content_id = m.content_id WHERE m.task_id = ? AND t.id <> ? AND t.deleted_at IS NULL"
            f" AND t.status {NO_PAGE}",
            (*params, task_id, task_id),
        )
        within, total = rows[0][0], rows[0][1]
        return within, total - within

    def mentioned_in_outside(self, task_ids: Iterable[int], projects: ProjectsIn) -> dict[int, int]:
        """For those of `task_ids` that have any: how many active tasks not of `projects` (Home included) mention
        each."""
        inside, params = projects_in_sql(projects, "t")
        result: dict[int, int] = {}
        for marks, chunk in id_chunks(task_ids):
            for r in self._db.query(
                "SELECT m.task_id, COUNT(*) FROM content_mentions m JOIN tasks t ON t.content_id = m.content_id"
                f" WHERE m.task_id IN ({marks}) AND t.id <> m.task_id AND t.deleted_at IS NULL AND t.status {NO_PAGE}"
                f" AND NOT COALESCE({inside}, 0) GROUP BY m.task_id",
                (*chunk, *params),
            ):
                result[r[0]] = r[1]
        return result
