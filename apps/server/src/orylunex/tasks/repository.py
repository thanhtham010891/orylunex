import builtins
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, time
from typing import Any

from orylunex.contents.models import Content, ContentKind
from orylunex.contents.repository import ContentRepository
from orylunex.core.db import Database
from orylunex.core.placing import top_position
from orylunex.core.repository import Repository, dt, id_chunks, iso, scalar_int
from orylunex.core.status import NO_PAGE, PAGE_STATUS, UNFINISHED_SQL
from orylunex.tasks.models import (
    ANY_PROJECT,
    Priority,
    ProjectFilter,
    Task,
    TaskFilter,
    TaskStatus,
    TaskType,
    project_condition,
    time_text,
)

# Columns of a task joined with its content. Use with `FROM tasks t JOIN contents c ON c.id = t.content_id`.
TASK_COLUMNS = (
    "t.id, t.type, t.project_id, t.content_id, t.priority, t.status, t.completed_at, t.start_date, t.due,"
    " t.due_at, t.schedule_id, t.run_no, t.version, t.created_at, t.updated_at, t.deleted_at, t.start_time, t.due_time,"
    " t.status_id, t.resume_on, t.resume_status, t.resume_status_id, t.assignee_id,"
    " c.title, c.description, c.tags"
)
WITH_CONTENT = "JOIN contents c ON c.id = t.content_id"


# Default list order: most urgent first. sort=priority: by value, low → high.
_URGENCY = "CASE t.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END"
_PRIORITY_RANK = "CASE t.priority WHEN 'low' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END"

# A task new to a project (or Home) goes on top of its manual order. One parameter: the project.
TOP_POSITION = top_position("?")


def _where(f: TaskFilter) -> tuple[str, list[object]]:
    """The WHERE clause of a filter. Values go in as parameters; statuses, enum values, are written as
    literals so that SQLite can match them against the partial index on unfinished tasks."""
    clauses = ["t.deleted_at IS NULL", f"t.status {NO_PAGE}"]
    params: list[object] = []
    if f.project is not ANY_PROJECT:
        condition, values = project_condition(f.project)
        clauses.append(condition.removeprefix(" AND "))
        params += values
    if f.unfinished:
        clauses.append(f"t.status IN {UNFINISHED_SQL}")
    elif f.status is None:
        if f.schedule_id is None:
            clauses.append(f"(t.type <> 'schedule' OR t.status IN {UNFINISHED_SQL})")
    else:
        clauses.append(f"t.status = '{TaskStatus(f.status).value}'")
    if f.keyword:
        # Folded when written (contents.search_text): no Python runs per task.
        clauses.append("instr(c.search_text, ?) > 0")
        params.append(f.keyword)
    if f.schedule_id is not None:
        clauses.append("t.schedule_id = ?")
        params.append(f.schedule_id)
    if f.types:
        clauses.append(f"t.type IN ({', '.join('?' * len(f.types))})")
        params += [TaskType(t).value for t in f.types]
    if f.priority is not None:
        clauses.append("t.priority = ?")
        params.append(Priority(f.priority).value)
    for tag in f.tags:
        clauses.append("c.id IN (SELECT g.content_id FROM content_tags g WHERE g.tag_key = ?)")
        params.append(tag)
    if f.due_from is not None:
        clauses.append("t.due >= ?")
        params.append(f.due_from.isoformat())
    if f.due_to is not None:
        clauses.append("t.due <= ?")
        params.append(f.due_to.isoformat())
    if f.status_id is not None:
        clauses.append("t.status_id = ?")
        params.append(f.status_id)
    if f.overdue_on is not None:
        clauses.append(f"t.status IN {UNFINISHED_SQL} AND t.due < ?")
        params.append(f.overdue_on.isoformat())
    if f.assignee_id is not None:
        clauses.append("t.assignee_id = ?")
        params.append(f.assignee_id)
    if f.assignee_name is not None:
        clauses.append("t.assignee_id = (SELECT a.id FROM actors a WHERE a.name = ? COLLATE NOCASE)")
        params.append(f.assignee_name)
    if f.unassigned:
        clauses.append("t.assignee_id IS NULL")
    return " AND ".join(clauses), params


def _reads_content(f: TaskFilter) -> bool:
    """Whether the WHERE clause of `f` reads `contents` (the text and the tags of a task live there)."""
    return bool(f.keyword) or bool(f.tags)


