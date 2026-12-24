import builtins
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime
from itertools import accumulate
from typing import Any

from orylunex.contents.models import Content, ContentKind
from orylunex.contents.repository import ContentRepository
from orylunex.core.db import Database
from orylunex.core.placing import default_status, top_position
from orylunex.core.repository import Repository, dt, id_chunks, iso, scalar_int
from orylunex.core.status import UNFINISHED_SQL
from orylunex.schedules.models import Schedule, ScheduleState
from orylunex.tasks.models import ANY_PROJECT, RUN_STATUSES, Priority, ProjectFilter, Task, TaskStatus
from orylunex.tasks.repository import TASK_COLUMNS, WITH_CONTENT, row_to_task

SCHEDULE_COLUMNS = (
    "s.id, s.project_id, s.content_id, s.priority, s.rule, s.state, s.next_run_at, s.version, s.created_at,"
    " s.updated_at, s.deleted_at, c.title, c.description, c.tags"
)
WITH_TEMPLATE = "JOIN contents c ON c.id = s.content_id"


def row_to_schedule(row: sqlite3.Row) -> Schedule:
    return Schedule(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        tags=json.loads(row["tags"]),
        priority=Priority(row["priority"]),
        project_id=row["project_id"],
        rule=json.loads(row["rule"]),
        state=ScheduleState(row["state"]),
        next_run_at=dt(row["next_run_at"]),
        version=row["version"],
        created_at=dt(row["created_at"]),
        updated_at=dt(row["updated_at"]),
        deleted_at=dt(row["deleted_at"]),
        content_id=row["content_id"],
    )


def _template_of(schedule: Schedule, created_at: datetime | None) -> Content:
    return Content(
        id=None,
        kind=ContentKind.TEMPLATE,
        title=schedule.title,
        description=schedule.description,
        tags=list(schedule.tags),
        created_at=created_at,
    )


# Schedules in the trash since a given time.
IN_TRASH = "s.deleted_at IS NOT NULL AND s.deleted_at >= ?"


def _active(project: ProjectFilter, state: ScheduleState | None) -> tuple[str, tuple[object, ...]]:
    clauses: list[str] = ["s.deleted_at IS NULL"]
    params: list[object] = []
    if project is None:
        clauses.append("s.project_id IS NULL")
    elif project is not ANY_PROJECT:
        clauses.append("s.project_id = ?")
        params.append(project)
    if state is not None:
        clauses.append("s.state = ?")
        params.append(state.value)
    return " AND ".join(clauses), tuple(params)


# Of a run `t` of the schedule `s`: the zone its time is shown in, its own once the schedule moved to another.
_RUN_ZONE = "COALESCE(t.due_zone, json_extract(s.rule, '$.timezone'))"


