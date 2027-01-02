"""The main lists are served by an index, never by a bare scan of
`tasks`, and their page is chosen without a subquery run once per row. Each case records the statements a call
runs and asks SQLite how it plans them (`EXPLAIN QUERY PLAN`)."""

import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from orylunex.core.db import Database
from orylunex.schedules.repository import ScheduleRepository
from orylunex.tasks.models import Page, ProjectsIn, TaskSearch

# A plan line that reads every row of `tasks` without an index.
BARE_SCAN = "SCAN t"
# The page subquery run again for every row of the outer query.
CORRELATED_PAGE = "CORRELATED LIST SUBQUERY"


def statements_of(
    db: Database, call: Callable[[], object], monkeypatch: pytest.MonkeyPatch, reads: str = "FROM tasks t"
) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []
    real = Database.query

    def recording(self: Database, sql: str, params: tuple[Any, ...] = ()) -> Any:
        seen.append((sql, params))
        return real(self, sql, params)

    monkeypatch.setattr(Database, "query", recording)
    call()
    monkeypatch.undo()
    return [(sql, params) for sql, params in seen if reads in sql]


def plan(db: Database, sql: str, params: Any) -> list[str]:
    return [row[3] for row in db.query("EXPLAIN QUERY PLAN " + sql, params)]


def indexes(lines: list[str]) -> list[str]:
    """The plan without whether an index covers the query: SQLite 3.55 says so of a partial index, 3.53 does not."""
    return [line.replace("USING COVERING INDEX", "USING INDEX") for line in lines]


@pytest.fixture
def project_id(services):
    project = services.projects.add("P")
    for i in range(5):
        services.tasks.add(f"Task {i}", project_id=project.id if i % 2 else None, tags=["web"])
    services.tasks.delete(services.tasks.add("Gone").id)
    return project.id


CASES = {
    "default list": lambda s, p: s.task_queries.query(page=Page(limit=50)),
    "open": lambda s, p: s.task_queries.query(TaskSearch(status="open"), Page(limit=50)),
    "unfinished": lambda s, p: s.task_queries.query(TaskSearch(status="unfinished"), Page(limit=50)),
    "project": lambda s, p: s.task_queries.query(TaskSearch(project=p), Page(limit=50)),
    "by due date": lambda s, p: s.task_queries.query(page=Page(sort="due", limit=50)),
    "manual order": lambda s, p: s.task_queries.query(
        TaskSearch(project=p, status="open"), Page(sort="manual", limit=50)
    ),
    "manual order of the Inbox": lambda s, p: s.task_queries.query(
        TaskSearch(project=None), Page(sort="manual", limit=50)
    ),
    "text search": lambda s, p: s.task_queries.query(TaskSearch(q="task"), Page(limit=50)),
    "tag": lambda s, p: s.task_queries.query(TaskSearch(tags=["web"]), Page(limit=50)),
    "by title": lambda s, p: s.task_queries.query(page=Page(sort="title", limit=50)),
    "overdue": lambda s, p: s.task_queries.query(TaskSearch(overdue=True), Page(limit=50)),
    "count": lambda s, p: s.task_queries.count(),
    "count of a project": lambda s, p: s.task_queries.count(TaskSearch(project=p)),
    "trash": lambda s, p: s.task_queries.trash(),
    # The scheduler runs this every minute, holding the write lock.
    "pending tasks due to resume": lambda s, p: s.tasks.resume_due(),
}


@pytest.mark.parametrize("case", CASES)
def test_main_lists_are_served_by_an_index(db, services, project_id, monkeypatch, case):
    statements = statements_of(db, lambda: CASES[case](services, project_id), monkeypatch)
    assert statements, "no statement on tasks was recorded"
    for sql, params in statements:
        lines = plan(db, sql, params)
        assert BARE_SCAN not in lines, (case, lines)
        assert not any(line.startswith(CORRELATED_PAGE) for line in lines), (case, lines)


@pytest.mark.parametrize(("case", "reads_content"), [("count", False), ("count of a project", False)])
def test_the_count_joins_contents_only_for_text_or_tags(db, services, project_id, monkeypatch, case, reads_content):
    for sql, _ in statements_of(db, lambda: CASES[case](services, project_id), monkeypatch):
        assert ("JOIN contents" in sql) == reads_content, sql
    for keyword_case in ("text search", "tag"):
        for sql, _ in statements_of(db, lambda c=keyword_case: CASES[c](services, project_id), monkeypatch):
            assert "JOIN contents" in sql


