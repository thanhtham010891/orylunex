import json
import sqlite3
from collections.abc import Collection, Iterable, Mapping
from datetime import datetime

from orylunex.core.repository import Repository, dt, dt_required, id_chunks, inserted_id, scalar_int, utc_iso
from orylunex.core.status import UNFINISHED_SQL
from orylunex.proposals.models import Basis, Code, Merge, Proposal, State, Work
from orylunex.tasks.models import ProjectsIn, projects_in_sql
from orylunex.tasks.whose import put_aside

COLUMNS = (
    "p.*, a.name AS proposer_name, a.kind AS proposer_kind, d.name AS decider_name, d.kind AS decider_kind"
    " FROM proposals p JOIN actors a ON a.id = p.proposer_id LEFT JOIN actors d ON d.id = p.decided_by"
)


def _proposal(row: sqlite3.Row) -> Proposal:
    decided_by = row["decided_by"]
    return Proposal(
        id=row["id"],
        project_id=row["project_id"],
        proposer={"id": row["proposer_id"], "name": row["proposer_name"], "kind": row["proposer_kind"]},
        chain_id=row["chain_id"] or row["id"],
        tool=row["tool"],
        why=row["why"],
        state=State(row["state"]),
        created_at=dt_required(row["created_at"]),
        call=json.loads(row["call"]) if row["call"] else None,
        basis=Basis.from_json(json.loads(row["basis"])) if row["basis"] else None,
        commit=row["commit_sha"],
        decided_by={"id": decided_by, "name": row["decider_name"], "kind": row["decider_kind"]} if decided_by else None,
        decided_at=dt(row["decided_at"]),
        reason=row["reason"],
        merging_until=dt(row["merging_until"]),
    )


