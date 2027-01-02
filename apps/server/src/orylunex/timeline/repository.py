"""What a plan reads of the tasks, and the baseline of each project: the start and due dates of its tasks when it
was saved."""

import builtins
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from orylunex.core.repository import Repository, id_chunks
from orylunex.core.status import NO_PAGE, UNFINISHED_SQL
from orylunex.tasks.models import (
    ANY_PROJECT,
    PlanTask,
    Priority,
    ProjectFilter,
    ProjectsIn,
    Task,
    TaskStatus,
    TaskType,
    projects_in_sql,
)
from orylunex.tasks.repository import TASK_COLUMNS, WITH_CONTENT, row_to_task
from orylunex.tasks.whose import an_agents


@dataclass(frozen=True)
class Baseline:
    project_id: int
    saved_at: datetime
    tasks: dict[int, tuple[date | None, date]]  # task id -> (start date, due date)


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _time(value: str | None) -> time | None:
    return time.fromisoformat(value) if value else None


class PlanRepository(Repository):
    """The tasks of a plan, with only the columns a timeline reads."""

    def plan(self, project: ProjectFilter, done_since: tuple[date, str] | None = None) -> builtins.list[PlanTask]:
        """The tasks a plan of `project` shows: active, without the runs that are closed (they belong to their
        schedule's history), in id order. With `done_since` (a day, and the instant it begins), finished tasks are kept
        only if due that day or later, or, without a due date, finished since that instant."""
        condition = f"t.deleted_at IS NULL AND (t.type <> 'schedule' OR t.status IN {UNFINISHED_SQL})"
        params: builtins.list[object] = []
        if done_since is not None:
            condition += f" AND (t.status IN {UNFINISHED_SQL} OR t.due >= ? OR (t.due IS NULL AND t.completed_at >= ?))"
            params += [done_since[0].isoformat(), done_since[1]]
        if project is None:
            condition += " AND t.project_id IS NULL"
        elif project is not ANY_PROJECT:
            condition += " AND t.project_id = ?"
            params.append(project)
        return self._plan_rows(condition, tuple(params))

    def plan_of(self, task_ids: Iterable[int]) -> builtins.list[PlanTask]:
        """These tasks, if active, in the form a plan reads (closed runs included), in id order."""
        result: builtins.list[PlanTask] = []
        for marks, chunk in id_chunks(task_ids):
            result.extend(self._plan_rows(f"t.deleted_at IS NULL AND t.id IN ({marks})", chunk))
        return sorted(result, key=lambda t: t.id)

    def _plan_rows(self, condition: str, params: tuple[Any, ...]) -> builtins.list[PlanTask]:
        rows = self._db.query(
            "SELECT t.id, c.title, t.type, t.status, t.status_id, t.priority, t.project_id, t.start_date,"
            f" t.start_time, t.due, t.due_time FROM tasks t {WITH_CONTENT} WHERE t.status {NO_PAGE} AND {condition}"
            " ORDER BY t.id",
            params,
        )
        return [
            PlanTask(
                id=r["id"],
                title=r["title"],
                type=TaskType(r["type"]),
                status=TaskStatus(r["status"]),
                status_id=r["status_id"],
                priority=Priority(r["priority"]),
                project_id=r["project_id"],
                start_date=_day(r["start_date"]),
                start_time=_time(r["start_time"]),
                due=_day(r["due"]),
                due_time=_time(r["due_time"]),
            )
            for r in rows
        ]


class FollowerRepository(Repository):
    """The tasks that wait for a task, directly or through others: two queries, however long the chains."""

    @staticmethod
    def _walk(moves: str) -> str:
        """The tasks that wait for one, each with whether it `moves`: what waits for one that does not stays too."""
        return (
            "WITH RECURSIVE follower (id, moves) AS ("
            " SELECT ?, 1 UNION"
            f" SELECT d.task_id, {moves} FROM follower f JOIN task_dependencies d ON d.blocked_by_id = f.id"
            f" JOIN tasks t ON t.id = d.task_id WHERE f.moves AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL}"
        )

    def followers(
        self, task_id: int, limit: int, *, of_agents: bool = False
    ) -> builtins.list[tuple[int, Task, bool]] | None:
        """The links that lead from `task_id` to the unfinished active tasks waiting for it, directly or through
        other such tasks, as (blocker id, task, whether it moves) by link date then task id; None if more than `limit`
        tasks wait. `of_agents`: a task of a person does not move, nor what waits for it."""
        with self.snapshot():
            # the task itself, its followers, and one more to know there are too many
            found = self._db.query(
                f"{self._walk(an_agents('t') if of_agents else '1')} LIMIT ?) SELECT id, moves FROM follower",
                (task_id, limit + 2),
            )
            if len(found) > limit + 1:
                return None
            moves = {r[0]: bool(r[1]) for r in found}
            links: builtins.list[tuple[int, Task, bool]] = []
            for marks, chunk in id_chunks(i for i, going in moves.items() if going):
                rows = self._db.query(
                    f"SELECT d.blocked_by_id, {TASK_COLUMNS} FROM task_dependencies d JOIN tasks t ON t.id = d.task_id"
                    f" {WITH_CONTENT} WHERE d.blocked_by_id IN ({marks}) AND t.deleted_at IS NULL"
                    f" AND t.status IN {UNFINISHED_SQL} ORDER BY d.created_at, t.id",
                    chunk,
                )
                links += [(r["blocked_by_id"], task, moves[task.stored_id]) for r in rows for task in [row_to_task(r)]]
        return links

    def followers_elsewhere(self, task_id: int, projects: ProjectsIn) -> int:
        """How many of the unfinished active tasks of agents that wait for `task_id`, directly or not, are not in
        `projects` (Home included), with a date to move or not: the walk goes through them to the tasks behind.
        Walks them all: no limit hides one."""
        inside, params = projects_in_sql(projects, "t")
        rows = self._db.query(
            f"{self._walk(an_agents('t'))}) SELECT COUNT(*) FROM follower f JOIN tasks t ON t.id = f.id"
            f" WHERE f.moves AND f.id <> ? AND NOT COALESCE({inside}, 0)",
            (task_id, task_id, *params),
        )
        return int(rows[0][0])


class BaselineRepository(Repository):
    def project_exists(self, project_id: int) -> bool:
        return bool(self._db.query("SELECT 1 FROM projects WHERE id = ?", (project_id,)))

    def get(self, project_id: int) -> Baseline | None:
        rows = self._db.query("SELECT saved_at, tasks FROM baselines WHERE project_id = ?", (project_id,))
        if not rows:
            return None
        tasks = {
            int(key): (_day(start), date.fromisoformat(due)) for key, (start, due) in json.loads(rows[0][1]).items()
        }
        return Baseline(project_id, datetime.fromisoformat(rows[0][0]), tasks)

    def save(self, baseline: Baseline) -> None:
        """Saves the baseline of its project, in place of the one before."""
        tasks = {
            str(task_id): [start.isoformat() if start else None, due.isoformat()]
            for task_id, (start, due) in baseline.tasks.items()
        }
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO baselines (project_id, saved_at, tasks) VALUES (?, ?, ?)"
                " ON CONFLICT (project_id) DO UPDATE SET saved_at = excluded.saved_at, tasks = excluded.tasks",
                (baseline.project_id, baseline.saved_at.isoformat(), json.dumps(tasks)),
            )

    def delete(self, project_id: int) -> bool:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM baselines WHERE project_id = ?", (project_id,)).rowcount > 0
