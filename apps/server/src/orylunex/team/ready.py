"""What a runner that opens one session per task asks: which tasks an agent can work on now, what the milestones of a
project still wait for, and what is there for its PM. SQL only; every read is of one project."""

from dataclasses import dataclass, field

from orylunex.core.repository import Repository, id_chunks, not_among, scalar_int
from orylunex.core.status import PAGE_STATUS, UNFINISHED_SQL
from orylunex.tasks.whose import an_agents, by_a_person, put_aside
from orylunex.team.repository import can_act

MAX_TASKS = 100
MAX_MILESTONES = 10
MAX_LOOSE = 200
MAX_FINISHED = 100

URGENT_FIRST = (
    " ORDER BY CASE t.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, t.due IS NULL, t.due, t.id"
)

# The unfinished milestones of a project (`?`), and the tasks that block one directly: each belongs to that milestone,
# or to none when it blocks several (`n`).
_MILESTONES = (
    "ms AS (SELECT id, due FROM tasks WHERE project_id = ? AND deleted_at IS NULL AND type = 'milestone'"
    f" AND status IN {UNFINISHED_SQL}),"
    " member AS (SELECT d.blocked_by_id AS task_id, MIN(d.task_id) AS milestone_id, COUNT(*) AS n"
    " FROM ms JOIN task_dependencies d ON d.task_id = ms.id GROUP BY d.blocked_by_id)"
)


def _blocked(t: str) -> str:
    """The active tasks that an unfinished task `t` waits for (`b`)."""
    return (
        f"task_dependencies d JOIN tasks b ON b.id = d.blocked_by_id WHERE d.task_id = {t}.id AND b.deleted_at IS NULL"
        f" AND b.status IN {UNFINISHED_SQL}"
    )


# A task waits for people when nothing agents could do now is on the way to it: `way` goes from it to what it waits
# for, and on from there, but not past a task of people.
_WAY = (
    "WITH RECURSIVE way(id) AS (SELECT t.id UNION SELECT b.id FROM way CROSS JOIN tasks w ON w.id = way.id"
    " CROSS JOIN task_dependencies d ON d.task_id = w.id CROSS JOIN tasks b ON b.id = d.blocked_by_id"
    f" WHERE b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL} AND (w.id = t.id OR {an_agents('w')}))"
)
_FOR_AGENTS = (
    f"EXISTS ({_WAY} SELECT 1 FROM way CROSS JOIN tasks w ON w.id = way.id WHERE {an_agents('w')}"
    f" AND NOT EXISTS (SELECT 1 FROM {_blocked('w')}))"
)


def _waits() -> str:
    """What an unfinished task `t` waits for; the question is one of its assignee's own, as in `can_act`."""
    return (
        "CASE WHEN EXISTS (SELECT 1 FROM questions q WHERE q.task_id = t.id AND q.asked_by = t.assignee_id"
        " AND q.answer IS NULL) THEN 'question'"
        f" WHEN EXISTS (SELECT 1 FROM {_blocked('t')}) THEN CASE WHEN {_FOR_AGENTS} THEN 'blocker' ELSE 'person' END"
        " WHEN t.status = 'pending' THEN 'pending' END"
    )


_PERSONS = f"NOT ({an_agents('t')})"
BY_A_PERSON = by_a_person("e")
_TOUCHED = (
    f"COALESCE((SELECT e.id FROM events e WHERE e.task_id = t.id AND {BY_A_PERSON} ORDER BY e.id DESC LIMIT 1), 0)"
)

# Who had the task `t` right after the event `e`: told by the last change of assignee up to then, else by where the
# first one after it came from, else by the task. It never changes afterwards, whoever gets the task later.
_CHANGED_HANDS = "a.task_id = t.id AND a.type = 'updated' AND json_type(a.changes, '$.assignee') IS NOT NULL"
_HAD_IT = (
    f"CASE WHEN EXISTS (SELECT 1 FROM events a WHERE {_CHANGED_HANDS} AND a.id <= e.id)"
    " THEN (SELECT json_extract(a.changes, '$.assignee.to.id') FROM events a"
    f" WHERE {_CHANGED_HANDS} AND a.id <= e.id ORDER BY a.id DESC LIMIT 1)"
    f" WHEN EXISTS (SELECT 1 FROM events a WHERE {_CHANGED_HANDS} AND a.id > e.id)"
    " THEN (SELECT json_extract(a.changes, '$.assignee.from.id') FROM events a"
    f" WHERE {_CHANGED_HANDS} AND a.id > e.id ORDER BY a.id LIMIT 1)"
    " ELSE t.assignee_id END"
)
_QUESTION = "SELECT 1 FROM questions q WHERE q.id = json_extract(e.changes, '$.question_id')"


