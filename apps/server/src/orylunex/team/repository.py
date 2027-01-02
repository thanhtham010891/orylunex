import builtins
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from orylunex.core.acting import FIRST_ADMIN
from orylunex.core.repository import Repository, dt, id_chunks, not_among, utc_iso
from orylunex.core.status import NO_PAGE, UNFINISHED_SQL
from orylunex.core.waiting import owner_condition, pm_condition
from orylunex.history.models import TaskEvent
from orylunex.history.repository import EVENT_COLUMNS, JOIN_ACTOR, NOT_OF_A_PAGE, task_event
from orylunex.tasks.models import ANY_PROJECT, ProjectFilter, ProjectsIn, project_condition, projects_in_sql
from orylunex.tasks.whose import put_aside
from orylunex.team.models import Presence, TaskRef

# What wakes an agent: each an EXISTS over the events above the mark of a member project
# (`m`: project_id, event_id, role), made by someone else (`?`: the agent), of a task now in that project and active.
# CROSS JOIN: SQLite then starts from the marks, goes to their tasks and looks up the events of each above the mark;
# left to choose, it reads every event of the org.
_OF_EVENTS = (
    "SELECT 1 FROM m CROSS JOIN events e ON e.id > m.event_id JOIN tasks t ON t.id = e.task_id"
    " WHERE e.actor_id IS NOT ?"
)
_ACTIVE = " AND t.project_id = m.project_id AND t.deleted_at IS NULL"
_UNFINISHED = f" AND t.status IN {UNFINISHED_SQL}"
_QUESTION = "SELECT 1 FROM questions q WHERE q.id = json_extract(e.changes, '$.question_id')"


def can_act() -> str:
    """` AND …`: a task `t` its assignee can act on: active, open or in progress, not a milestone, with no unfinished
    blocker (in any project) and no question of the assignee still waiting. The one rule of `has_work`, of the
    Activity page's warning and of what a runner may start (team/ready.py)."""
    return (
        " AND t.deleted_at IS NULL AND t.status IN ('open', 'in_progress') AND t.type <> 'milestone'"
        " AND NOT EXISTS (SELECT 1 FROM task_dependencies d JOIN tasks b ON b.id = d.blocked_by_id"
        f" WHERE d.task_id = t.id AND b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL})"
        " AND NOT EXISTS (SELECT 1 FROM questions q"
        " WHERE q.task_id = t.id AND q.asked_by = t.assignee_id AND q.answer IS NULL)"
    )


def _reasons(
    me: int, before: str, hidden: frozenset[int], named: frozenset[int]
) -> list[tuple[str, str, tuple[object, ...]]]:
    """(reason, condition after _OF_EVENTS, its parameters), in the order they are told."""
    waits, waits_params = pm_condition(before, me)
    seen, unseen = not_among(hidden, "t.id")
    but, but_named = not_among(named, "t.id")
    return [
        (
            "assigned",
            f"{_ACTIVE}{_UNFINISHED} AND t.assignee_id = ? AND (e.type = 'created' OR (e.type = 'updated'"
            " AND (json_extract(e.changes, '$.assignee.to.id') = ? OR json_extract(e.changes, '$.project.to.id')"
            " = m.project_id)))",
            (me, me),
        ),
        (
            "answered",
            f"{_ACTIVE} AND e.type = 'answered' AND EXISTS ({_QUESTION} AND q.asked_by = ?){seen}",
            (me, *unseen),
        ),
        (
            "mentioned",
            f"{_ACTIVE} AND e.type = 'commented'"
            " AND EXISTS (SELECT 1 FROM actor_mentions am WHERE am.event_id = e.id AND am.actor_id = ?)"
            f"{seen}",
            (me, *unseen),
        ),
        (
            "question",
            f" AND m.role = 'pm'{_ACTIVE} AND e.type = 'asked' AND EXISTS ({_QUESTION}{waits}){seen}",
            (*waits_params, *unseen),
        ),
        (
            # In the trash too: the project as a whole is the PM's. A task never leaves its project. Not a comment: one
            # that calls the PM is `mentioned`, any other is not for it. Nor a task a person put aside, finished or
            # not, unless the Brief names it. Nor a page of the wiki.
            "project",
            " AND m.role = 'pm' AND t.project_id = m.project_id AND e.type <> 'commented'"
            f" AND t.status {NO_PAGE} AND NOT ({put_aside('t')}{but})",
            but_named,
        ),
    ]