class ProposalRepository(Repository):
    def add(
        self,
        project_id: int,
        proposer_id: int,
        chain_id: int | None,
        *,
        tool: str,
        why: str,
        call: str,
        basis: Basis,
        commit: str | None,
        state: State,
        at: datetime,
    ) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO proposals (project_id, proposer_id, chain_id, tool, why, call, basis, commit_sha, state,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    proposer_id,
                    chain_id,
                    tool,
                    why,
                    call,
                    json.dumps(basis.to_json(), ensure_ascii=False),
                    commit,
                    state.value,
                    utc_iso(at),
                ),
            )
        return inserted_id(cur)

    def get(self, proposal_id: int) -> Proposal | None:
        rows = self._db.query(f"SELECT {COLUMNS} WHERE p.id = ?", (proposal_id,))
        return _proposal(rows[0]) if rows else None

    def waiting(self, project_id: int | None = None) -> list[Proposal]:
        """Those that wait, of one project if given, the oldest first."""
        where, params = ("", ()) if project_id is None else (" AND p.project_id = ?", (project_id,))
        rows = self._db.query(f"SELECT {COLUMNS} WHERE p.decided_at IS NULL{where} ORDER BY p.id", params)
        return [_proposal(r) for r in rows]

    def waiting_for_people(self) -> dict[int, int]:
        """{project id: how many wait for a person}."""
        rows = self._db.query(
            "SELECT project_id, COUNT(*) AS waiting FROM proposals WHERE decided_at IS NULL AND state = ?"
            " GROUP BY project_id",
            (State.WAITS_PERSON.value,),
        )
        return {r["project_id"]: r["waiting"] for r in rows}

    def count_waiting(self, project_id: int) -> int:
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM proposals WHERE project_id = ? AND decided_at IS NULL",
                (project_id,),
            )
        )

    def newest(self, project_id: int, limit: int) -> list[Proposal]:
        rows = self._db.query(
            f"SELECT {COLUMNS} WHERE p.project_id = ? ORDER BY p.id DESC LIMIT ?",
            (project_id, limit),
        )
        return [_proposal(r) for r in rows]

    def of_chain(self, chain_id: int, before: int) -> list[Proposal]:
        """The proposals of a chain made before one of them, the oldest first."""
        rows = self._db.query(
            f"SELECT {COLUMNS} WHERE (p.chain_id = ? OR p.id = ?) AND p.id < ? ORDER BY p.id",
            (chain_id, chain_id, before),
        )
        return [_proposal(r) for r in rows]

    def of_proposer(
        self, proposer_id: int, projects: ProjectsIn, since: datetime, unread: Mapping[int, datetime]
    ) -> list[Proposal]:
        """An agent's proposals in `projects` that wait, or were decided since an instant (that of `unread` for its
        projects), the newest first; not those it replaced itself."""
        condition, ids = projects_in_sql(ProjectsIn(projects.ids), "p")  # of proposals: they have a project too
        earlier = "".join(" OR (p.project_id = ? AND p.decided_at >= ?)" for _ in unread)
        values = [v for project, at in unread.items() for v in (project, utc_iso(at))]
        rows = self._db.query(
            f"SELECT {COLUMNS} WHERE p.proposer_id = ? AND {condition} AND p.state <> 'replaced'"
            f" AND (p.decided_at IS NULL OR p.decided_at >= ?{earlier}) ORDER BY p.id DESC",
            (proposer_id, *ids, utc_iso(since), *values),
        )
        return [_proposal(r) for r in rows]

    def projects_of(self, ids: Iterable[int]) -> dict[int, int]:
        """{proposal id: project id} of those among `ids` that exist."""
        found: dict[int, int] = {}
        for marks, chunk in id_chunks(ids):
            rows = self._db.query(f"SELECT id, project_id FROM proposals WHERE id IN ({marks})", chunk)
            found |= {r["id"]: r["project_id"] for r in rows}
        return found

    def end(self, proposal_id: int, state: State, reason: str, decided_by: int | None, at: datetime) -> bool:
        """Ends a proposal that waits; False if it no longer does."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE proposals SET state = ?, reason = ?, decided_by = ?, decided_at = ?, merging_until = NULL,"
                " turn = 1 + (SELECT MAX(o.turn) FROM proposals o WHERE o.project_id = proposals.project_id)"
                " WHERE id = ? AND decided_at IS NULL",
                (state.value, reason, decided_by, utc_iso(at), proposal_id),
            )
        return cur.rowcount > 0

    def merging(self, proposal_id: int, until: datetime | None) -> None:
        """The code of a proposal is being merged, until an instant at most (None: it is not)."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE proposals SET merging_until = ? WHERE id = ?", (utc_iso(until) if until else None, proposal_id)
            )

    def being_merged(self, project_id: int, now: datetime) -> set[int]:
        """The tasks of a project whose code is being merged now."""
        rows = self._db.query(
            "SELECT c.value FROM proposals p, json_each(p.basis, '$.closes') c"
            " WHERE p.project_id = ? AND p.decided_at IS NULL AND p.merging_until > ?",
            (project_id, utc_iso(now)),
        )
        return {r[0] for r in rows}

    def mergeable(self, project_id: int) -> list[Merge]:
        """The closings of a project that wait for their merge and could still be done, in the order they were agreed:
        the task is unfinished with every blocker finished, its code is the commit agreed on, and it blocks exactly one
        unfinished milestone there."""
        rows = self._db.query(
            "SELECT p.id, t.id, p.commit_sha, MIN(m.id) FROM proposals p"
            " JOIN json_each(p.basis, '$.closes') c JOIN tasks t ON t.id = c.value"
            " JOIN task_work w ON w.task_id = t.id AND w.commit_sha = p.commit_sha"
            " JOIN task_dependencies d ON d.blocked_by_id = t.id"
            " JOIN tasks m ON m.id = d.task_id AND m.type = 'milestone' AND m.deleted_at IS NULL"
            f" AND m.project_id = t.project_id AND m.status IN {UNFINISHED_SQL}"
            " WHERE p.project_id = ? AND p.decided_at IS NULL AND p.state = 'waits_merge'"
            f" AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL}"
            " AND NOT EXISTS (SELECT 1 FROM task_dependencies e JOIN tasks b ON b.id = e.blocked_by_id"
            f" WHERE e.task_id = t.id AND b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL})"
            " GROUP BY p.id, t.id HAVING COUNT(*) = 1 ORDER BY p.id",
            (project_id,),
        )
        return [Merge(*r) for r in rows]

    def homes(self, task_ids: Collection[int], without: int = 0) -> dict[int, int]:
        """{task id: how many unfinished milestones of its project it blocks}, not counting the milestone `without`."""
        found = dict.fromkeys(task_ids, 0)
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                "SELECT d.blocked_by_id, COUNT(*) FROM task_dependencies d JOIN tasks m ON m.id = d.task_id"
                " JOIN tasks t ON t.id = d.blocked_by_id AND t.project_id = m.project_id"
                f" WHERE d.blocked_by_id IN ({marks}) AND m.type = 'milestone' AND m.deleted_at IS NULL"
                f" AND m.status IN {UNFINISHED_SQL} AND m.id <> ? GROUP BY d.blocked_by_id",
                (*chunk, without),
            )
            found |= {r[0]: r[1] for r in rows}
        return found

    def milestone_projects(self, task_id: int) -> list[int]:
        """The projects of the unfinished milestones a task blocks."""
        rows = self._db.query(
            "SELECT DISTINCT m.project_id FROM task_dependencies d JOIN tasks m ON m.id = d.task_id"
            " WHERE d.blocked_by_id = ? AND m.type = 'milestone' AND m.deleted_at IS NULL AND m.project_id IS NOT NULL"
            f" AND m.status IN {UNFINISHED_SQL}",
            (task_id,),
        )
        return [r[0] for r in rows]

    def held_open(self, ending: Collection[int]) -> dict[int, tuple[int, int | None, bool]]:
        """{unfinished milestone: an unfinished task it waits for, its project, and whether a person put it aside}, of
        those among the tasks `ending` together that wait for any other."""
        found: dict[int, tuple[int, int | None, bool]] = {}
        for marks, chunk in id_chunks(ending):
            rows = self._db.query(
                f"SELECT m.id, b.id, b.project_id, {put_aside('b')} FROM tasks m"
                " JOIN task_dependencies d ON d.task_id = m.id"
                " JOIN tasks b ON b.id = d.blocked_by_id"
                f" WHERE m.id IN ({marks}) AND m.type = 'milestone' AND m.status IN {UNFINISHED_SQL}"
                f" AND b.deleted_at IS NULL AND b.status IN {UNFINISHED_SQL} ORDER BY b.id DESC",
                chunk,
            )
            found |= {r[0]: (r[1], r[2], bool(r[3])) for r in rows if r[1] not in ending}
        return found

    def last_decided(self, project_id: int, proposer_id: int) -> int:
        """The number of the last decision on a proposal of an agent there, but for those it replaced or ended."""
        return scalar_int(
            self._db.query(
                "SELECT COALESCE(MAX(turn), 0) FROM proposals WHERE project_id = ? AND proposer_id = ?"
                " AND decided_at IS NOT NULL AND state <> 'replaced'"
                " AND NOT (state = 'void' AND decided_by IS proposer_id)",
                (project_id, proposer_id),
            )
        )

    def failed(self, proposal_id: int, reason: str) -> None:
        """The proposal that was just agreed could not run."""
        with self._db.transaction() as conn:
            conn.execute("UPDATE proposals SET state = 'void', reason = ? WHERE id = ?", (reason, proposal_id))

    def forget_calls(self, before: datetime) -> int:
        """Removes the stored call of what ended before an instant; who decided what, and why, stays."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE proposals SET call = NULL, basis = NULL"
                " WHERE call IS NOT NULL AND decided_at IS NOT NULL AND decided_at < ?",
                (utc_iso(before),),
            )
        return cur.rowcount


class WorkRepository(Repository):
    def of(self, task_ids: Collection[int]) -> dict[int, Work]:
        found: dict[int, Work] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(f"SELECT * FROM task_work WHERE task_id IN ({marks})", chunk)
            found |= {r["task_id"]: Work(r["code"], r["commit_sha"], r["agreed_text"]) for r in rows}
        return found

    def unreported(self, project_id: int) -> list[int]:
        """The unfinished tasks of a project a session worked on whose code was not reported since."""
        rows = self._db.query(
            "SELECT t.id FROM task_work w JOIN tasks t ON t.id = w.task_id WHERE w.code = 'unreported'"
            f" AND t.project_id = ? AND t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL} ORDER BY t.id",
            (project_id,),
        )
        return [r[0] for r in rows]

    def set_code(self, task_id: int, code: Code, commit: str | None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO task_work (task_id, code, commit_sha) VALUES (?, ?, ?)"
                " ON CONFLICT (task_id) DO UPDATE SET code = excluded.code, commit_sha = excluded.commit_sha",
                (task_id, code, commit),
            )

    def set_text(self, task_id: int, text: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO task_work (task_id, agreed_text) VALUES (?, ?)"
                " ON CONFLICT (task_id) DO UPDATE SET agreed_text = excluded.agreed_text",
                (task_id, text),
            )

    def forget_text(self, task_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE task_work SET agreed_text = NULL WHERE task_id = ? AND agreed_text IS NOT NULL", (task_id,)
            )
