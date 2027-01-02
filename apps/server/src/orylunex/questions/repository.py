import builtins
import sqlite3
from collections.abc import Mapping
from datetime import datetime

from orylunex.core.acting import FIRST_ADMIN
from orylunex.core.repository import (
    NONE_UNREAD,
    Repository,
    dt,
    dt_required,
    id_chunks,
    inserted_id,
    scalar_int,
    since_or_unread,
    utc_iso,
)
from orylunex.core.waiting import owner_condition, pm_condition
from orylunex.questions.models import Question
from orylunex.tasks.models import ANY_PROJECT, ProjectFilter, ProjectsIn, project_condition

# A question with its task's title, project and number of files, its asker, its recipient and who answered it, from
# `questions q`.
COLUMNS = (
    "q.id, q.task_id, c.title, t.project_id, q.question, q.answer, q.asked_at, q.answered_at, q.escalated_at,"
    " a.id AS actor_id, a.name AS actor_name, a.kind AS actor_kind,"
    " r.id AS recipient_id, r.name AS recipient_name, r.kind AS recipient_kind,"
    " b.id AS answerer_id, b.name AS answerer_name, b.kind AS answerer_kind,"
    " (SELECT COUNT(*) FROM attachments f WHERE f.task_id = t.id) AS attachments"
)
JOINED = (
    "questions q JOIN tasks t ON t.id = q.task_id JOIN contents c ON c.id = t.content_id"
    " LEFT JOIN actors a ON a.id = q.asked_by LEFT JOIN actors r ON r.id = q.recipient_id"
    # An answer recorded without an author, before people signed in, is the first admin's.
    f" LEFT JOIN actors b ON b.id = COALESCE(q.answered_by, CASE WHEN q.answer IS NOT NULL THEN {FIRST_ADMIN} END)"
)


def _actor(row: sqlite3.Row, prefix: str) -> dict[str, object] | None:
    if row[f"{prefix}_id"] is None:
        return None
    return {"id": row[f"{prefix}_id"], "name": row[f"{prefix}_name"], "kind": row[f"{prefix}_kind"]}


def row_to_question(row: sqlite3.Row) -> Question:
    return Question(
        id=row["id"],
        task_id=row["task_id"],
        task_title=row["title"],
        asked_by=_actor(row, "actor"),
        question=row["question"],
        asked_at=dt_required(row["asked_at"]),
        answer=row["answer"],
        answered_at=dt(row["answered_at"]),
        recipient=_actor(row, "recipient"),
        answered_by=_actor(row, "answerer"),
        escalated_at=dt(row["escalated_at"]),
        project_id=row["project_id"],
        task_attachments=row["attachments"],
    )