def _last_event(project: ProjectFilter) -> tuple[str, tuple[object, ...]]:
    """The newest event of a task (of `project`) made by an actor; for the first admin, also one recorded without an
    author before people signed in. Each half walks the index of its actor (migration 8). Home's tasks are its active
    ones: those of a deleted project are in the trash without a project. Its parameters come twice, once for each
    half."""
    params: tuple[object, ...] = ()
    if project is ANY_PROJECT:
        of_task = f"e.task_id IS NOT NULL AND {NOT_OF_A_PAGE}"
    else:
        condition, params = project_condition(project)
        if project is None:
            condition += " AND t.deleted_at IS NULL"
        of_task = f"e.task_id IN (SELECT t.id FROM tasks t WHERE t.status {NO_PAGE}{condition})"
    sql = (
        f"NULLIF(MAX(COALESCE((SELECT e.id FROM events e WHERE e.actor_id = a.id AND {of_task}"
        f" ORDER BY e.id DESC LIMIT 1), 0), CASE WHEN a.id = {FIRST_ADMIN}"
        f" THEN COALESCE((SELECT e.id FROM events e WHERE e.actor_id IS NULL AND e.via IS NULL AND {of_task}"
        " ORDER BY e.id DESC LIMIT 1), 0) ELSE 0 END), 0)"
    )
    return sql, params * 2