@dataclass(frozen=True)
class ReadyTask:
    """A task the agent can work on. `turn`: the newest event that gave it something to do there (0: none, a task it
    made for itself)."""

    id: int
    status_name: str | None
    priority: str
    milestone: int | None
    turn: int


@dataclass(frozen=True)
class Note:
    event: int
    who: str | None  # None: recorded before people signed in
    by_a_person: bool
    text: str


@dataclass(frozen=True)
class OpenTask:
    id: int
    status_name: str | None
    assignee_id: int | None
    waits: str | None  # question, blocker, person (blocked by tasks of people only) or pending
    person: int  # the newest event a person made on it, 0 for none
    persons: bool  # a person's (tasks/whose.py): no agent works on it


@dataclass
class ReadyMilestone:
    id: int
    tasks: int  # finished ones included
    open: list[OpenTask] = field(default_factory=list)


class ReadyRepository(Repository):
    def tasks(self, me: int, project_id: int) -> list[ReadyTask]:
        """The tasks `actionable_counts` counts for this agent in this project, the most urgent first."""
        rows = self._db.query(
            f"WITH {_MILESTONES}, mine AS (SELECT t.id, t.status_id, t.priority, t.due FROM tasks t"
            f" WHERE t.assignee_id = ? AND t.project_id = ?{can_act()}{URGENT_FIRST} LIMIT ?)"
            " SELECT t.id, s.name, t.priority, m.milestone_id, COALESCE((SELECT MAX(e.id) FROM events e"
            " WHERE e.task_id = t.id AND e.actor_id IS NOT ? AND (e.type = 'created'"
            " OR (e.type = 'updated' AND json_extract(e.changes, '$.assignee.to.id') = ?)"
            f" OR (e.type = 'answered' AND EXISTS ({_QUESTION} AND q.asked_by = ?))"
            f" OR (e.type = 'commented' AND {BY_A_PERSON}))), 0) AS turn"
            " FROM mine t LEFT JOIN project_statuses s ON s.id = t.status_id"
            f" LEFT JOIN member m ON m.task_id = t.id AND m.n = 1{URGENT_FIRST}",
            (project_id, me, project_id, MAX_TASKS, me, me, me),
        )
        return [ReadyTask(r[0], r[1], r[2], r[3], r[4]) for r in rows]

    def notes(self, me: int, task_id: int, after: int, limit: int) -> list[Note]:
        """What people wrote on a task since an event, and the answers to the agent's questions there, the oldest
        first."""
        rows = self._db.query(
            "SELECT e.id, a.name, COALESCE(a.kind, 'human'), CASE e.type WHEN 'answered' THEN (SELECT aq.answer"
            " FROM questions aq WHERE aq.id = json_extract(e.changes, '$.question_id'))"
            " ELSE json_extract(e.changes, '$.body') END"
            " FROM events e LEFT JOIN actors a ON a.id = e.actor_id WHERE e.task_id = ? AND e.id > ?"
            f" AND e.actor_id IS NOT ? AND ((e.type = 'commented' AND {BY_A_PERSON})"
            f" OR (e.type = 'answered' AND EXISTS ({_QUESTION} AND q.asked_by = ?))) ORDER BY e.id LIMIT ?",
            (task_id, after, me, me, limit),
        )
        return [Note(r[0], r[1], r[2] == "human", r[3] or "") for r in rows]

    def milestones(self, project_id: int) -> list[ReadyMilestone]:
        """The first unfinished milestones, by due date, with the tasks that belong to each: a milestone that blocks
        another is not one of its tasks. CROSS JOIN: SQLite then starts from the milestones and looks their tasks up;
        left to choose, it walks every task of the project."""
        first = f"{_MILESTONES}, first AS (SELECT id, due FROM ms ORDER BY due IS NULL, due, id LIMIT ?)"
        belong = (
            " CROSS JOIN member m ON m.milestone_id = first.id AND m.n = 1"
            " CROSS JOIN tasks t ON t.id = m.task_id AND t.project_id = ? AND t.deleted_at IS NULL"
            " AND t.type <> 'milestone'"
        )
        found = {
            r[0]: ReadyMilestone(r[0], r[1])
            for r in self._db.query(
                f"WITH {first} SELECT first.id, (SELECT COUNT(*) FROM member m CROSS JOIN tasks t ON t.id = m.task_id"
                " WHERE m.milestone_id = first.id AND m.n = 1 AND t.project_id = ? AND t.deleted_at IS NULL"
                " AND t.type <> 'milestone') FROM first ORDER BY first.due IS NULL, first.due, first.id",
                (project_id, MAX_MILESTONES, project_id),
            )
        }
        for r in self._db.query(
            f"WITH {first} SELECT first.id, t.id, s.name, t.assignee_id, {_waits()}, {_TOUCHED}, {_PERSONS}"
            f" FROM first{belong}"
            f" LEFT JOIN project_statuses s ON s.id = t.status_id WHERE t.status IN {UNFINISHED_SQL} ORDER BY t.id",
            (project_id, MAX_MILESTONES, project_id),
        ):
            found[r[0]].open.append(OpenTask(r[1], r[2], r[3], r[4], r[5], bool(r[6])))
        return list(found.values())

    def finished(self, project_id: int) -> list[int]:
        """The milestones that are done, the last ones made, so that whoever merges their code knows them from those
        that went to the trash."""
        rows = self._db.query(
            "SELECT id FROM tasks WHERE project_id = ? AND deleted_at IS NULL AND type = 'milestone'"
            " AND status = 'done' ORDER BY id DESC LIMIT ?",
            (project_id, MAX_FINISHED),
        )
        return [r[0] for r in rows]

    def loose(self, project_id: int) -> tuple[list[OpenTask], int]:
        """The unfinished tasks someone has, or an agent began, that belong to no unfinished milestone, or to several;
        and how many of these are neither here nor in `milestones`. One begun that nobody has any more is told too: a
        runner would take it for finished."""
        assigned = (
            " FROM tasks t LEFT JOIN member m ON m.task_id = t.id AND m.n = 1 WHERE t.project_id = ?"
            f" AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL} AND t.type <> 'milestone'"
            " AND (t.assignee_id IS NOT NULL OR EXISTS (SELECT 1 FROM agent_sessions a WHERE a.task_id = t.id))"
        )
        rows = self._db.query(
            f"WITH {_MILESTONES}, few AS (SELECT t.id, t.status_id, t.assignee_id, t.status{assigned}"
            " AND m.task_id IS NULL ORDER BY t.id LIMIT ?)"
            f" SELECT t.id, s.name, t.assignee_id, {_waits()}, {_TOUCHED}, {_PERSONS} FROM few t"
            " LEFT JOIN project_statuses s ON s.id = t.status_id ORDER BY t.id",
            (project_id, project_id, MAX_LOOSE),
        )
        unlisted = scalar_int(
            self._db.query(
                f"WITH {_MILESTONES}, first AS (SELECT id FROM ms ORDER BY due IS NULL, due, id LIMIT ?)"
                f" SELECT COUNT(*){assigned} AND (m.task_id IS NULL"
                " OR m.milestone_id NOT IN (SELECT id FROM first))",
                (project_id, MAX_MILESTONES, project_id),
            )
        )
        return [OpenTask(r[0], r[1], r[2], r[3], r[4], bool(r[5])) for r in rows], unlisted - len(rows)

    def pm_events(self, me: int, project_id: int, named: frozenset[int] = frozenset()) -> tuple[int, int]:
        """The newest event that ever gave the PM something, dealt with or not, and the newest one not its own; 0 for
        none. A comment counts only when it calls the PM, in both: people talk to each other on the tasks. Nothing else
        counts on a page, nor on a task put aside (tasks/whose.py), but for those the Brief names (`named`). Tasks in
        the trash count too, or trashing one would tell an older event as the newest."""
        but, but_named = not_among(named, "t.id")
        aside = (
            f"SELECT t.id FROM tasks t WHERE t.project_id = ? AND (t.status = '{PAGE_STATUS}'"
            f" OR ({put_aside('t')}{but}))"
        )
        calls = (
            "(e.type = 'commented' AND EXISTS (SELECT 1 FROM actor_mentions am"
            " WHERE am.event_id = e.id AND am.actor_id = ?))"
        )
        gave = (
            f"(e.type = 'created' AND {_HAD_IT} = ?)"
            " OR (e.type = 'updated' AND json_extract(e.changes, '$.assignee.to.id') = ?)"
            f" OR (e.type = 'asked' AND EXISTS ({_QUESTION} AND q.recipient_id = ?))"
            f" OR (e.type = 'answered' AND EXISTS ({_QUESTION} AND q.asked_by = ?))"
        )
        row = self._db.query(
            f"WITH aside AS MATERIALIZED ({aside})"
            f" SELECT COALESCE(MAX(CASE WHEN {calls} OR (({gave}) AND t.id NOT IN aside) THEN e.id END), 0),"
            f" COALESCE(MAX(CASE WHEN {calls} OR (e.type <> 'commented' AND t.id NOT IN aside) THEN e.id END), 0)"
            " FROM tasks t JOIN events e ON e.task_id = t.id WHERE t.project_id = ? AND e.actor_id IS NOT ?",
            (project_id, *but_named, me, me, me, me, me, me, project_id, me),
        )[0]
        return row[0], row[1]

    def handover(self, me: int, project_id: int) -> list[int]:
        """The unfinished milestones of agents whose tasks, at least one, are all finished, and on which, or on one of
        whose tasks (not one in the trash, where nobody can answer), no question of the PM waits: it proposes to
        finish the milestone, which a person agrees to."""
        blockers = (
            "SELECT 1 FROM task_dependencies d JOIN tasks t ON t.id = d.blocked_by_id WHERE d.task_id = ms.id"
            " AND t.deleted_at IS NULL AND t.type <> 'milestone'"
        )
        rows = self._db.query(
            f"WITH {_MILESTONES} SELECT ms.id FROM ms JOIN tasks own ON own.id = ms.id"
            f" WHERE {an_agents('own')} AND EXISTS ({blockers})"
            f" AND NOT EXISTS ({blockers} AND t.status IN {UNFINISHED_SQL})"
            " AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.asked_by = ? AND q.answer IS NULL"
            " AND (q.task_id = ms.id OR EXISTS (SELECT 1 FROM task_dependencies d JOIN tasks t"
            " ON t.id = d.blocked_by_id WHERE d.task_id = ms.id AND t.id = q.task_id AND t.deleted_at IS NULL)))"
            " ORDER BY ms.due IS NULL, ms.due, ms.id LIMIT ?",
            (project_id, me, MAX_MILESTONES),
        )
        return [r[0] for r in rows]

    def held(self, project_id: int) -> list[tuple[int, list[int]]]:
        """The unfinished milestones of agents that only people can bring further, each with their tasks it waits
        for: those that lead to it, and those that hold an agent's task there."""
        waiting: dict[int, dict[int, bool]] = {}
        busy = set()
        for milestone, task, persons, waits in self._db.query(
            f"WITH {_MILESTONES} SELECT ms.id, t.id, {_PERSONS}, {_waits()} FROM ms JOIN tasks own ON own.id = ms.id"
            " CROSS JOIN task_dependencies md ON md.task_id = ms.id CROSS JOIN tasks t ON t.id = md.blocked_by_id"
            f" WHERE {an_agents('own')} AND t.deleted_at IS NULL AND t.type <> 'milestone'"
            f" AND t.status IN {UNFINISHED_SQL} ORDER BY ms.due IS NULL, ms.due, ms.id, t.id",
            (project_id,),
        ):
            waiting.setdefault(milestone, {})[task] = bool(persons)
            if not persons and waits != "person":
                busy.add(milestone)
        held = {m: tasks for m, tasks in waiting.items() if m not in busy}
        behind = self._behind({t for tasks in held.values() for t, persons in tasks.items() if not persons})
        return [
            (m, sorted({i for t, persons in tasks.items() for i in ([t] if persons else behind[t])}))
            for m, tasks in held.items()
        ]

    def _behind(self, tasks: set[int]) -> dict[int, set[int]]:
        """The tasks of people that each of the agents' `tasks` waits for, also through others of agents."""
        found: dict[int, set[int]] = {t: set() for t in tasks}
        for marks, chunk in id_chunks(tasks):
            for task, person in self._db.query(
                f"WITH RECURSIVE way(task, id) AS (SELECT id, id FROM tasks WHERE id IN ({marks})"
                " UNION SELECT way.task, b.id FROM way CROSS JOIN tasks w ON w.id = way.id"
                " CROSS JOIN task_dependencies d ON d.task_id = w.id CROSS JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL} AND {an_agents('w')})"
                f" SELECT way.task, way.id FROM way CROSS JOIN tasks t ON t.id = way.id WHERE {_PERSONS}",
                chunk,
            ):
                found[task].add(person)
        return found

    def unassigned(self, project_id: int) -> int:
        """How many unfinished tasks of agents nobody has in a project."""
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM tasks t WHERE t.project_id = ? AND t.deleted_at IS NULL AND t.assignee_id IS NULL"
                f" AND t.type <> 'milestone' AND t.status IN {UNFINISHED_SQL} AND {an_agents('t')}",
                (project_id,),
            )
        )
