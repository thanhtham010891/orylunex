import builtins
import json
import sqlite3
from collections import Counter
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any, Literal

from orylunex.core.acting import FIRST_ADMIN, current
from orylunex.core.db import Database
from orylunex.core.repository import Repository, dt, id_chunks, inserted_id, not_among, scalar_int
from orylunex.history.models import KEPT_BRIEFS, EventActor, ProjectEvent, ScheduleEvent, TaskEvent, Via

# Who made an event: its actor, or the first admin for one recorded without an author before people signed in. None for
# the scheduler, and for an assistant that did not name itself.
MADE_BY = f"COALESCE(e.actor_id, CASE WHEN e.via IS NULL THEN {FIRST_ADMIN} END)"
# The columns of an event read back, with its actor (actors, migration 5).
EVENT_COLUMNS = (
    "e.id, e.type, e.changes, e.created_at, e.via, a.id AS actor_id, a.name AS actor_name, a.kind AS actor_kind"
)
# The same of a project's event: without the old description it may keep, only whether it does.
PROJECT_EVENT_COLUMNS = EVENT_COLUMNS.replace(
    "e.changes",
    "json_remove(e.changes, '$.before') AS changes, json_type(e.changes, '$.before') IS NOT NULL AS text_kept",
)
JOIN_ACTOR = f"LEFT JOIN actors a ON a.id = {MADE_BY}"
WITH_ACTOR = f"e {JOIN_ACTOR}"

# An event of a page is no news of the work: no feed shows one.
NOT_OF_A_PAGE = "NOT EXISTS (SELECT 1 FROM wiki_pages w WHERE w.page_id = e.task_id)"

FeedKind = Literal["comments", "status", "assigned"]

# The events of each kind of the activity feed: the conversation (comments, questions and their answers), the changes
# of status, the changes of assignee. Each is the condition of its partial index (migration 9), word for word, so that
# SQLite walks that index rather than every event.
FEED_KINDS: dict[str, str] = {
    "comments": "e.type IN ('commented', 'asked', 'answered')",
    # A project status changed alone counts too, unless the task was only filed from Home into a project: that move
    # gives it the project's default status, which its history does not read as a change of status.
    "status": "e.type = 'updated' AND (json_type(e.changes, '$.status') IS NOT NULL"
    " OR (json_type(e.changes, '$.status_name') IS NOT NULL AND json_type(e.changes, '$.project.from') IS NOT 'null'))",
    "assigned": "e.type = 'updated' AND json_type(e.changes, '$.assignee') IS NOT NULL",
}

# What a task's history shows first: its conversation, where it came from and went to, and who had it. Not each edit.
STORY = f"(e.type IN ('created', 'trashed', 'restored') OR {' OR '.join(f'({kind})' for kind in FEED_KINDS.values())})"


def actor_of(row: sqlite3.Row) -> EventActor | None:
    return (
        None
        if row["actor_id"] is None
        else {"id": row["actor_id"], "name": row["actor_name"], "kind": row["actor_kind"]}
    )


def task_event(row: sqlite3.Row) -> TaskEvent:
    """An event of a task read with EVENT_COLUMNS and its `task_id`."""
    return TaskEvent(
        id=row["id"],
        task_id=row["task_id"],
        type=row["type"],
        changes=json.loads(row["changes"]),
        created_at=dt(row["created_at"]),
        via=row["via"],
        actor=actor_of(row),
    )


def _id(actor: EventActor | None) -> int | None:
    return actor["id"] if actor else None


def types_filter(
    only: tuple[str, ...], without: tuple[str, ...], column: str = "e.type"
) -> tuple[str, tuple[str, ...]]:
    """The conditions on the type of an event (" AND …", or nothing) and their parameters."""
    where = ""
    if only:
        where += f" AND {column} IN ({', '.join('?' * len(only))})"
    if without:
        where += f" AND {column} NOT IN ({', '.join('?' * len(without))})"
    return where, (*only, *without)


