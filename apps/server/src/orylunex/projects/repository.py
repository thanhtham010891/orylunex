import builtins
import sqlite3
from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import datetime

from orylunex.core.placing import default_status, top_position
from orylunex.core.repository import Repository, dt, id_chunks, inserted_id, iso, not_among
from orylunex.core.status import CATEGORIES, NO_PAGE, UNFINISHED_SQL
from orylunex.core.text import name_key
from orylunex.projects.models import DEFAULT_STATUSES, Project, ProjectStatus

PROJECT_COLUMNS = (
    "id, name, description, color, created_at, updated_at, version, code, description_updated_at, agents_paused_at"
)


STATUS_COLUMNS = "id, project_id, name, color, category, position"
# Display order of statuses: by category in workflow order, then position.
_STATUS_ORDER = (
    "CASE category " + " ".join(f"WHEN '{c}' THEN {i}" for i, c in enumerate(CATEGORIES)) + " END, position, id"
)


def _row_to_status(row: sqlite3.Row) -> ProjectStatus:
    return ProjectStatus(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        color=row["color"],
        category=row["category"],
        position=row["position"],
    )


def _row_to_project(row: sqlite3.Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        color=row["color"],
        created_at=dt(row["created_at"]),
        updated_at=dt(row["updated_at"]),
        version=row["version"],
        code=row["code"] or "",
        description_updated_at=dt(row["description_updated_at"]),
        agents_paused_at=dt(row["agents_paused_at"]),
    )