def test_a_bare_scan_and_a_correlated_page_are_caught(db, services, project_id):
    """The checks above can fail: a filter on a column without an index, and a page subquery that reads the
    outer query's `contents`."""
    assert BARE_SCAN in plan(db, "SELECT id FROM tasks t WHERE t.updated_at > ?", ("2026",))
    correlated = (
        "SELECT t.id FROM tasks t JOIN contents c ON c.id = t.content_id WHERE t.id IN"
        " (SELECT t2.id FROM tasks t2 WHERE t2.deleted_at IS NULL AND c.title > '' LIMIT 5)"
    )
    assert any(line.startswith(CORRELATED_PAGE) for line in plan(db, correlated, ()))


def test_recent_activity_reads_the_events_of_its_window_only(db, services, monkeypatch):
    """Not every event of the history, walked from the newest until the window ends."""
    services.tasks.add("T")
    seen: list[tuple[str, Any]] = []
    real = Database.query

    def recording(self: Database, sql: str, params: tuple[Any, ...] = ()) -> Any:
        seen.append((sql, params))
        return real(self, sql, params)

    monkeypatch.setattr(Database, "query", recording)
    services.task_queries.recent_activity(50, timedelta(hours=24))
    monkeypatch.undo()
    ((sql, params),) = [(s, p) for s, p in seen if "FROM events" in s]
    lines = plan(db, sql, params)
    assert not any(line.startswith("SCAN") for line in lines), lines
    assert "SEARCH events USING COVERING INDEX idx_events_created (created_at>?)" in lines, lines


@pytest.mark.parametrize(
    ("kind", "index"),
    [("comments", "idx_events_talk"), ("status", "idx_events_status"), ("assigned", "idx_events_assigned")],
)
def test_the_activity_of_one_kind_walks_the_index_of_that_kind(db, services, monkeypatch, kind, index):
    """A kind rare among many events is found without walking them all: its partial index holds only that kind."""
    services.tasks.add("T")
    seen: list[tuple[str, Any]] = []
    real = Database.query

    def recording(self: Database, sql: str, params: tuple[Any, ...] = ()) -> Any:
        seen.append((sql, params))
        return real(self, sql, params)

    monkeypatch.setattr(Database, "query", recording)
    services.team.activity(50, kind=kind)
    monkeypatch.undo()
    ((sql, params),) = [(s, p) for s, p in seen if "FROM events" in s]
    lines = plan(db, sql, params)
    assert f"SCAN e USING INDEX {index}" in indexes(lines), lines


@pytest.mark.parametrize("filters", [{"actor_id": 1}, {"project_id": 1}], ids=["the person", "a project"])
def test_a_filtered_activity_feed_and_the_team_are_served_by_an_index(db, services, monkeypatch, filters):
    """Without a filter, the feed walks the events from the newest and stops at its page: no index is needed."""
    services.projects.add("P")
    services.tasks.add("T", project_id=1)
    seen: list[tuple[str, Any]] = []
    real = Database.query

    def recording(self: Database, sql: str, params: tuple[Any, ...] = ()) -> Any:
        seen.append((sql, params))
        return real(self, sql, params)

    monkeypatch.setattr(Database, "query", recording)
    services.team.activity(50, **filters)
    services.team.members()
    monkeypatch.undo()
    for sql, params in seen:
        if "events" in sql:
            lines = plan(db, sql, params)
            assert not any(line.startswith(("SCAN e", "SCAN events")) for line in lines), (sql, lines)


# A plan line that reads every event of the org.
EVENTS_SCAN = ("SCAN e", "SCAN events", *(f"SCAN {name}" for name in ("mk", "le", "ce", "ue", "re", "cm")))
HIDDEN = frozenset({1, 2})
EVENT_READS = {
    "what people put aside": lambda s, p: s.whose.put_aside(frozenset({p})),
    "where an agent was called": lambda s, p: s.whose.called(1, [1, 2]),
    "what is there for a PM": lambda s, p: s.team.ready.pm_events(1, p, HIDDEN),
    "health of a project": lambda s, p: s.team.health(p, ProjectsIn(frozenset({p}), frozenset({1})), 20),
    "what is new for an agent": lambda s, p: s.team.wake_reasons(1, [(p, 0, "pm")], HIDDEN, HIDDEN),
    "what is new for an agent of two projects": lambda s, p: s.team.wake_reasons(
        1, [(p, 0, "pm"), (p + 1, 0, "pm")], HIDDEN, HIDDEN
    ),
    "last event of each actor": lambda s, p: s.team.members(),
    "last event of each actor in a project": lambda s, p: s.team.members(p),
}