class ScheduleRepository(Repository):
    """Schedules and their template versions. Runs are tasks (see TaskRepository); the statements here
    that touch `tasks` only move runs together with their schedule."""

    def __init__(self, db: Database):
        super().__init__(db)
        self._contents = ContentRepository(db)

    def _select(self, where: str, params: tuple[object, ...] = ()) -> list[Schedule]:
        rows = self._db.query(f"SELECT {SCHEDULE_COLUMNS} FROM schedules s {WITH_TEMPLATE} WHERE {where}", params)
        return [row_to_schedule(r) for r in rows]

    def list(
        self, project: ProjectFilter = ANY_PROJECT, state: ScheduleState | None = None, limit: int | None = None
    ) -> list[Schedule]:
        """Active schedules (not in the trash) of `project` in `state`, in id order; optionally the first `limit`."""
        where, params = _active(project, state)
        return self._select(f"{where} ORDER BY s.id LIMIT ?", (*params, -1 if limit is None else limit))

    def count_active(self, project: ProjectFilter = ANY_PROJECT, state: ScheduleState | None = None) -> int:
        """How many schedules `list` would return without a limit."""
        where, params = _active(project, state)
        return scalar_int(self._db.query(f"SELECT COUNT(*) FROM schedules s WHERE {where}", params))

    def trash(self, since: datetime, limit: int | None = None, offset: int = 0) -> builtins.list[Schedule]:
        """Schedules in the trash since `since`, most recently deleted first; optionally one page."""
        page = (since.isoformat(), -1 if limit is None else limit, offset)  # LIMIT -1: no limit
        return self._select(f"{IN_TRASH} ORDER BY s.deleted_at DESC, s.id DESC LIMIT ? OFFSET ?", page)

    def trash_count(self, since: datetime) -> int:
        return scalar_int(self._db.query(f"SELECT COUNT(*) FROM schedules s WHERE {IN_TRASH}", (since.isoformat(),)))

    def get(self, schedule_id: int) -> Schedule | None:
        found = self._select("s.id = ?", (schedule_id,))
        return found[0] if found else None

    def count(self) -> int:
        """Every schedule, the trash included."""
        return scalar_int(self._db.query("SELECT COUNT(*) FROM schedules"))

    def add(self, schedule: Schedule) -> Schedule:
        """Insert a schedule and its first template version."""
        with self._db.transaction() as conn:
            template = self._contents.add(_template_of(schedule, schedule.created_at))
            cur = conn.execute(
                "INSERT INTO schedules (project_id, content_id, priority, rule, state, next_run_at, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    schedule.project_id,
                    template.id,
                    schedule.priority.value,
                    json.dumps(schedule.rule),
                    schedule.state.value,
                    iso(schedule.next_run_at),
                    iso(schedule.created_at),
                    iso(schedule.updated_at),
                ),
            )
        return replace(schedule, id=cur.lastrowid, content_id=template.id)

    def update(
        self,
        schedule: Schedule,
        expected_version: int,
        template_changed: bool = False,
    ) -> Schedule | None:
        """Write the schedule and bump its version, only if the stored version is still `expected_version`
        (None otherwise). With `template_changed`, its text becomes a new template version. Its open runs are not
        touched: `follow_schedule` moves them."""
        with self._db.transaction() as conn:
            content_id = schedule.content_id
            if template_changed:
                content_id = self._contents.add(_template_of(schedule, schedule.updated_at)).id
            cur = conn.execute(
                "UPDATE schedules SET project_id = ?, content_id = ?, priority = ?, rule = ?, state = ?,"
                " next_run_at = ?, updated_at = ?, deleted_at = ?, version = version + 1"
                " WHERE id = ? AND version = ?",
                (
                    schedule.project_id,
                    content_id,
                    schedule.priority.value,
                    json.dumps(schedule.rule),
                    schedule.state.value,
                    iso(schedule.next_run_at),
                    iso(schedule.updated_at),
                    iso(schedule.deleted_at),
                    schedule.id,
                    expected_version,
                ),
            )
        if not cur.rowcount:
            return None
        return replace(schedule, content_id=content_id, version=expected_version + 1)

    def follow_schedule(self, before: Schedule, saved: Schedule) -> None:
        """Make the open runs follow their schedule, just written as `saved` over `before`, in the same transaction.

        They take its priority when it changed (a run's own priority is kept otherwise), its project when they have
        none (a run never leaves its project), and those that still share the previous template version move to the
        new one (runs edited on their own keep their copy). Each run that changes gets a new version. The previous
        template version is removed when no run uses it any more. When the time zone changed, every run made in the
        old one keeps it, so that its time is still shown on the day it is due."""
        template_changed = saved.content_id != before.content_id
        old_zone = before.rule.get("timezone")
        with self._db.transaction() as conn:
            if old_zone and saved.rule.get("timezone") != old_zone:
                conn.execute(
                    "UPDATE tasks SET due_zone = ? WHERE schedule_id = ? AND due_at IS NOT NULL AND due_zone IS NULL",
                    (old_zone, before.stored_id),
                )
            # `previous` is NULL when the template did not change, and `priority` when the priority did not: no run
            # matches on them. Only a run at Home joins the schedule's project (`joins`).
            joins = "(project_id IS NULL AND :project IS NOT NULL)"
            conn.execute(
                "UPDATE tasks SET content_id = CASE WHEN content_id = :previous THEN :template ELSE content_id END,"
                f" status_id = CASE WHEN {joins} THEN {default_status(':project', 'tasks.status')}"
                " ELSE status_id END,"
                # New to the project: on top of its manual order, the latest run first.
                f" position = CASE WHEN {joins} THEN {top_position(':project')} - run_no"
                " ELSE position END,"
                " priority = COALESCE(:priority, priority),"
                f" project_id = CASE WHEN {joins} THEN :project ELSE project_id END,"
                " updated_at = :now, version = version + 1"
                f" WHERE schedule_id = :schedule AND status IN {UNFINISHED_SQL}"
                f" AND (content_id = :previous OR priority <> :priority OR {joins})",
                {
                    "previous": before.content_id if template_changed else None,
                    "template": saved.content_id,
                    "priority": saved.priority.value if saved.priority != before.priority else None,
                    "project": saved.project_id,
                    "now": iso(saved.updated_at),
                    "schedule": saved.id,
                },
            )
            if template_changed and before.content_id is not None:
                self._contents.remove_unreferenced([before.content_id])

    def open_run_ids(self, schedule_id: int, until: date | None = None) -> builtins.list[int]:
        """The open runs in run order, optionally only those due on or before `until`."""
        rows = self._db.query(
            f"SELECT id FROM tasks WHERE schedule_id = ? AND status IN {UNFINISHED_SQL}"
            + (" AND due <= ?" if until else "")
            + " ORDER BY run_no",
            (schedule_id, until.isoformat()) if until else (schedule_id,),
        )
        return [r["id"] for r in rows]

    def due_ids(self, now: datetime, after_id: int, limit: int) -> builtins.list[int]:
        """Active schedules whose next run is due at `now`, in id order, after `after_id` (for batches)."""
        rows = self._db.query(
            "SELECT id FROM schedules WHERE next_run_at IS NOT NULL AND next_run_at <= ? AND deleted_at IS NULL"
            " AND id > ? ORDER BY id LIMIT ?",
            (now.isoformat(), after_id, limit),
        )
        return [r["id"] for r in rows]

    def last_run(self, schedule_id: int, today: date | None = None) -> tuple[date, datetime | None] | None:
        """Due date and time of the latest run: the latest due date, and on it a date-only run (it takes
        the whole day) before the latest time. With `today`, those of `days_ahead` are left out."""
        rows = self._db.query(
            "SELECT due, due_at FROM tasks WHERE schedule_id = ?"
            + (" AND (due <= ? OR due_at IS NOT NULL)" if today else "")
            + " ORDER BY due DESC, due_at IS NULL DESC, due_at DESC LIMIT 1",
            (schedule_id, today.isoformat()) if today else (schedule_id,),
        )
        return (date.fromisoformat(rows[0]["due"]), dt(rows[0]["due_at"])) if rows else None

    def days_ahead(self, schedule_id: int, today: date) -> set[date]:
        """The days after `today` that have a date-only run, whatever its status: a run counted from the completion of
        the one before is due that long ahead, and stays when the rule becomes a fixed one."""
        rows = self._db.query(
            "SELECT due FROM tasks WHERE schedule_id = ? AND due > ? AND due_at IS NULL",
            (schedule_id, today.isoformat()),
        )
        return {date.fromisoformat(r["due"]) for r in rows}

    def latest_run(self, schedule_id: int) -> tuple[date, datetime | None] | None:
        """Due date of the run made last, and when it was closed (None while it is open)."""
        rows = self._db.query(
            "SELECT due, completed_at FROM tasks WHERE schedule_id = ? ORDER BY run_no DESC LIMIT 1", (schedule_id,)
        )
        return (date.fromisoformat(rows[0]["due"]), dt(rows[0]["completed_at"])) if rows else None

    def mark_missed(self, run_ids: builtins.list[int], now: datetime) -> None:
        """Close open runs as missed (set by the scheduler only; no history event)."""
        if not run_ids:
            return
        with self._db.transaction() as conn:
            conn.executemany(
                "UPDATE tasks SET status = 'missed', status_id = NULL, completed_at = ?, updated_at = ?,"
                f" version = version + 1 WHERE id = ? AND status IN {UNFINISHED_SQL}",
                [(now.isoformat(), now.isoformat(), run_id) for run_id in run_ids],
            )

    def run_timezones(self, task_ids: builtins.list[int]) -> dict[int, str]:
        """{task_id: the time zone its time was set in} for those of `task_ids` that are runs at a time of day: its
        schedule's then."""
        result: dict[int, str] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                f"SELECT t.id, {_RUN_ZONE} FROM tasks t JOIN schedules s ON s.id = t.schedule_id"
                f" WHERE t.id IN ({marks}) AND t.due_at IS NOT NULL",
                chunk,
            )
            result.update({r[0]: r[1] for r in rows if r[1]})
        return result

    def run_count(self, schedule_id: int) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM tasks WHERE schedule_id = ?", (schedule_id,)))

    def last_run_no(self, schedule_id: int) -> int:
        rows = self._db.query("SELECT MAX(run_no) FROM tasks WHERE schedule_id = ?", (schedule_id,))
        return rows[0][0] or 0

    def trash_runs(self, schedule_id: int, deleted_at: datetime | None, now: datetime) -> None:
        """Move the runs of a schedule to the trash with it (`deleted_at` set) or back (None)."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE tasks SET deleted_at = ?, updated_at = ?, version = version + 1 WHERE schedule_id = ?",
                (iso(deleted_at), now.isoformat(), schedule_id),
            )

    def delete(self, schedule_id: int) -> bool:
        """Permanently delete a schedule; its runs and events go by ON DELETE CASCADE, its text with them."""
        with self._db.transaction() as conn:
            released = self._contents_of(conn, "id = ?", (schedule_id,))
            cur = conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
            self._contents.remove_unreferenced(released)
        return cur.rowcount > 0

    @staticmethod
    def _contents_of(conn: sqlite3.Connection, where: str, params: tuple[object, ...]) -> builtins.list[str]:
        """The contents of the schedules matching `where` and of their runs (released when they are deleted)."""
        rows = conn.execute(
            f"SELECT content_id FROM schedules WHERE {where} UNION"
            f" SELECT content_id FROM tasks WHERE schedule_id IN (SELECT id FROM schedules WHERE {where})",
            params + params,
        )
        return [r[0] for r in rows]

    def delete_trashed(self, before: datetime, limit: int, max_runs: int) -> int:
        """Permanently delete the schedules trashed before `before`, with their runs, the oldest ids first; returns how
        many. At most `limit`, and only the first of them when the next would make it more than `max_runs` runs."""
        with self._db.transaction() as conn:
            found = conn.execute(
                "SELECT s.id, (SELECT COUNT(*) FROM tasks t WHERE t.schedule_id = s.id) FROM schedules s"
                " WHERE s.deleted_at IS NOT NULL AND s.deleted_at < ? ORDER BY s.id LIMIT ?",
                (before.isoformat(), limit),
            ).fetchall()
            totals = accumulate(runs for _, runs in found)
            ids = [r[0] for i, (r, total) in enumerate(zip(found, totals, strict=True)) if i == 0 or total <= max_runs]
            for marks, chunk in id_chunks(ids):
                released = self._contents_of(conn, f"id IN ({marks})", tuple(chunk))
                conn.execute(f"DELETE FROM schedules WHERE id IN ({marks})", chunk)
                self._contents.remove_unreferenced(released)
        return len(ids)

    def runs(self, schedule_id: int, open_only: bool = False) -> builtins.list[Task]:
        """The runs of a schedule, active or in the trash, in run order; optionally only the unfinished ones."""
        unfinished = f" AND t.status IN {UNFINISHED_SQL}" if open_only else ""
        rows = self._db.query(
            f"SELECT {TASK_COLUMNS} FROM tasks t {WITH_CONTENT} WHERE t.schedule_id = ?{unfinished} ORDER BY t.run_no",
            (schedule_id,),
        )
        return [row_to_task(r) for r in rows]

    def run_summaries(self, schedule_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
        """Per schedule with runs: `total`, `counts` per status, `streak` (done runs after the last missed or
        skipped one; open runs do not count) and `next_due` (earliest due of an unfinished run), in SQL."""
        result: dict[int, dict[str, Any]] = {}
        for marks, chunk in id_chunks(schedule_ids):
            rows = self._db.query(
                "SELECT t.schedule_id, COUNT(*) AS total,"
                + "".join(f" SUM(t.status = '{s}') AS \"{s}\"," for s in RUN_STATUSES)
                + f" MIN(CASE WHEN t.status IN {UNFINISHED_SQL} THEN t.due END) AS next_due,"
                " SUM(t.status = 'done' AND t.run_no > COALESCE(b.last_break, -1)) AS streak"
                " FROM tasks t LEFT JOIN (SELECT schedule_id, MAX(run_no) AS last_break FROM tasks"
                f"   WHERE schedule_id IN ({marks}) AND status IN ('missed', 'skipped') GROUP BY schedule_id) b"
                " ON b.schedule_id = t.schedule_id"
                f" WHERE t.schedule_id IN ({marks}) GROUP BY t.schedule_id",
                chunk + chunk,
            )
            for r in rows:
                result[r["schedule_id"]] = {
                    "total": r["total"],
                    "counts": {s: r[s] for s in RUN_STATUSES},
                    "streak": r["streak"],
                    "next_due": r["next_due"],
                }
        return result

    @staticmethod
    def _runs_due(schedule_id: int, due_from: date | None, due_to: date | None) -> tuple[str, tuple[object, ...]]:
        condition = "schedule_id = ?"
        params: builtins.list[object] = [schedule_id]
        if due_from is not None:
            condition += " AND due >= ?"
            params.append(due_from.isoformat())
        if due_to is not None:
            condition += " AND due <= ?"
            params.append(due_to.isoformat())
        return condition, tuple(params)

    def run_ref_count(self, schedule_id: int, due_from: date | None = None, due_to: date | None = None) -> int:
        """How many runs `run_refs` would return without a page."""
        condition, params = self._runs_due(schedule_id, due_from, due_to)
        return scalar_int(self._db.query(f"SELECT COUNT(*) FROM tasks WHERE {condition}", params))

    def run_refs(
        self,
        schedule_id: int,
        due_from: date | None = None,
        due_to: date | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> builtins.list[dict[str, Any]]:
        """What the calendar of a schedule shows of each run, newest first, optionally one page: no content is read,
        so not the template text every run would carry."""
        condition, params = self._runs_due(schedule_id, due_from, due_to)
        rows = self._db.query(
            f"SELECT t.id, run_no, due, due_at, status, completed_at, {_RUN_ZONE} AS zone FROM tasks t"
            f" JOIN schedules s ON s.id = t.schedule_id WHERE {condition} ORDER BY run_no DESC LIMIT ? OFFSET ?",
            (*params, -1 if limit is None else limit, offset),
        )
        return [
            {
                "id": r["id"],
                "run_no": r["run_no"],
                "due": date.fromisoformat(r["due"]) if r["due"] else None,
                "due_at": dt(r["due_at"]),
                "timezone": r["zone"] if r["due_at"] else None,
                "status": TaskStatus(r["status"]),
                "completed_at": dt(r["completed_at"]),
            }
            for r in rows
        ]