class ProjectRepository(Repository):
    def list(self) -> list[Project]:
        rows = self._db.query(f"SELECT {PROJECT_COLUMNS} FROM projects ORDER BY name COLLATE NOCASE, id")
        return [_row_to_project(r) for r in rows]

    def many(self, project_ids: Iterable[int]) -> builtins.list[Project]:
        result: builtins.list[Project] = []
        for marks, chunk in id_chunks(project_ids):
            rows = self._db.query(f"SELECT {PROJECT_COLUMNS} FROM projects WHERE id IN ({marks})", chunk)
            result.extend(_row_to_project(r) for r in rows)
        return result

    def get(self, project_id: int) -> Project | None:
        rows = self._db.query(f"SELECT {PROJECT_COLUMNS} FROM projects WHERE id = ?", (project_id,))
        return _row_to_project(rows[0]) if rows else None

    def find_by_name(self, name: str, except_id: int | None = None) -> Project | None:
        """A project whose name looks the same (core.text.name_key), other than `except_id`. NOCASE, which the unique
        index uses, only knows the case of ASCII letters (Đ and đ differ for it) and compares the characters as
        they are written."""
        rows = self._db.query(
            f"SELECT {PROJECT_COLUMNS} FROM projects WHERE name_key(name) = ? AND id IS NOT ? ORDER BY id LIMIT 1",
            (name_key(name), except_id),
        )
        return _row_to_project(rows[0]) if rows else None

    def find_by_code(self, code: str, except_id: int | None = None) -> Project | None:
        """The project of this code, in any case, other than `except_id`."""
        rows = self._db.query(
            f"SELECT {PROJECT_COLUMNS} FROM projects WHERE code = ? COLLATE NOCASE AND id IS NOT ? LIMIT 1",
            (code, except_id),
        )
        return _row_to_project(rows[0]) if rows else None

    def task_counts(
        self, project_id: int | None = None, *, among: Collection[int] | None = None, hidden: Collection[int] = ()
    ) -> dict[int, dict[str, int]]:
        """{project_id: {"task_count": n, "unfinished_count": m}} for every project, only `project_id`, or only the
        projects `among` (active tasks only), without the tasks `hidden`."""
        where = ""
        params: tuple[int, ...] = ()
        shown, left_out = not_among(hidden, "t.id")
        if project_id is not None:
            where, params = " WHERE p.id = ?", (project_id,)
        elif among is not None:
            where, params = f" WHERE p.id IN ({','.join('?' * len(among))})", tuple(among)
        rows = self._db.query(
            "SELECT p.id, COUNT(t.id) AS task_count,"
            f" COALESCE(SUM(t.status IN {UNFINISHED_SQL}), 0) AS unfinished_count"
            f" FROM projects p LEFT JOIN tasks t ON t.project_id = p.id AND t.deleted_at IS NULL"
            f" AND t.status {NO_PAGE}{shown}"
            f"{where} GROUP BY p.id",
            (*left_out, *params),
        )
        return {r["id"]: {"task_count": r["task_count"], "unfinished_count": r["unfinished_count"]} for r in rows}

    def active_task_ids(self, project_id: int, runs: bool = True) -> builtins.list[int]:
        """Active tasks of the project; without `runs`, the runs of schedules are left out."""
        rows = self._db.query(
            f"SELECT id FROM tasks WHERE project_id = ? AND deleted_at IS NULL AND status {NO_PAGE}"
            f"{'' if runs else ' AND schedule_id IS NULL'} ORDER BY id",
            (project_id,),
        )
        return [r["id"] for r in rows]

    def active_schedule_ids(self, project_id: int) -> builtins.list[int]:
        rows = self._db.query(
            "SELECT id FROM schedules WHERE project_id = ? AND deleted_at IS NULL ORDER BY id", (project_id,)
        )
        return [r["id"] for r in rows]

    def add(self, project: Project) -> Project:
        """Insert a project with the org's default statuses, or the built-in ones if
        the org has none."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO projects (name, description, color, created_at, updated_at, code, description_updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    project.name,
                    project.description,
                    project.color,
                    iso(project.created_at),
                    iso(project.updated_at),
                    project.code,
                    iso(project.description_updated_at),
                ),
            )
            copied = conn.execute(
                "INSERT INTO project_statuses (project_id, name, color, category, position)"
                " SELECT ?, name, color, category, position FROM org_default_statuses ORDER BY id",
                (cur.lastrowid,),
            )
            if copied.rowcount <= 0:
                conn.executemany(
                    "INSERT INTO project_statuses (project_id, name, color, category, position) VALUES (?, ?, ?, ?, 0)",
                    [(cur.lastrowid, *default) for default in DEFAULT_STATUSES],
                )
        return replace(project, id=cur.lastrowid)

    # ---------------- statuses ----------------

    def statuses(self, project_id: int | None = None) -> builtins.list[ProjectStatus]:
        """Statuses of one project (or of all, by project), in display order."""
        where, params = ("WHERE project_id = ?", (project_id,)) if project_id is not None else ("", ())
        rows = self._db.query(
            f"SELECT {STATUS_COLUMNS} FROM project_statuses {where} ORDER BY project_id, {_STATUS_ORDER}", params
        )
        return [_row_to_status(r) for r in rows]

    def status_projects(self, status_ids: Iterable[int]) -> dict[int, int]:
        """{status id: its project's id} of those of `status_ids` that exist."""
        result: dict[int, int] = {}
        for marks, chunk in id_chunks(status_ids):
            rows = self._db.query(f"SELECT id, project_id FROM project_statuses WHERE id IN ({marks})", chunk)
            result.update({r["id"]: r["project_id"] for r in rows})
        return result

    def status_categories(self, status_ids: Iterable[int]) -> dict[int, str]:
        """{status id: its category} of those of `status_ids` that exist."""
        result: dict[int, str] = {}
        for marks, chunk in id_chunks(status_ids):
            rows = self._db.query(f"SELECT id, category FROM project_statuses WHERE id IN ({marks})", chunk)
            result.update({r["id"]: r["category"] for r in rows})
        return result

    def statuses_of(self, project_ids: Iterable[int]) -> builtins.list[ProjectStatus]:
        result: builtins.list[ProjectStatus] = []
        for marks, chunk in id_chunks(project_ids):
            rows = self._db.query(
                f"SELECT {STATUS_COLUMNS} FROM project_statuses WHERE project_id IN ({marks})"
                f" ORDER BY project_id, {_STATUS_ORDER}",
                chunk,
            )
            result.extend(_row_to_status(r) for r in rows)
        return result

    def status(self, status_id: int) -> ProjectStatus | None:
        rows = self._db.query(f"SELECT {STATUS_COLUMNS} FROM project_statuses WHERE id = ?", (status_id,))
        return _row_to_status(rows[0]) if rows else None

    def default_status_id(self, project_id: int, category: str) -> int | None:
        """The first status of `category` in the project (None if the category is not one of the project's)."""
        rows = self._db.query(f"SELECT {default_status('?', '?')}", (project_id, category))
        found: int | None = rows[0][0]
        return found

    def status_usage(self, project_id: int) -> dict[int, int]:
        """{status_id: number of tasks in it}, tasks in the trash included, for the statuses that have any."""
        rows = self._db.query(
            "SELECT t.status_id, COUNT(*) AS n FROM tasks t JOIN project_statuses s ON s.id = t.status_id"
            " WHERE s.project_id = ? GROUP BY t.status_id",
            (project_id,),
        )
        return {r["status_id"]: r["n"] for r in rows}

    def task_ids_in_status(self, status_id: int) -> builtins.list[int]:
        rows = self._db.query("SELECT id FROM tasks WHERE status_id = ? ORDER BY id", (status_id,))
        return [r["id"] for r in rows]

    def replace_statuses(
        self,
        project: Project,
        expected_version: int,
        statuses: builtins.list[ProjectStatus],
        moves: dict[int, int],
    ) -> dict[int, int] | None:
        """Write the project's whole list of statuses and bump the project's version, only if it is still
        `expected_version` (None otherwise). Statuses without an id are added; `moves` maps each removed status
        to the index, in `statuses`, of the one that takes its tasks (tasks get a new version). Returns the id of
        each new or kept status by its index."""
        stamp = iso(project.updated_at)
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE projects SET updated_at = ?, version = version + 1 WHERE id = ? AND version = ?",
                (stamp, project.id, expected_version),
            )
            if not cur.rowcount:
                return None
            # Names are unique per project: every status of the project is first parked on a name no user can
            # type in this step (its id), so statuses can swap names and new ones can take a removed one's name.
            conn.execute("UPDATE project_statuses SET name = char(1) || '#' || id WHERE project_id = ?", (project.id,))
            ids: dict[int, int] = {}
            for index, s in enumerate(statuses):
                if s.id is None:
                    ids[index] = inserted_id(
                        conn.execute(
                            "INSERT INTO project_statuses (project_id, name, color, category, position)"
                            " VALUES (?, char(1) || '+' || ?, ?, ?, ?)",
                            (project.id, index, s.color, s.category, s.position),
                        )
                    )
                else:
                    ids[index] = s.id
            for removed, target in moves.items():
                conn.execute(
                    "UPDATE tasks SET status_id = ?, updated_at = ?, version = version + 1 WHERE status_id = ?",
                    (ids[target], stamp, removed),
                )
                conn.execute("DELETE FROM project_statuses WHERE id = ?", (removed,))
            conn.executemany(
                "UPDATE project_statuses SET name = ?, color = ?, position = ? WHERE id = ?",
                [(s.name, s.color, s.position, ids[i]) for i, s in enumerate(statuses)],
            )
        return ids

    def update(self, project: Project, expected_version: int) -> bool:
        """Write and bump the version, only if the stored version is still `expected_version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE projects SET name = ?, description = ?, color = ?, code = ?, updated_at = ?,"
                " description_updated_at = ?, version = version + 1 WHERE id = ? AND version = ?",
                (
                    project.name,
                    project.description,
                    project.color,
                    project.code,
                    iso(project.updated_at),
                    iso(project.description_updated_at),
                    project.id,
                    expected_version,
                ),
            )
        return cur.rowcount > 0

    def set_paused(self, project_id: int, expected_version: int, at: datetime | None, now: datetime) -> bool:
        """Pauses the project's agents since `at` (None: resumes them), if it is still at `expected_version`."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE projects SET agents_paused_at = ?, updated_at = ?, version = version + 1"
                " WHERE id = ? AND version = ?",
                (iso(at), iso(now), project_id, expected_version),
            )
        return cur.rowcount > 0

    def delete(self, project_id: int, now: datetime) -> bool:
        """Delete a project, whose pages are in the trash already. Its active tasks and schedules move to the trash and
        get a new version; they lose the project and their project status (ON DELETE SET NULL). A schedule goes to the
        trash with all its runs; a run never goes alone."""
        stamp = now.isoformat()
        with self._db.transaction() as conn:
            schedules = "SELECT id FROM schedules WHERE project_id = ? AND deleted_at IS NULL"
            conn.execute(
                "UPDATE tasks SET deleted_at = ?, updated_at = ?, version = version + 1"
                f" WHERE schedule_id IN ({schedules}) AND deleted_at IS NULL",
                (stamp, stamp, project_id),
            )
            conn.execute(
                "UPDATE schedules SET deleted_at = :now, next_run_at = NULL, updated_at = :now, version = version + 1"
                " WHERE project_id = :project AND deleted_at IS NULL",
                {"now": stamp, "project": project_id},
            )
            conn.execute(
                "UPDATE tasks SET deleted_at = CASE WHEN schedule_id IS NULL THEN ? ELSE deleted_at END,"
                " updated_at = ?, version = version + 1 WHERE project_id = ? AND deleted_at IS NULL"
                f" AND status {NO_PAGE}",
                (stamp, stamp, project_id),
            )
            # Its questions that waited for an agent (its PM) wait for the people, for good: the tasks leave it.
            conn.execute(
                "UPDATE questions SET escalated_at = ? WHERE answer IS NULL AND escalated_at IS NULL"
                " AND recipient_id IS NOT NULL AND task_id IN (SELECT id FROM tasks WHERE project_id = ?)",
                (stamp, project_id),
            )
            # Every task of the project (the trash too) loses its project status first: the foreign keys would
            # clear project_id and status_id one after the other, and a status without a project is refused.
            # They keep their manual order, above the tasks of Home they land in when restored.
            conn.execute(
                "UPDATE tasks SET status_id = NULL, position = position"
                f" + {top_position('NULL')}"
                " - (SELECT MAX(o.position) FROM tasks o WHERE o.project_id = :project)"
                f" WHERE project_id = :project AND status {NO_PAGE}",
                {"project": project_id},
            )
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        return cur.rowcount > 0