@pytest.mark.parametrize("case", EVENT_READS)
def test_the_team_reads_find_their_events_by_an_index(db, services, project_id, monkeypatch, case):
    """The health of a project and what is new for an agent look up the events of their tasks; the last event of an
    actor walks that actor's."""
    seen: list[tuple[str, Any]] = []
    real = Database.query

    def recording(self: Database, sql: str, params: tuple[Any, ...] = ()) -> Any:
        seen.append((sql, params))
        return real(self, sql, params)

    monkeypatch.setattr(Database, "query", recording)
    EVENT_READS[case](services, project_id)
    monkeypatch.undo()
    of_events = [(sql, params) for sql, params in seen if re.search(r"\bevents \w", sql)]
    assert of_events, "no statement on events was recorded"
    for sql, params in of_events:
        lines = plan(db, sql, params)
        assert not any(line.startswith(EVENTS_SCAN) for line in lines), (case, lines)


def test_the_health_of_a_project_does_not_read_the_whole_history_of_its_tasks(db, services, project_id, monkeypatch):
    """The changes of assignee are read from the first event of the last days on; the last entry of a task in progress
    is the first of its index, read backwards (a MAX over a column that is not in it reads them all)."""
    stale, bouncing = statements_of(
        db,
        lambda: services.team.health(project_id, ProjectsIn(frozenset({project_id})), 20),
        monkeypatch,
        reads="events e",
    )
    lines = plan(db, *bouncing)
    for name in ("e", "m"):
        assert f"SEARCH {name} USING INDEX idx_events_task (task_id=? AND id>?)" in lines, lines
    assert "MAX(" not in stale[0]
    lines = plan(db, *stale)
    assert "SEARCH e USING INDEX idx_events_task (task_id=?)" in lines, lines


def test_the_last_event_of_an_actor_in_a_project_walks_an_index_only(db, services, project_id, monkeypatch):
    """An actor busy elsewhere has a long history to walk before its last event there, if it has one."""
    [statement] = statements_of(db, lambda: services.team.members(project_id), monkeypatch, reads="events e")
    lines = plan(db, *statement)
    assert "SEARCH e USING COVERING INDEX idx_events_actor (actor_id=?)" in lines, lines


def test_the_open_runs_of_a_schedule_are_found_without_its_closed_ones(db, services, monkeypatch):
    """Each new run reads them inside its write, up to 50 times in a pass of the scheduler."""
    schedules = ScheduleRepository(db)
    [statement] = statements_of(db, lambda: schedules.open_run_ids(1), monkeypatch, reads="FROM tasks")
    lines = plan(db, *statement)
    assert indexes(lines) == ["SEARCH tasks USING INDEX idx_tasks_open_runs (schedule_id=?)"], lines


def test_a_scan_of_the_events_is_caught(db):
    lines = plan(db, "SELECT e.id FROM events e WHERE e.via = ?", ("assistant",))
    assert any(line.startswith(EVENTS_SCAN) for line in lines), lines


@pytest.mark.parametrize("place", ["project", "none"])
@pytest.mark.parametrize(
    ("filters", "first"),
    [({}, "h"), ({"actor_id": 1}, "e"), ({"kind": "comments"}, "e"), ({"actor_id": 1, "kind": "status"}, "e")],
)
def test_the_activity_of_a_place_starts_from_what_is_short(
    db, services, project_id, monkeypatch, place, filters, first
):
    """From the tasks of the project or of Home; from the events of an actor or a kind if given, whose index would
    otherwise be walked once per task."""
    where = project_id if place == "project" else "none"
    [(sql, params)] = statements_of(
        db, lambda: services.team.activity(50, project_id=where, **filters), monkeypatch, reads="events e"
    )
    lines = plan(db, sql, params)
    page = lines[next(i for i, line in enumerate(lines) if line.startswith("LIST SUBQUERY")) :]  # what chooses the ids
    tables = [m[1] for line in page if (m := re.match(r"(?:SCAN|SEARCH) (e|h)\b", line))]
    assert tables[:2] == [first, "e" if first == "h" else "h"], lines


# The functions of core.db that run Python: called once per row of a list, they cost more than the rest of its query.
PYTHON_FUNCTIONS = ("search_key(", "casefold(", "name_key(", "mentions_json(")


@pytest.mark.parametrize("case", CASES)
def test_main_lists_run_no_python_per_task(db, services, project_id, monkeypatch, case):
    for sql, _ in statements_of(db, lambda: CASES[case](services, project_id), monkeypatch):
        assert not any(f in sql for f in PYTHON_FUNCTIONS), (case, sql)