def _order_by(sort: str, order: str) -> str:
    """ORDER BY for a sort key; ties are broken by id. Only fixed SQL text, chosen from the key."""
    d = "DESC" if order == "desc" else "ASC"
    if sort == "default":  # unfinished first by urgency, then the others; desc reverses the whole list
        unfinished = f"t.status IN {UNFINISHED_SQL}"
        return f"NOT {unfinished} {d}, CASE WHEN {unfinished} THEN {_URGENCY} END {d}, t.id {d}"
    if sort == "due":  # undated last in both orders, in id order
        return f"t.due IS NULL, t.due {d}, CASE WHEN t.due IS NULL THEN t.id END, t.id {d}"
    column = {
        "created_at": "t.created_at",
        "updated_at": "t.updated_at",
        "completed_at": "t.completed_at",
        "priority": _PRIORITY_RANK,
        "title": "c.title_key",
        "manual": "t.position",
    }[sort]
    return f"{column} {d}, t.id {d}"


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _time(value: str | None) -> time | None:
    return time.fromisoformat(value) if value else None


def row_to_task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        type=TaskType(row["type"]),
        title=row["title"],
        description=row["description"],
        priority=Priority(row["priority"]),
        status=TaskStatus(row["status"]),
        status_id=row["status_id"],
        resume_on=_day(row["resume_on"]),
        resume_status=TaskStatus(row["resume_status"]) if row["resume_status"] else None,
        resume_status_id=row["resume_status_id"],
        assignee_id=row["assignee_id"],
        completed_at=dt(row["completed_at"]),
        due=_day(row["due"]),
        due_at=dt(row["due_at"]),
        start_date=_day(row["start_date"]),
        start_time=_time(row["start_time"]),
        due_time=_time(row["due_time"]),
        tags=json.loads(row["tags"]),
        project_id=row["project_id"],
        schedule_id=row["schedule_id"],
        run_no=row["run_no"],
        content_id=row["content_id"],
        created_at=dt(row["created_at"]),
        updated_at=dt(row["updated_at"]),
        deleted_at=dt(row["deleted_at"]),
        version=row["version"],
    )


def _content_of(task: Task) -> Content:
    return Content(
        id=task.content_id,
        kind=ContentKind.TASK,
        title=task.title,
        description=task.description,
        tags=list(task.tags),
        created_at=task.created_at,
    )


def _row_params(task: Task) -> tuple[object, ...]:
    return (
        task.project_id,
        task.priority.value,
        task.status.value,
        iso(task.completed_at),
        task.start_date.isoformat() if task.start_date else None,
        task.due.isoformat() if task.due else None,
        iso(task.due_at),
        iso(task.updated_at),
        iso(task.deleted_at),
        time_text(task.start_time),
        time_text(task.due_time),
        task.status_id,
        task.resume_on.isoformat() if task.resume_on else None,
        task.resume_status.value if task.resume_status else None,
        task.resume_status_id,
        task.assignee_id,
    )


# Tasks (not runs: they go with their schedule) in the trash since a given time.
IN_TRASH = f"t.deleted_at IS NOT NULL AND t.deleted_at >= ? AND t.type <> 'schedule' AND t.status {NO_PAGE}"