class QuestionRepository(Repository):
    def _select(self, where: str, params: tuple[object, ...]) -> builtins.list[Question]:
        return [row_to_question(r) for r in self._db.query(f"SELECT {COLUMNS} FROM {JOINED} WHERE {where}", params)]

    def add(self, task_id: int, asked_by: int | None, question: str, at: datetime, recipient_id: int | None) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO questions (task_id, asked_by, question, asked_at, recipient_id) VALUES (?, ?, ?, ?, ?)",
                (task_id, asked_by, question, utc_iso(at), recipient_id),
            )
        return inserted_id(cur)

    def get(self, question_id: int) -> Question | None:
        found = self._select("q.id = ?", (question_id,))
        return found[0] if found else None

    def answer(self, question_id: int, answer: str, at: datetime, answered_by: int | None) -> bool:
        """Answers a question still waiting; False if it was answered meanwhile."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE questions SET answer = ?, answered_at = ?, answered_by = ? WHERE id = ? AND answer IS NULL",
                (answer, utc_iso(at), answered_by, question_id),
            )
        return cur.rowcount > 0

    def escalate(self, question_id: int, at: datetime) -> bool:
        """The question waits for the people from now on; False if it was answered or passed on meanwhile."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE questions SET escalated_at = ? WHERE id = ? AND answer IS NULL AND escalated_at IS NULL",
                (utc_iso(at), question_id),
            )
        return cur.rowcount > 0

    def waiting(
        self, before: str, limit: int, offset: int = 0, project: ProjectFilter = ANY_PROJECT
    ) -> builtins.list[Question]:
        """The questions of active tasks (of one project, or of Home, if given) that wait for the people, the oldest
        first. `before`: core.waiting.cutoff(now)."""
        condition, params = project_condition(project)
        owner, owner_params = owner_condition(before)
        return self._select(
            f"t.deleted_at IS NULL{owner}{condition} ORDER BY q.id LIMIT ? OFFSET ?",
            (*owner_params, *params, limit, offset),
        )

    def count_waiting(self, before: str, project: ProjectFilter = ANY_PROJECT) -> int:
        condition, params = project_condition(project)
        owner, owner_params = owner_condition(before)
        return scalar_int(
            self._db.query(
                f"SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id WHERE t.deleted_at IS NULL{owner}"
                f"{condition}",
                (*owner_params, *params),
            )
        )

    def waiting_by_project(self, before: str) -> builtins.list[tuple[int | None, int]]:
        """How many questions of active tasks wait for the people in each project that has any, and in Home (None)."""
        owner, params = owner_condition(before)
        rows = self._db.query(
            "SELECT t.project_id, COUNT(*) AS waiting FROM questions q JOIN tasks t ON t.id = q.task_id"
            f" WHERE t.deleted_at IS NULL{owner} GROUP BY t.project_id ORDER BY t.project_id",
            params,
        )
        return [(row["project_id"], row["waiting"]) for row in rows]

    def waiting_of_task(self, task_id: int) -> builtins.list[Question]:
        """Every question of a task still waiting, whoever it waits for, the oldest first."""
        return self._select("q.task_id = ? AND q.answer IS NULL ORDER BY q.id", (task_id,))

    def for_pm(self, before: str, pm_id: int, projects: ProjectsIn, limit: int) -> builtins.list[Question]:
        """The questions of active tasks of `projects` that wait for the agent `pm_id` as their PM, the oldest
        first."""
        where, params = self._for_pm(before, pm_id, projects)
        return self._select(f"{where} ORDER BY q.id LIMIT ?", (*params, limit))

    def count_for_pm(self, before: str, pm_id: int, projects: ProjectsIn) -> int:
        where, params = self._for_pm(before, pm_id, projects)
        return scalar_int(
            self._db.query(f"SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id WHERE {where}", params)
        )

    @staticmethod
    def _for_pm(before: str, pm_id: int, projects: ProjectsIn) -> tuple[str, tuple[object, ...]]:
        condition, values = project_condition(projects)
        waits, waits_params = pm_condition(before, pm_id)
        return f"t.deleted_at IS NULL{condition}{waits}", (*values, *waits_params)

    def waits_for_pm(self, before: str, question_id: int, pm_id: int) -> bool:
        """Whether the question waits for the agent `pm_id`, as its PM, now."""
        waits, params = pm_condition(before, pm_id)
        return bool(
            scalar_int(
                self._db.query(
                    f"SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id WHERE q.id = ?{waits}",
                    (question_id, *params),
                )
            )
        )

    def where(self, ids: builtins.list[int]) -> dict[int, tuple[int | None, int | None, int]]:
        """{question id: (project id of its task, recipient id, its task)} of the questions among `ids` whose task is
        active."""
        found: dict[int, tuple[int | None, int | None, int]] = {}
        for marks, chunk in id_chunks(ids):
            for r in self._db.query(
                "SELECT q.id, t.project_id, q.recipient_id, t.id FROM questions q JOIN tasks t ON t.id = q.task_id"
                f" WHERE q.id IN ({marks}) AND t.deleted_at IS NULL",
                chunk,
            ):
                found[r[0]] = (r[1], r[2], r[3])
        return found

    def of_task(self, task_id: int, limit: int) -> builtins.list[Question]:
        """A task's questions, the newest first."""
        return self._select("q.task_id = ? ORDER BY q.id DESC LIMIT ?", (task_id, limit))

    def count_of_task(self, task_id: int) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM questions WHERE task_id = ?", (task_id,)))

    def count_for_owner(self, before: str, project_id: int | None = None) -> int:
        """The questions that wait for the people (of the tasks of one project, if given), those of tasks in the
        trash included: they come back with their task."""
        owner, params = owner_condition(before)
        of_project, values = (" AND t.project_id = ?", (project_id,)) if project_id is not None else ("", ())
        return scalar_int(
            self._db.query(
                f"SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id WHERE 1{owner}{of_project}",
                (*params, *values),
            )
        )

    def count_unanswered_of(self, actor_id: int | None, project: ProjectFilter = ANY_PROJECT) -> int:
        """The questions one asker (None: an assistant without a name) has not had answered yet, about the tasks of
        `project`, those of tasks in the trash included."""
        condition, values = project_condition(project)
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id"
                f" WHERE q.answer IS NULL AND q.asked_by IS ?{condition}",
                (actor_id, *values),
            )
        )

    @staticmethod
    def _of_asker(
        actor_id: int,
        answered_since: datetime | None,
        project: ProjectFilter,
        unread: Mapping[int, datetime] = NONE_UNREAD,
    ) -> tuple[str, tuple[object, ...]]:
        """The questions of active tasks an agent asked: still waiting if `answered_since` is None, else answered
        since then, or since the earlier instant `unread` gives for their project; of the tasks of `project` only."""
        answered = " AND q.answered_at IS NULL"
        since: tuple[object, ...] = ()
        if answered_since is not None:
            answered, since = since_or_unread("q.answered_at", answered_since, unread)
        condition, values = project_condition(project)
        return f"q.asked_by = ?{answered} AND t.deleted_at IS NULL{condition}", (actor_id, *since, *values)

    def of_asker(
        self,
        actor_id: int,
        answered_since: datetime | None,
        project: ProjectFilter,
        limit: int,
        unread: Mapping[int, datetime] = NONE_UNREAD,
    ) -> builtins.list[Question]:
        """See `_of_asker`: the newest first."""
        where, params = self._of_asker(actor_id, answered_since, project, unread)
        return self._select(f"{where} ORDER BY q.id DESC LIMIT ?", (*params, limit))

    def count_of_asker(
        self,
        actor_id: int,
        answered_since: datetime | None,
        project: ProjectFilter,
        unread: Mapping[int, datetime] = NONE_UNREAD,
    ) -> int:
        where, params = self._of_asker(actor_id, answered_since, project, unread)
        return scalar_int(
            self._db.query(f"SELECT COUNT(*) FROM questions q JOIN tasks t ON t.id = q.task_id WHERE {where}", params)
        )
