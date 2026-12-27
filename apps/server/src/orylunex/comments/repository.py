import builtins
from collections.abc import Mapping
from datetime import datetime

from orylunex.core.repository import Repository, id_chunks, since_or_unread
from orylunex.core.status import UNFINISHED_SQL
from orylunex.history.models import TaskEvent
from orylunex.history.repository import EVENT_COLUMNS, JOIN_ACTOR, task_event
from orylunex.tasks.models import ProjectsIn, project_condition

# The comments that mention an actor, on active tasks, with their task's content and author.
_MENTIONS = (
    " FROM actor_mentions m JOIN events e ON e.id = m.event_id JOIN tasks t ON t.id = e.task_id"
    f" JOIN contents c ON c.id = t.content_id {JOIN_ACTOR}"
    " WHERE m.actor_id = ? AND t.deleted_at IS NULL"
)

# The comments by others on the unfinished active tasks assigned to an actor, newer than a bound per project (`m`:
# project_id, event_id, since_at), with their task's content and author.
_ON_ASSIGNED = (
    " FROM m JOIN tasks t ON t.project_id = m.project_id JOIN events e ON e.task_id = t.id"
    f" JOIN contents c ON c.id = t.content_id {JOIN_ACTOR}"
    f" WHERE t.assignee_id = ? AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL} AND e.type = 'commented'"
    " AND e.id > m.event_id AND e.created_at >= m.since_at AND e.actor_id IS NOT ?"
)


def _mentioned(projects: ProjectsIn, since: datetime, unread: Mapping[int, datetime]) -> tuple[str, tuple[object, ...]]:
    in_projects, of_projects = project_condition(projects)
    recent, instants = since_or_unread("e.created_at", since, unread)
    return f"{recent}{in_projects}", (*instants, *of_projects)


def _bounds(since: builtins.list[tuple[int, int, str]]) -> tuple[str, tuple[object, ...]]:
    values = ", ".join("(?, ?, ?)" for _ in since)
    return f"WITH m(project_id, event_id, since_at) AS (VALUES {values}) ", tuple(v for b in since for v in b)


class AgentMentionRepository(Repository):
    """The agents a comment mentions (`@7`): one row per comment and agent, kept and deleted with the comment."""

    def add(
        self, event_id: int, task_id: int, actor_ids: builtins.list[int], author_id: int | None, limit: int
    ) -> None:
        """Records the mentions of the first `limit` agents of `actor_ids` (in their order) that are members of the
        task's project, but its author: any other id stays text and takes no place."""
        with self._db.transaction() as conn:
            members: set[int] = set()
            for marks, chunk in id_chunks(actor_ids):
                members.update(
                    r[0]
                    for r in conn.execute(
                        "SELECT a.id FROM actors a JOIN actor_projects p ON p.actor_id = a.id"
                        " JOIN tasks t ON t.project_id = p.project_id"
                        f" WHERE t.id = ? AND a.kind = 'agent' AND a.id IS NOT ? AND a.id IN ({marks})",
                        (task_id, author_id, *chunk),
                    )
                )
            kept = [i for i in dict.fromkeys(actor_ids) if i in members][:limit]
            conn.executemany(
                "INSERT OR IGNORE INTO actor_mentions (event_id, actor_id) VALUES (?, ?)",
                [(event_id, i) for i in kept],
            )

    def of_actor(
        self, actor_id: int, projects: ProjectsIn, since: datetime, unread: Mapping[int, datetime], limit: int
    ) -> builtins.list[tuple[TaskEvent, str]]:
        """The comments on the active tasks of `projects` that mentioned the actor since `since`, or since the earlier
        instant `unread` gives for their project, the newest first, with their task's title."""
        condition, params = _mentioned(projects, since, unread)
        rows = self._db.query(
            f"SELECT {EVENT_COLUMNS}, e.task_id, c.title{_MENTIONS}{condition} ORDER BY e.id DESC LIMIT ?",
            (actor_id, *params, limit),
        )
        return [(task_event(r), r["title"]) for r in rows]

    def count_of_actor(
        self, actor_id: int, projects: ProjectsIn, since: datetime, unread: Mapping[int, datetime]
    ) -> int:
        condition, params = _mentioned(projects, since, unread)
        return int(self._db.query(f"SELECT COUNT(*){_MENTIONS}{condition}", (actor_id, *params))[0][0])

    def said(self, task_id: int, actor_id: int, since: datetime) -> bool:
        """Whether an actor commented on a task at `since` or later."""
        return bool(
            self._db.query(
                "SELECT 1 FROM events WHERE task_id = ? AND type = 'commented' AND actor_id = ? AND created_at >= ?"
                " LIMIT 1",
                (task_id, actor_id, since.isoformat()),
            )
        )

    def on_assigned(
        self, actor_id: int, since: builtins.list[tuple[int, int, str]], limit: int
    ) -> builtins.list[tuple[TaskEvent, str]]:
        """The comments by others on the actor's unfinished tasks of the projects of `since`, (project id, newer than
        this event id, at or after this ISO instant), the newest first, with their task's title."""
        if not since:
            return []
        bounds, params = _bounds(since)
        rows = self._db.query(
            f"{bounds}SELECT {EVENT_COLUMNS}, e.task_id, c.title{_ON_ASSIGNED} ORDER BY e.id DESC LIMIT ?",
            (*params, actor_id, actor_id, limit),
        )
        return [(task_event(r), r["title"]) for r in rows]

    def count_on_assigned(self, actor_id: int, since: builtins.list[tuple[int, int, str]]) -> int:
        if not since:
            return 0
        bounds, params = _bounds(since)
        return int(self._db.query(f"{bounds}SELECT COUNT(*){_ON_ASSIGNED}", (*params, actor_id, actor_id))[0][0])