class EventRepository(Repository):
    """Append-only activity history of tasks, schedules, projects and the org's settings, in one `events` table (removed
    with their task, schedule or project by ON DELETE CASCADE). `via` and `actor` mark every event this repository
    records; built with neither, as the web app's, it marks each with whoever is acting (core/acting.py)."""

    def __init__(self, db: Database, via: Via | None = None, actor: EventActor | None = None):
        super().__init__(db)
        self._via = via
        self._actor = actor

    def _by(self) -> tuple[Via | None, EventActor | None]:
        """What marks an event recorded now."""
        now = current() if self._via is None and self._actor is None else None
        return (now.via, now.actor) if now else (self._via, self._actor)

    @property
    def by_an_assistant(self) -> bool:
        """Whether an agent is at work, also one that did not name itself."""
        return self._by()[0] == "assistant"

    @property
    def actor_id(self) -> int | None:
        """The actor of the events this repository records now (None: the scheduler, the command line, or an assistant
        without a name)."""
        actor = self._by()[1]
        return actor["id"] if actor else None

    def add_for_org(self, type: str, changes: dict[str, Any], created_at: datetime) -> int:
        """An event of the whole org (e.g. `settings_changed`), tied to no task or schedule. Returns its id."""
        via, actor = self._by()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO events (type, changes, created_at, via, actor_id) VALUES (?, ?, ?, ?, ?)",
                (type, json.dumps(changes, ensure_ascii=False), created_at.isoformat(), via, _id(actor)),
            )
        return inserted_id(cur)

    def add(self, task_id: int, type: str, changes: dict[str, Any], created_at: datetime) -> TaskEvent:
        via, actor = self._by()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO events (task_id, type, changes, created_at, via, actor_id) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    type,
                    json.dumps(changes, ensure_ascii=False),
                    created_at.isoformat(),
                    via,
                    _id(actor),
                ),
            )
        return TaskEvent(
            id=inserted_id(cur),
            task_id=task_id,
            type=type,
            changes=changes,
            created_at=created_at,
            via=via,
            actor=actor,
        )

    def add_to_tasks(self, task_ids: Sequence[int], type: str, changes: dict[str, Any], created_at: datetime) -> None:
        """The same event for each of `task_ids` (e.g. every task of a deleted project), in one statement: thousands
        of tasks do not hold the write lock for one statement each."""
        if not task_ids:
            return
        via, actor = self._by()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO events (task_id, type, changes, created_at, via, actor_id)"
                " SELECT j.value, ?, ?, ?, ?, ? FROM json_each(?) j ORDER BY j.key",
                (
                    type,
                    json.dumps(changes, ensure_ascii=False),
                    created_at.isoformat(),
                    via,
                    _id(actor),
                    json.dumps(list(task_ids)),
                ),
            )

    def list(
        self,
        task_id: int,
        limit: int,
        offset: int = 0,
        only: tuple[str, ...] = (),
        without: tuple[str, ...] = (),
        story: bool = False,
    ) -> list[TaskEvent]:
        """Newest first; with `only`, the events of those types only; with `without`, all but those of those types;
        with `story`, those of STORY."""
        where, params = types_filter(only, without)
        where += f" AND {STORY}" if story else ""
        rows = self._db.query(
            f"SELECT {EVENT_COLUMNS}, e.task_id FROM events {WITH_ACTOR} WHERE e.task_id = ?{where}"
            " ORDER BY e.id DESC LIMIT ? OFFSET ?",
            (task_id, *params, limit, offset),
        )
        return [task_event(r) for r in rows]

    def recent(
        self, limit: int, since: datetime, projects: Collection[int] | None = None, hidden: Collection[int] = ()
    ) -> builtins.list[tuple[TaskEvent, str]]:
        """The newest events of every task (in the trash too), each with its task's title: those made after `since`;
        with `projects`, of the active tasks of those projects only (none: no event), but the tasks `hidden`."""
        where = ""
        params: tuple[object, ...] = ()
        if projects is not None:
            ids = tuple(sorted(projects))
            where = f" AND t.deleted_at IS NULL AND t.project_id IN ({', '.join('?' * len(ids))})" if ids else " AND 0"
            shown, left_out = not_among(hidden, "t.id")
            where, params = where + shown, (*ids, *left_out)
        # The first event of the window, found by its time, bounds the walk back from the newest one (`+id`: else SQLite
        # looks for MIN(id) by walking the events from the oldest).
        rows = self._db.query(
            f"SELECT {EVENT_COLUMNS}, e.task_id, c.title FROM events {WITH_ACTOR}"
            " JOIN tasks t ON t.id = e.task_id JOIN contents c ON c.id = t.content_id"
            f" WHERE e.id >= (SELECT MIN(+id) FROM events WHERE created_at > ?) AND e.created_at > ?"
            f" AND {NOT_OF_A_PAGE}{where}"
            " ORDER BY e.id DESC LIMIT ?",
            (since.isoformat(), since.isoformat(), *params, limit),
        )
        return [(task_event(r), r["title"]) for r in rows]

    def feed(
        self,
        limit: int,
        before: int | None,
        actor: int | None,
        project_id: int | Literal["none"] | None,
        *,
        after: int | None = None,
        kind: FeedKind | None = None,
        legacy: bool = False,
    ) -> builtins.list[tuple[TaskEvent, str]]:
        """The events of every task (in the trash too), newest first, each with its task's title: older than the event
        `before` and newer than the event `after` if given; made by one actor if given, with `legacy` also those
        recorded without an author before people signed in (the first admin's); of the tasks of `project_id` if given
        ("none": of the active tasks of Home: those of a deleted project are in the trash without a project, and are
        not Home's); of one kind (FEED_KINDS) if given.
        """
        where = ["e.task_id IS NOT NULL", NOT_OF_A_PAGE]
        params: builtins.list[object] = []
        source = "events e"
        if project_id is not None:
            # Without an actor or a kind, from the tasks of the project or of Home to their events: one with few events
            # is not found by walking every event of the org. With one, along its index, which is short enough; from
            # the tasks, SQLite would walk that index once per task. CROSS JOIN keeps the order written.
            source = (
                "tasks h CROSS JOIN events e ON e.task_id = h.id"
                if actor is None and kind is None
                else "events e CROSS JOIN tasks h ON h.id = e.task_id"
            )
            if project_id == "none":
                where.append("h.project_id IS NULL AND h.deleted_at IS NULL")
            else:
                where.append("h.project_id = ?")
                params.append(project_id)
        if before is not None:
            where.append("e.id < ?")
            params.append(before)
        if after is not None:
            where.append("e.id > ?")
            params.append(after)
        if kind is not None:
            where.append(FEED_KINDS[kind])
        ids = f"SELECT e.id FROM {source} WHERE {' AND '.join(where)}"
        newest = " ORDER BY e.id DESC LIMIT ?"
        by_actor: tuple[object, ...] = (*params, actor, limit)
        if actor is None:
            page, page_params = f"{ids}{newest}", (*params, limit)
        elif not legacy:
            page, page_params = f"{ids} AND e.actor_id = ?{newest}", by_actor
        else:
            # Each half walks the index of its actor (migration 8); an OR of the two would walk every event.
            page = (
                f"SELECT * FROM ({ids} AND e.actor_id = ?{newest}) UNION ALL"
                f" SELECT * FROM ({ids} AND e.actor_id IS NULL AND e.via IS NULL{newest}) ORDER BY id DESC LIMIT ?"
            )
            page_params = (*by_actor, *params, limit, limit)
        # The page is chosen on the events alone: the titles, beside long texts, are read for its rows only.
        rows = self._db.query(
            f"SELECT {EVENT_COLUMNS}, e.task_id, c.title FROM events {WITH_ACTOR}"
            " JOIN tasks t ON t.id = e.task_id JOIN contents c ON c.id = t.content_id"
            f" WHERE e.id IN ({page}) ORDER BY e.id DESC",
            page_params,
        )
        return [(task_event(r), r["title"]) for r in rows]

    def text_writers(self, task_ids: Collection[int]) -> dict[int, tuple[bool, bool]]:
        """{task id: (whether an agent wrote its description last, whether one ever did)}. Whoever made the task wrote
        it first; ticking a box of its list is not writing."""
        found: dict[int, tuple[bool, bool]] = {}
        for marks, chunk in id_chunks(task_ids):
            for row in self._db.query(
                "SELECT e.task_id, COALESCE(a.kind = 'agent', e.via = 'assistant', 0) AS by_agent"
                f" FROM events {WITH_ACTOR} WHERE e.task_id IN ({marks}) AND (e.type = 'created' OR (e.type = 'updated'"
                " AND json_type(e.changes, '$.description') IS NOT NULL"
                " AND json_type(e.changes, '$.description.ticked') IS NULL)) ORDER BY e.id",
                chunk,
            ):
                agent = bool(row["by_agent"])
                found[row["task_id"]] = (agent, agent or found.get(row["task_id"], (False, False))[1])
        return found

    def times_back(self, task_id: int) -> int:
        """How often a task was already given back as its last change of assignee did: by the same one, to the same
        one, who had it before. 0 if that change gave it to someone new."""
        moves = [
            (row["was"], row["now"])
            for row in self._db.query(
                "SELECT json_extract(e.changes, '$.assignee.from.id') AS was,"
                " json_extract(e.changes, '$.assignee.to.id') AS now"
                f" FROM events e WHERE e.task_id = ? AND {FEED_KINDS['assigned']} ORDER BY e.id",
                (task_id,),
            )
        ]
        had: set[int] = set()
        back: Counter[tuple[int | None, int | None]] = Counter()
        for was, now in moves:
            if was is not None:
                had.add(was)
                back[was, now] += now in had
        return back[moves[-1]] if moves else 0

    def latest_id(self) -> int:
        """The id of the newest event of any kind (0: none yet): it changes whenever something is recorded."""
        return scalar_int(self._db.query("SELECT COALESCE(MAX(id), 0) FROM events"))

    def count(
        self, task_id: int, only: tuple[str, ...] = (), without: tuple[str, ...] = (), story: bool = False
    ) -> int:
        where, params = types_filter(only, without)
        where += f" AND {STORY}" if story else ""
        rows = self._db.query(f"SELECT COUNT(*) FROM events e WHERE e.task_id = ?{where}", (task_id, *params))
        return scalar_int(rows)

    def add_for_schedule(
        self, schedule_id: int, type: str, changes: dict[str, Any], created_at: datetime
    ) -> ScheduleEvent:
        via, actor = self._by()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO events (schedule_id, type, changes, created_at, via, actor_id) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    schedule_id,
                    type,
                    json.dumps(changes, ensure_ascii=False),
                    created_at.isoformat(),
                    via,
                    _id(actor),
                ),
            )
        return ScheduleEvent(
            id=inserted_id(cur),
            schedule_id=schedule_id,
            type=type,
            changes=changes,
            created_at=created_at,
            via=via,
            actor=actor,
        )

    def list_for_schedule(self, schedule_id: int, limit: int, offset: int = 0) -> builtins.list[ScheduleEvent]:
        """Newest first."""
        rows = self._db.query(
            f"SELECT {EVENT_COLUMNS}, e.schedule_id FROM events {WITH_ACTOR} WHERE e.schedule_id = ?"
            " ORDER BY e.id DESC LIMIT ? OFFSET ?",
            (schedule_id, limit, offset),
        )
        return [
            ScheduleEvent(
                id=r["id"],
                schedule_id=r["schedule_id"],
                type=r["type"],
                changes=json.loads(r["changes"]),
                created_at=dt(r["created_at"]),
                via=r["via"],
                actor=actor_of(r),
            )
            for r in rows
        ]

    def count_for_schedule(self, schedule_id: int) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM events WHERE schedule_id = ?", (schedule_id,)))

    def add_for_project(self, project_id: int, type: str, changes: dict[str, Any], created_at: datetime) -> int:
        """An event of a project itself (not of its tasks). Returns its id."""
        via, actor = self._by()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO events (project_id, type, changes, created_at, via, actor_id) VALUES (?, ?, ?, ?, ?, ?)",
                (project_id, type, json.dumps(changes, ensure_ascii=False), created_at.isoformat(), via, _id(actor)),
            )
        return inserted_id(cur)

    def list_for_project(
        self, project_id: int, limit: int, offset: int = 0, type: str | None = None
    ) -> builtins.list[ProjectEvent]:
        """The events of a project itself, newest first; only those of `type` when it is given. The old descriptions
        stay out of them."""
        only, params = ("", ()) if type is None else (" AND e.type = ?", (type,))
        rows = self._db.query(
            f"SELECT {PROJECT_EVENT_COLUMNS}, e.project_id FROM events {WITH_ACTOR} WHERE e.project_id = ?{only}"
            " ORDER BY e.id DESC LIMIT ? OFFSET ?",
            (project_id, *params, limit, offset),
        )
        return [
            ProjectEvent(
                id=r["id"],
                project_id=r["project_id"],
                type=r["type"],
                changes=json.loads(r["changes"]),
                created_at=dt(r["created_at"]),
                via=r["via"],
                actor=actor_of(r),
                text_kept=bool(r["text_kept"]),
            )
            for r in rows
        ]

    def count_for_project(self, project_id: int) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM events WHERE project_id = ?", (project_id,)))

    def add_brief_change(self, project_id: int, changes: dict[str, Any], before: str, created_at: datetime) -> None:
        """A change of a project's description, with the text it replaced (none: ""). Only the newest KEPT_BRIEFS
        texts of the project stay; what is older keeps who, when and the lengths."""
        with self._db.transaction() as conn:
            self.add_for_project(
                project_id, "brief_changed", {**changes, "before": before} if before else changes, created_at
            )
            conn.execute(
                "UPDATE events SET changes = json_remove(changes, '$.before') WHERE id IN (SELECT id FROM events"
                " WHERE project_id = ? AND type = 'brief_changed' AND json_type(changes, '$.before') IS NOT NULL"
                " ORDER BY id DESC LIMIT -1 OFFSET ?)",
                (project_id, KEPT_BRIEFS),
            )

    def brief_before(self, project_id: int, event_id: int) -> str | None:
        """The description this change of the project's description replaced ("": there was none); None when it was not
        kept, or there is no such change."""
        rows = self._db.query(
            "SELECT COALESCE(json_extract(changes, '$.before'),"
            " CASE WHEN json_extract(changes, '$.description.from') = 0 THEN '' END) AS before FROM events"
            " WHERE id = ? AND project_id = ? AND type = 'brief_changed'",
            (event_id, project_id),
        )
        return rows[0]["before"] if rows else None

    def next_brief_change(self, project_id: int, event_id: int) -> int | None:
        """The change of the project's description that followed this one."""
        rows = self._db.query(
            "SELECT id FROM events WHERE project_id = ? AND type = 'brief_changed' AND id > ? ORDER BY id LIMIT 1",
            (project_id, event_id),
        )
        return rows[0]["id"] if rows else None