class TaskRepository(Repository):
    """The tasks. No read gives a page of a wiki, which is a row of `tasks` too (wiki/repository.py reads those)."""

    def __init__(self, db: Database):
        super().__init__(db)
        self._contents = ContentRepository(db)

    def _select(self, where: str, params: tuple[object, ...] = ()) -> list[Task]:
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM tasks t {WITH_CONTENT} WHERE t.status {NO_PAGE} AND {where}", params
        )
        return [row_to_task(r) for r in rows]

    def list(self) -> list[Task]:
        """Active tasks (not in the trash), in id order."""
        return self._select("t.deleted_at IS NULL ORDER BY t.id")

    def query(
        self, where: TaskFilter, sort: str = "default", order: str = "asc", limit: int | None = None, offset: int = 0
    ) -> builtins.list[Task]:
        """Active tasks that match `where`, sorted, optionally one page of them. The page is chosen on `tasks`
        alone (with `contents` only when the filter or the sort reads it), and only its rows are joined with
        their content, then sorted again (the order is total: ties are broken by id)."""
        condition, params = _where(where)
        ordering = _order_by(sort, order)
        joined = WITH_CONTENT if _reads_content(where) or sort == "title" else ""
        page = f"SELECT t.id FROM tasks t {joined} WHERE {condition} ORDER BY {ordering} LIMIT ? OFFSET ?"
        return self._select(f"t.id IN ({page}) ORDER BY {ordering}", (*params, -1 if limit is None else limit, offset))

    def count(self, where: TaskFilter) -> int:
        """Number of active tasks that match `where`."""
        condition, params = _where(where)
        joined = WITH_CONTENT if _reads_content(where) else ""
        return scalar_int(self._db.query(f"SELECT COUNT(*) FROM tasks t {joined} WHERE {condition}", tuple(params)))

    def tag_counts(self, limit: int) -> builtins.list[tuple[str, int]]:
        """Each tag of the active tasks with how many have it: most used first, ties in name order."""
        rows = self._db.query(
            "SELECT j.value, COUNT(*) AS n FROM tasks t JOIN contents c ON c.id = t.content_id, json_each(c.tags) j"
            f" WHERE t.deleted_at IS NULL AND t.status {NO_PAGE} GROUP BY j.value ORDER BY n DESC, j.value LIMIT ?",
            (limit,),
        )
        return [(r[0], r[1]) for r in rows]

    def stats(self, project: ProjectFilter, today: date | None) -> dict[str, Any]:
        """Counts of the active tasks (closed runs included) of `project`: per status, per project status (only
        for one project), and overdue (unfinished with a due date before `today`), in three aggregate queries."""
        extra, values = project_condition(project)
        condition, params = f"t.deleted_at IS NULL AND t.status {NO_PAGE}{extra}", list(values)
        per_status = {
            r[0]: r[1]
            for r in self._db.query(
                f"SELECT t.status, COUNT(*) FROM tasks t WHERE {condition} GROUP BY t.status", tuple(params)
            )
        }
        result: dict[str, Any] = {"per_status": per_status}
        if isinstance(project, int):
            rows = self._db.query(
                f"SELECT t.status_id, COUNT(*) FROM tasks t WHERE {condition} AND t.status_id IS NOT NULL"
                " GROUP BY t.status_id",
                tuple(params),
            )
            result["by_status"] = {r[0]: r[1] for r in rows}
        if today is not None:
            rows = self._db.query(
                f"SELECT COUNT(*) FROM tasks t WHERE {condition} AND t.status IN {UNFINISHED_SQL}"
                " AND t.due IS NOT NULL AND t.due < ?",
                (*params, today.isoformat()),
            )
            result["overdue"] = rows[0][0]
        return result

    def get(self, task_id: int) -> Task | None:
        """A task by id, whether active or in the trash."""
        found = self._select("t.id = ?", (task_id,))
        return found[0] if found else None

    def is_page(self, number: int) -> bool:
        """Whether the number is that of an active page of a wiki."""
        return bool(
            self._db.query(
                f"SELECT 1 FROM tasks WHERE id = ? AND status = '{PAGE_STATUS}' AND deleted_at IS NULL", (number,)
            )
        )

    def unfinished_of(self, project_id: int, assignee_id: int) -> builtins.list[int]:
        """The ids of the active unfinished tasks of a project assigned to one actor, in id order."""
        rows = self._db.query(
            "SELECT id FROM tasks WHERE assignee_id = ? AND deleted_at IS NULL AND project_id = ?"
            f" AND status IN {UNFINISHED_SQL} ORDER BY id",
            (assignee_id, project_id),
        )
        return [r[0] for r in rows]

    def many(self, task_ids: Iterable[int]) -> builtins.list[Task]:
        """The active tasks among `task_ids`, in id order."""
        result: builtins.list[Task] = []
        for marks, chunk in id_chunks(task_ids):
            result.extend(self._select(f"t.deleted_at IS NULL AND t.id IN ({marks}) ORDER BY t.id", chunk))
        return result

    def project_ids(self, task_ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: its project id (None: Home)} of the tasks among `task_ids`, active or in the trash."""
        result: dict[int, int | None] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(f"SELECT id, project_id FROM tasks WHERE id IN ({marks}) AND status {NO_PAGE}", chunk)
            result.update({r["id"]: r["project_id"] for r in rows})
        return result

    def active_project_ids(self, task_ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: its project id (None: Home)} of the active tasks among `task_ids`."""
        result: dict[int, int | None] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                f"SELECT id, project_id FROM tasks WHERE id IN ({marks}) AND deleted_at IS NULL AND status {NO_PAGE}",
                chunk,
            )
            result.update({r["id"]: r["project_id"] for r in rows})
        return result

    def trash(self, since: datetime, limit: int | None = None, offset: int = 0) -> builtins.list[Task]:
        """Tasks (not runs) in the trash since `since`, most recently deleted first; optionally one page."""
        page = (since.isoformat(), -1 if limit is None else limit, offset)  # LIMIT -1: no limit
        return self._select(f"{IN_TRASH} ORDER BY t.deleted_at DESC, t.id DESC LIMIT ? OFFSET ?", page)

    def trash_count(self, since: datetime) -> int:
        return scalar_int(self._db.query(f"SELECT COUNT(*) FROM tasks t WHERE {IN_TRASH}", (since.isoformat(),)))

    def add(self, task: Task) -> Task:
        """Insert a task and its own content; the database assigns the id (ids are never reused).
        A task that already has a `content_id` (a run sharing its schedule's template) keeps it."""
        with self._db.transaction() as conn:
            content_id = task.content_id or self._contents.add(_content_of(task)).id
            cur = conn.execute(
                "INSERT INTO tasks (project_id, priority, status, completed_at, start_date, due, due_at,"
                " updated_at, deleted_at, start_time, due_time, status_id, resume_on, resume_status, resume_status_id,"
                " assignee_id, type, content_id, schedule_id, run_no, created_at, position)"
                f" VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {TOP_POSITION})",
                (
                    *_row_params(task),
                    task.type.value,
                    content_id,
                    task.schedule_id,
                    task.run_no,
                    iso(task.created_at),
                    task.project_id,
                ),
            )
        return replace(task, id=cur.lastrowid, content_id=content_id)

    def update(self, task: Task, expected_version: int, content_changed: bool = False) -> bool:
        """Write the task's fields and bump the version, only if the stored version is still
        `expected_version`; with `content_changed`, also rewrite its text. Returns False when another
        write got there first. The type, schedule and run number never change."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE tasks SET position = CASE WHEN project_id IS ? THEN position ELSE {TOP_POSITION} END,"
                " project_id = ?, priority = ?, status = ?, completed_at = ?, start_date = ?,"
                " due = ?, due_at = ?, updated_at = ?, deleted_at = ?, start_time = ?, due_time = ?, status_id = ?,"
                " resume_on = ?, resume_status = ?, resume_status_id = ?, assignee_id = ?, version = version + 1"
                " WHERE id = ? AND version = ?",
                (task.project_id, task.project_id, *_row_params(task), task.id, expected_version),
            )
            if cur.rowcount and content_changed:
                self._write_content(task)
        return cur.rowcount > 0

    def _write_content(self, task: Task) -> None:
        """Rewrite the task's text. A run that still shares its schedule's template gets its own copy
        first (copy-on-write), so the template and the other runs keep theirs."""
        content_id = task.content_id
        stored = self._contents.get(content_id) if content_id is not None else None
        if content_id is not None and stored is not None and stored.kind == ContentKind.TEMPLATE:
            own = self._contents.add(replace(_content_of(task), id=None, created_at=task.updated_at))
            with self._db.transaction() as conn:
                conn.execute("UPDATE tasks SET content_id = ? WHERE id = ?", (own.id, task.id))
                self._contents.remove_unreferenced([content_id])  # an old template version only this run still used
            return
        self._contents.update(_content_of(task))

    def to_resume(self, today: date, after: int = 0, limit: int = -1) -> builtins.list[Task]:
        """Active pending tasks whose resume date has come, in id order: those after the task `after`, at most `limit`
        (-1: all)."""
        return self._select(
            # `resume_on IS NOT NULL` lets SQLite use the partial index idx_tasks_resume instead of reading every task.
            "t.status = 'pending' AND t.resume_on IS NOT NULL AND t.resume_on <= ? AND t.deleted_at IS NULL"
            " AND t.id > ? ORDER BY t.id LIMIT ?",
            (today.isoformat(), after, limit),
        )

    def touch(self, task_id: int, updated_at: datetime) -> None:
        """Update the timestamp only (no version bump), e.g. after a blocker or a file is added."""
        with self._db.transaction() as conn:
            conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (updated_at.isoformat(), task_id))

    def delete(self, task_id: int) -> bool:
        """Permanently delete a task (rows that belong to it go by ON DELETE CASCADE, its text with it)."""
        with self._db.transaction() as conn:
            released = [r[0] for r in conn.execute("SELECT content_id FROM tasks WHERE id = ?", (task_id,))]
            cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._contents.remove_unreferenced(released)
        return cur.rowcount > 0

    def delete_trashed(self, before: datetime, limit: int) -> int:
        """Permanently delete the tasks trashed before `before`, at most `limit`, the oldest ids first; returns how
        many. Runs of a schedule are left out: they are deleted with their schedule."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id, content_id FROM tasks WHERE deleted_at IS NOT NULL AND schedule_id IS NULL"
                f" AND status {NO_PAGE} AND deleted_at < ? ORDER BY id LIMIT ?",
                (before.isoformat(), limit),
            ).fetchall()
            for marks, chunk in id_chunks(r[0] for r in rows):
                conn.execute(f"DELETE FROM tasks WHERE id IN ({marks})", chunk)
            self._contents.remove_unreferenced(r[1] for r in rows)
        return len(rows)