class TeamRepository(Repository):
    """Counts over the tasks, questions and events of every actor at once: one query each, whatever the team's size.
    Each counts those of one project, or of Home (None), when `project` says so."""

    def work(self, done_since: str, project: ProjectFilter = ANY_PROJECT) -> dict[int, tuple[int, int, int]]:
        """By assignee: its active tasks in progress, unfinished, and done since `done_since` (an ISO instant). One
        that ends with an agent counts as done for the teammates whose sessions worked on it, not for the PM they gave
        it to."""
        condition, params = project_condition(project)
        worked = "SELECT 1 FROM agent_sessions s WHERE s.task_id = t.id"
        by_an_agent = "EXISTS (SELECT 1 FROM actors a WHERE a.id = t.assignee_id AND a.kind = 'agent')"
        rows = self._db.query(
            "SELECT who, SUM(going), SUM(unfinished), SUM(done) FROM ("
            f"SELECT t.assignee_id AS who, t.status = 'in_progress' AS going, t.status IN {UNFINISHED_SQL}"
            " AS unfinished, t.status = 'done' AND t.completed_at >= ?"
            f" AND NOT (EXISTS ({worked}) AND {by_an_agent}) AS done"
            f" FROM tasks t WHERE t.assignee_id IS NOT NULL AND t.deleted_at IS NULL{condition}"
            " UNION ALL SELECT s.actor_id, 0, 0, 1 FROM agent_sessions s JOIN tasks t ON t.id = s.task_id"
            f" WHERE t.status = 'done' AND t.completed_at >= ? AND t.deleted_at IS NULL AND {by_an_agent}{condition}"
            ") GROUP BY who",
            (done_since, *params, done_since, *params),
        )
        return {r[0]: (r[1], r[2], r[3]) for r in rows}

    def working_on(self, per_actor: int, project: ProjectFilter = ANY_PROJECT) -> dict[int, builtins.list[TaskRef]]:
        """By assignee: up to `per_actor` of its active tasks in progress, the latest changed first."""
        condition, params = project_condition(project)
        rows = self._db.query(
            "SELECT assignee_id, id, title FROM ("
            " SELECT t.assignee_id, t.id, c.title, ROW_NUMBER() OVER"
            " (PARTITION BY t.assignee_id ORDER BY t.updated_at DESC, t.id DESC) AS n"
            " FROM tasks t JOIN contents c ON c.id = t.content_id"
            f" WHERE t.assignee_id IS NOT NULL AND t.deleted_at IS NULL AND t.status = 'in_progress'{condition}"
            ") WHERE n <= ? ORDER BY assignee_id, n",
            (*params, per_actor),
        )
        found: dict[int, builtins.list[TaskRef]] = {}
        for r in rows:
            found.setdefault(r["assignee_id"], []).append(TaskRef(r["id"], r["title"]))
        return found

    def waiting_questions(self, before: str, project: ProjectFilter = ANY_PROJECT) -> dict[int, int]:
        """By agent: its questions of active tasks that wait for the people (core/waiting.py; `before`: its cutoff)."""
        condition, params = project_condition(project)
        owner, owner_params = owner_condition(before)
        rows = self._db.query(
            "SELECT q.asked_by, COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id"
            f" WHERE q.asked_by IS NOT NULL AND t.deleted_at IS NULL{owner}{condition}"
            " GROUP BY q.asked_by",
            (*owner_params, *params),
        )
        return {r[0]: r[1] for r in rows}

    def asked_waiting(self, project: ProjectFilter = ANY_PROJECT) -> dict[int, int]:
        """By agent: its questions of active tasks still waiting for an answer, whoever they wait for."""
        condition, params = project_condition(project)
        rows = self._db.query(
            "SELECT q.asked_by, COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id"
            f" WHERE q.asked_by IS NOT NULL AND q.answer IS NULL AND t.deleted_at IS NULL{condition}"
            " GROUP BY q.asked_by",
            params,
        )
        return {r[0]: r[1] for r in rows}

    def blocked(self, project_id: int, inside: ProjectsIn) -> tuple[int, int]:
        """Of the unfinished tasks of one project: how many wait for an unfinished task, and how many of those wait
        for one that `inside` does not have (counted only)."""
        condition, params = projects_in_sql(inside, "b")
        shown, left_out = not_among(inside.hidden, "t.id")
        row = self._db.query(
            f"SELECT COUNT(DISTINCT t.id), COUNT(DISTINCT CASE WHEN b.project_id IS NULL OR NOT ({condition})"
            " THEN t.id END)"
            " FROM tasks t JOIN task_dependencies d ON d.task_id = t.id JOIN tasks b ON b.id = d.blocked_by_id"
            f" WHERE t.project_id = ? AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL}"
            f" AND b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL}{shown}",
            (*params, project_id, *left_out),
        )[0]
        return row[0], row[1]

    def stale(self, project_id: int, before: str, limit: int) -> tuple[builtins.list[int], int]:
        """The tasks of one project in progress, assigned to an agent, with no history entry since `before` (an ISO
        instant): up to `limit`, the most urgent first, and how many in all."""
        return self._ranked(
            "SELECT t.id, t.priority FROM tasks t JOIN actors a ON a.id = t.assignee_id"
            " WHERE t.project_id = ? AND t.deleted_at IS NULL AND t.status = 'in_progress' AND a.kind = 'agent'"
            # The newest entry only, by the index on (task_id, id): not a MAX over the whole history of the task.
            " AND (SELECT e.created_at FROM events e WHERE e.task_id = t.id ORDER BY e.id DESC LIMIT 1) < ?",
            (project_id, before),
            limit,
        )

    def bouncing(
        self, project_id: int, since: str, times: int, limit: int, hidden: frozenset[int] = frozenset()
    ) -> tuple[builtins.list[int], int]:
        """The tasks of one project whose assignee changed `times` times or more since `since` (an ISO instant),
        counting only what happened in this project: the history before the task last came into it is left out.
        Up to `limit`, the most urgent first, and how many in all, without those `hidden`."""
        shown, left_out = not_among(hidden, "t.id")
        # Only the entries of the window are read, whatever the age of the task: those from its first one's id on.
        window = "(SELECT id FROM events WHERE created_at >= ? ORDER BY created_at, id LIMIT 1)"
        came_in = (
            f"SELECT MAX(m.id) FROM events m WHERE m.task_id = t.id AND m.id >= {window} AND m.type = 'updated'"
            " AND json_extract(m.changes, '$.project.to.id') = t.project_id"
        )
        return self._ranked(
            "SELECT t.id, t.priority FROM tasks t WHERE t.project_id = ? AND t.deleted_at IS NULL"
            f"{shown} AND (SELECT COUNT(*) FROM events e WHERE e.task_id = t.id AND e.id >= {window}"
            " AND e.type = 'updated'"
            " AND json_extract(e.changes, '$.assignee') IS NOT NULL AND e.created_at >= ?"
            f" AND e.id > COALESCE(({came_in}), 0)) >= ?",
            (project_id, *left_out, since, since, since, times),
            limit,
        )

    def _ranked(self, sql: str, params: tuple[object, ...], limit: int) -> tuple[builtins.list[int], int]:
        """`sql` gives (id, priority) of tasks: the first `limit` ids, the most urgent first, and how many in all."""
        rows = self._db.query(
            f"SELECT id, COUNT(*) OVER () FROM ({sql})"
            " ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id LIMIT ?",
            (*params, limit),
        )
        return [r[0] for r in rows], rows[0][1] if rows else 0

    def reasons(
        self,
        me: int,
        marks: builtins.list[tuple[int, int, str]],
        before: str,
        hidden: frozenset[int] = frozenset(),
        named: frozenset[int] = frozenset(),
    ) -> builtins.list[str]:
        """The reasons found among the events above each mark, (project id, event id, role) of member projects; one
        statement, whatever their number. `before`: the cutoff of the questions that wait for a PM; `hidden`: the
        tasks the agent does not see; `named`: those the Briefs of its projects name."""
        if not marks:
            return []
        values = ", ".join("(?, ?, ?)" for _ in marks)
        reasons = _reasons(me, before, hidden, named)
        found = ", ".join(f"EXISTS ({_OF_EVENTS}{condition})" for _, condition, _ in reasons)
        params: builtins.list[object] = [value for mark in marks for value in mark]
        for _, _, extra in reasons:
            params += [me, *extra]
        sql = f"WITH m(project_id, event_id, role) AS (VALUES {values}) SELECT {found}"
        row = self._db.query(sql, tuple(params))[0]
        return [name for (name, _, _), hit in zip(reasons, row, strict=True) if hit]

    def actionable_counts(self, pairs: builtins.list[tuple[int, int]]) -> dict[int, int]:
        """By agent, over its (agent id, project id) pairs: the tasks it can act on (can_act)."""
        if not pairs:
            return {}
        values = ", ".join("(?, ?)" for _ in pairs)
        rows = self._db.query(
            f"WITH p(actor_id, project_id) AS (VALUES {values})"
            " SELECT t.assignee_id, COUNT(*) FROM p JOIN tasks t"
            " ON t.assignee_id = p.actor_id AND t.project_id = p.project_id"
            f" WHERE 1{can_act()} GROUP BY t.assignee_id",
            tuple(v for pair in pairs for v in pair),
        )
        return {r[0]: r[1] for r in rows}

    def named(self, ids: builtins.list[int]) -> builtins.list[dict[str, Any]]:
        """The tasks `ids`, in their order: id, title and version."""
        found: dict[int, dict[str, Any]] = {}
        for marks, chunk in id_chunks(ids):
            rows = self._db.query(
                "SELECT t.id, c.title, t.version FROM tasks t JOIN contents c ON c.id = t.content_id"
                f" WHERE t.id IN ({marks})",
                chunk,
            )
            found |= {r[0]: {"id": r[0], "title": r[1], "version": r[2]} for r in rows}
        return [found[i] for i in ids if i in found]

    def pm_waiting(self, before: str, pairs: builtins.list[tuple[int, int]]) -> dict[int, int]:
        """By agent, over its (agent id, project id) pairs where it is the PM: the questions of active tasks there that
        wait for it (core/waiting.py; `before`: its cutoff). One statement for any number of agents."""
        if not pairs:
            return {}
        values = ", ".join("(?, ?)" for _ in pairs)
        waits, params = pm_condition(before)
        rows = self._db.query(
            f"WITH p(actor_id, project_id) AS (VALUES {values})"
            " SELECT q.recipient_id, COUNT(*) FROM p JOIN tasks t ON t.project_id = p.project_id"
            " JOIN questions q ON q.task_id = t.id AND q.recipient_id = p.actor_id"
            f" WHERE t.deleted_at IS NULL{waits} GROUP BY q.recipient_id",
            (*(v for pair in pairs for v in pair), *params),
        )
        return {r[0]: r[1] for r in rows}

    def last_events(self, project: ProjectFilter = ANY_PROJECT) -> dict[int, tuple[TaskEvent, str]]:
        """By actor: its newest event of a task (in the trash too), with the task's title."""
        last_event, params = _last_event(project)
        rows = self._db.query(
            f"SELECT m.id AS member, {EVENT_COLUMNS}, e.task_id, c.title"
            f" FROM (SELECT a.id, {last_event} AS event_id FROM actors a) m"
            f" JOIN events e ON e.id = m.event_id {JOIN_ACTOR}"
            " JOIN tasks t ON t.id = e.task_id JOIN contents c ON c.id = t.content_id",
            params,
        )
        return {r["member"]: (task_event(r), r["title"]) for r in rows}


