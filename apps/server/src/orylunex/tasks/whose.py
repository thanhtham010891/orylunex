"""Whose a task is, which decides what an agent may do with it: an agent's, a person's, or nobody's. Nothing keeps it:
the history says who made a task, who had it last, and who called the PM on it. In SQL, so that a list can leave out
what an agent does not see before it is counted."""

from collections.abc import Iterable

from orylunex.core.repository import Repository, id_chunks
from orylunex.core.status import FINISHED, UNFINISHED_SQL
from orylunex.core.text import mentioned_ids

_FINISHED_SQL = "(" + ", ".join(f"'{s}'" for s in FINISHED) + ")"


def by_a_person(e: str) -> str:
    """The event `e` is a person's; without an author nor a `via`: recorded before people signed in."""
    return (
        f"(({e}.actor_id IS NULL AND {e}.via IS NULL)"
        f" OR EXISTS (SELECT 1 FROM actors pa WHERE pa.id = {e}.actor_id AND pa.kind = 'human'))"
    )


def _left_by_agents(t: str) -> str:
    """Of a task `t` nobody has: an agent made it, or had it last. A run of a schedule was made by nobody."""
    made = (
        "SELECT mk.type = 'created' AND COALESCE(ma.kind = 'agent', mk.via = 'assistant', 0) FROM events mk"
        f" LEFT JOIN actors ma ON ma.id = mk.actor_id WHERE mk.task_id = {t}.id ORDER BY mk.id LIMIT 1"
    )
    had = (
        "SELECT json_extract(le.changes, '$.assignee.from.kind') = 'agent' FROM events le"
        f" WHERE le.task_id = {t}.id AND le.type = 'updated' AND json_type(le.changes, '$.assignee') IS NOT NULL"
        " ORDER BY le.id DESC LIMIT 1"
    )
    return f"(COALESCE(({made}), 0) OR COALESCE(({had}), 0))"


def an_agents(t: str) -> str:
    """The task `t` is for agents to work on: one has it, or one left it to nobody."""
    return (
        f"CASE WHEN {t}.assignee_id IS NULL THEN {_left_by_agents(t)}"
        f" ELSE EXISTS (SELECT 1 FROM actors oa WHERE oa.id = {t}.assignee_id AND oa.kind = 'agent') END"
    )


def put_aside(t: str) -> str:
    """The task `t` is a person's, given to nobody: no agent is to know of it before it is finished. A milestone is
    for all to read."""
    return f"({t}.assignee_id IS NULL AND {t}.type <> 'milestone' AND NOT {_left_by_agents(t)})"


class WhoseRepository(Repository):
    def put_aside(self, projects: frozenset[int]) -> dict[int, tuple[int, bool]]:
        """{task id: (its project, whether it is in the trash)} of the unfinished tasks of `projects` a person wrote
        and gave to nobody."""
        found: dict[int, tuple[int, bool]] = {}
        for marks, chunk in id_chunks(projects):
            for r in self._db.query(
                f"SELECT t.id, t.project_id, t.deleted_at IS NOT NULL FROM tasks t WHERE t.project_id IN ({marks})"
                f" AND t.status IN {UNFINISHED_SQL} AND {put_aside('t')}",
                chunk,
            ):
                found[r[0]] = (r[1], bool(r[2]))
        return found

    def unseen(self, project_id: int, pm: int) -> list[int]:
        """The active tasks of a project its PM does not see, the newest first: put aside, neither named in the
        description of the project nor one where the PM was called."""
        found = {i for i, (_, trashed) in self.put_aside(frozenset({project_id})).items() if not trashed}
        if found:
            text = self._db.query("SELECT description FROM projects WHERE id = ?", (project_id,))[0][0]
            found -= {*mentioned_ids(text), *self.called(pm, found)}
        return sorted(found, reverse=True)

    def left_by_agents(self, task_id: int) -> bool:
        """Of a task nobody has: whether it is for agents to work on."""
        return bool(self._db.query(f"SELECT {_left_by_agents('t')} FROM tasks t WHERE t.id = ?", (task_id,))[0][0])

    def called(self, me: int, task_ids: Iterable[int]) -> set[int]:
        """Those of `task_ids` where a person called the PM `me`, or the one before it, with `@`. A call holds until
        the task is finished or given to somebody else; on a finished task, until the PM commented (it attaches files
        before). Who was the PM then is not kept: a teammate of before PMs made their own counts too, once dismissed."""
        calls = (
            "SELECT 1 FROM events ce JOIN actor_mentions cm ON cm.event_id = ce.id"
            " JOIN actors ca ON ca.id = cm.actor_id"
            f" WHERE ce.task_id = t.id AND ce.type = 'commented' AND {by_a_person('ce')}"
            " AND (ca.id = ? OR (ca.made_by_project IS NULL AND NOT EXISTS (SELECT 1 FROM actor_projects cp"
            " WHERE cp.actor_id = ca.id AND cp.project_id = t.project_id AND cp.role = 'teammate')))"
            " AND ce.id > COALESCE((SELECT ue.id FROM events ue WHERE ue.task_id = t.id AND ue.type = 'updated'"
            " AND (json_type(ue.changes, '$.assignee') IS NOT NULL"
            f" OR json_extract(ue.changes, '$.status.to') IN {_FINISHED_SQL}) ORDER BY ue.id DESC LIMIT 1), 0)"
            f" AND (t.status IN {UNFINISHED_SQL} OR NOT EXISTS (SELECT 1 FROM events re WHERE re.task_id = t.id"
            " AND re.id > ce.id AND re.type = 'commented' AND re.actor_id = ?))"
        )
        found: set[int] = set()
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                f"SELECT t.id FROM tasks t WHERE t.id IN ({marks}) AND EXISTS ({calls})", (*chunk, me, me)
            )
            found.update(r[0] for r in rows)
        return found

    def said_since_it_went(self, me: int, task_id: int) -> bool:
        """Whether `me` commented on a task since it last got another assignee."""
        return bool(
            self._db.query(
                "SELECT 1 FROM events e WHERE e.task_id = ? AND e.type = 'commented' AND e.actor_id = ?"
                " AND e.id > COALESCE((SELECT ue.id FROM events ue WHERE ue.task_id = e.task_id AND ue.type = 'updated'"
                " AND json_type(ue.changes, '$.assignee') IS NOT NULL ORDER BY ue.id DESC LIMIT 1), 0) LIMIT 1",
                (task_id, me),
            )
        )