PRESENCE_COLUMNS = "actor_id, called_at, asked_at, tool_at"


def _iso(value: datetime | None) -> str | None:
    return utc_iso(value) if value else None


class PresenceRepository(Repository):
    """Written by `orylunex mcp`, best-effort, in a table of its own (never `actors`, whose version the owner's forms
    check); read by the Activity page."""

    @staticmethod
    def note(conn: sqlite3.Connection, row: Presence) -> None:
        """Upserts the row; a field it does not know (None) keeps what was written before, by an earlier process."""
        if row.called_at is None:
            raise ValueError("A presence is noted at a call")
        conn.execute(
            "INSERT INTO agent_presence (actor_id, called_at, asked_at, tool_at)"
            " VALUES (?, ?, ?, ?) ON CONFLICT (actor_id) DO UPDATE SET called_at = excluded.called_at,"
            " asked_at = COALESCE(excluded.asked_at, asked_at), tool_at = COALESCE(excluded.tool_at, tool_at)",
            (
                row.actor_id,
                utc_iso(row.called_at),
                _iso(row.asked_at),
                _iso(row.tool_at),
            ),
        )

    def of(self, actor_ids: Iterable[int]) -> dict[int, Presence]:
        found: dict[int, Presence] = {}
        for marks, chunk in id_chunks(actor_ids):
            for r in self._db.query(
                f"SELECT {PRESENCE_COLUMNS} FROM agent_presence WHERE actor_id IN ({marks})",
                chunk,
            ):
                found[r["actor_id"]] = Presence(
                    r["actor_id"],
                    dt(r["called_at"]),
                    dt(r["asked_at"]),
                    dt(r["tool_at"]),
                )
        return found
