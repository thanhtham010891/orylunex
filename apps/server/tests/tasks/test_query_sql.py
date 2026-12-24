"""Filtering, sorting and paging run in SQL. They must give the same lists as the rules written in Python
below (the reference), on data that covers every case: types, statuses, closed and open runs, projects,
tasks without a due date, equal timestamps, tags, and titles outside ASCII."""

import itertools
from datetime import UTC, date, datetime, timedelta

import pytest

from orylunex.core.status import UNFINISHED_SQL
from orylunex.tasks.models import ANY_PROJECT, Page, Priority, Task, TaskSearch, TaskStatus, TaskType

URGENCY = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}
PRIORITY_RANK = {Priority.LOW: 0, Priority.MEDIUM: 1, Priority.HIGH: 2}


def reference(
    tasks: list[Task],
    status="all",
    q="",
    types=(),
    schedule_id=None,
    project=ANY_PROJECT,
    priority=None,
    tags=(),
    due_from=None,
    due_to=None,
    overdue=False,
    today=None,
    sort="default",
    order="asc",
) -> list[int]:
    keyword = q.strip().lower()
    wanted = {tag.strip().lower() for tag in tags}

    def keep(t: Task) -> bool:
        return (
            (project is ANY_PROJECT or t.project_id == project)
            and (keyword in t.title.lower() or keyword in t.description.lower())
            and (status != "all" or schedule_id is not None or t.is_open or t.type != TaskType.SCHEDULE)
            and (status == "all" or t.status == TaskStatus(status))
            and (schedule_id is None or t.schedule_id == schedule_id)
            and (not types or t.type in set(types))
            and (priority is None or t.priority == priority)
            and wanted <= set(t.tags)
            and (due_from is None or (t.due is not None and t.due >= due_from))
            and (due_to is None or (t.due is not None and t.due <= due_to))
            and (not overdue or t.is_overdue(today))
        )

    kept = [t for t in sorted(tasks, key=lambda t: t.id) if keep(t)]
    reverse = order == "desc"
    if sort == "default":
        result = sorted((t for t in kept if t.is_open), key=lambda t: (URGENCY[t.priority], t.id))
        result += [t for t in kept if not t.is_open]
        result = result[::-1] if reverse else result
    elif sort == "due":
        result = sorted((t for t in kept if t.due), key=lambda t: (t.due, t.id), reverse=reverse)
        result += [t for t in kept if not t.due]
    else:
        keys = {
            "created_at": lambda t: (t.created_at, t.id),
            "updated_at": lambda t: (t.updated_at, t.id),
            "priority": lambda t: (PRIORITY_RANK[t.priority], t.id),
            "title": lambda t: (t.title.casefold(), t.id),
        }
        result = sorted(kept, key=keys[sort], reverse=reverse)
    return [t.id for t in result]


@pytest.fixture
def data(services, clock, schedule_queries):
    tasks, projects, schedules = services.tasks, services.projects, services.schedules
    home = projects.add("Home")
    work = projects.add("Work")

    def tick():
        clock.now += timedelta(minutes=7)

    tasks.add("Đọc báo cáo", Priority.HIGH, due=date(2026, 12, 12), tags=["work"], project_id=work.id)
    tasks.add("đóng thuế", Priority.LOW, due=date(2026, 12, 3), description="Hạn chót ĐẦU tháng")
    tick()
    tasks.add("Straße", Priority.MEDIUM, tags=["home", "urgent"], project_id=home.id)
    tasks.add("STRASSE plan", Priority.MEDIUM, description="the 100% case_with_underscore")
    tick()
    tasks.add("Écrire", Priority.HIGH, project_id=home.id)
    started = tasks.add("ecrire", Priority.LOW, due=date(2026, 12, 12), tags=["home"])
    done = tasks.add("Archive", Priority.HIGH, due=date(2026, 12, 1), tags=["work"], project_id=work.id)
    tick()
    tasks.complete(done.id)
    tasks.update(started.id, status=TaskStatus.IN_PROGRESS)
    tasks.update(
        tasks.add("Chờ khách", Priority.MEDIUM, due=date(2026, 12, 9), project_id=work.id).id, status=TaskStatus.PENDING
    )
    tasks.add("Launch", type=TaskType.MILESTONE, due=date(2027, 1, 15), project_id=work.id)
    tasks.complete(tasks.add("Kickoff", type=TaskType.MILESTONE, due=date(2026, 11, 30)).id)
    tick()
    edited = tasks.add("zeta", Priority.MEDIUM, due=date(2026, 12, 20))
    tick()
    tasks.update(edited.id, title="Zeta (edited)")
    trashed = tasks.add("Gone", Priority.HIGH)
    tasks.delete(trashed.id)

    # Runs: done, skipped, in progress (after completion) and missed, open (fixed, skip).
    plants = schedules.add(
        "Water the plants",
        {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-08"},
        tags=["home"],
        project_id=home.id,
    )
    tasks.complete(schedule_queries.runs(plants.id)[-1].id)
    tick()
    tasks.update(schedule_queries.runs(plants.id)[-1].id, status=TaskStatus.SKIPPED)
    tasks.update(schedule_queries.runs(plants.id)[-1].id, status=TaskStatus.IN_PROGRESS)
    report = schedules.add(
        "Report",
        {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "18:00", "timezone": "UTC"},
        priority=Priority.HIGH,
    )
    for day in (10, 11):
        clock.now = datetime(2026, 12, day, 18, 0, tzinfo=UTC)
        schedules.run_due()
    statuses = sorted(r.status.value for r in services.task_queries.tasks if r.schedule_id)
    assert statuses == ["done", "in_progress", "missed", "open", "skipped"]
    first = min(services.task_queries.tasks, key=lambda t: t.id)
    tasks.update(first.id, priority=Priority.MEDIUM)  # the oldest task is now the latest updated
    return services, {"home": home.id, "work": work.id, "plants": plants.id, "report": report.id}


SORTS = ("default", "created_at", "updated_at", "due", "priority", "title")
FILTERS = [
    {},
    {"q": "đ"},
    {"q": "ĐẦU"},
    {"q": "strasse"},
    {"q": "ß"},
    {"q": "écrire"},
    {"q": "%"},
    {"q": "_"},
    {"q": "  plan  "},
    {"types": [TaskType.MILESTONE]},
    {"types": [TaskType.NORMAL, TaskType.SCHEDULE]},
    {"priority": Priority.HIGH},
    {"tags": ["home"]},
    {"tags": ["URGENT"]},
    {"tags": ["hom"]},
    {"due_from": date(2026, 12, 3)},
    {"due_to": date(2026, 12, 12)},
    {"due_from": date(2026, 12, 3), "due_to": date(2026, 12, 12)},
    {"overdue": True},
    {"overdue": True, "project": "home"},
    {"overdue": True, "due_from": date(2026, 12, 3), "q": "đ"},
    {"project": None},
    {"project": "home"},
    {"project": "work", "types": [TaskType.MILESTONE]},
    {"schedule_id": "plants"},
    {"schedule_id": "report", "priority": Priority.HIGH},
]


def resolve(filters: dict, ids: dict) -> dict:
    resolved = dict(filters)
    for key in ("project", "schedule_id"):
        if isinstance(resolved.get(key), str):
            resolved[key] = ids[resolved[key]]
    return resolved


@pytest.mark.parametrize("filters", FILTERS, ids=repr)
@pytest.mark.parametrize("status", ["all", "open", "in_progress", "pending", "done", "missed", "skipped"])
def test_sql_matches_the_reference(data, filters, status):
    services, ids = data
    queries = services.task_queries
    filters = resolve({**filters, "status": status}, ids)
    expected_total = len(reference(queries.tasks, **filters, today=queries.today()))
    assert queries.count(TaskSearch(**filters)) == expected_total
    for sort, order in itertools.product(SORTS, ("asc", "desc")):
        expected = reference(queries.tasks, **filters, today=queries.today(), sort=sort, order=order)
        assert [t.id for t in queries.query(TaskSearch(**filters), Page(sort=sort, order=order))] == expected, (
            sort,
            order,
        )


def test_data_covers_the_cases(data):
    services, _ = data
    every = services.task_queries.tasks
    assert {t.type for t in every} == set(TaskType)
    assert {t.status for t in every} == set(TaskStatus)
    late = services.task_queries.count(TaskSearch(overdue=True))
    assert 0 < late < len(every)
    assert late == services.task_queries.stats(today=services.task_queries.today())["overdue"]
    assert any(t.due is None for t in every) and any(t.project_id is None for t in every)
    assert len({t.created_at for t in every}) < len(every)  # equal timestamps: ties broken by id
    by_created = sorted(every, key=lambda t: (t.created_at, t.id))
    assert by_created != sorted(every, key=lambda t: (t.updated_at, t.id))


@pytest.mark.parametrize("sort", SORTS)
def test_pages_are_slices_of_the_full_list(data, sort):
    services, _ = data
    queries = services.task_queries
    full = [t.id for t in queries.query(page=Page(sort=sort, order="desc"))]
    pages = [
        [t.id for t in queries.query(page=Page(sort=sort, order="desc", limit=3, offset=o))] for o in range(0, 20, 3)
    ]
    assert [i for page in pages for i in page] == full
    assert queries.query(page=Page(limit=5, offset=len(full))) == []


@pytest.mark.parametrize("args", [{"limit": 0}, {"offset": -1}, {"sort": "id; DROP TABLE tasks"}, {"order": "up"}])
def test_query_rejects_bad_paging_and_sorting(data, args):
    services, _ = data
    with pytest.raises(ValueError):
        services.task_queries.query(page=Page(**args))


def test_keyword_is_a_parameter_not_sql(data):
    services, _ = data
    queries = services.task_queries
    assert queries.query(TaskSearch(q="') OR 1=1 --")) == []
    assert queries.count(TaskSearch(tags=["x' OR '1'='1"])) == 0
    assert queries.count() > 0


def test_unfinished_tasks_use_the_partial_index(services):
    plan = services.tasks._tasks._db.query(
        "EXPLAIN QUERY PLAN SELECT t.id FROM tasks t JOIN contents c ON c.id = t.content_id"
        f" WHERE t.deleted_at IS NULL AND t.status IN {UNFINISHED_SQL} ORDER BY t.due"
    )
    assert any("idx_tasks_open" in row["detail"] for row in plan)


def test_api_pages_and_total(client):
    for n in range(5):
        assert client.post("/api/tasks", json={"title": f"Task {n}"}).status_code == 201
    assert client.get("/api/tasks?sort=title&order=desc&limit=2").headers["X-Total-Count"] == "5"
    res = client.get("/api/tasks?sort=title&order=desc&limit=2&offset=1")
    assert res.status_code == 200
    assert "X-Total-Count" not in res.headers  # counted on the first page only
    assert [t["title"] for t in res.json()] == ["Task 3", "Task 2"]
    assert client.get("/api/tasks?due_from=2026-12-10&due_to=2026-12-01").status_code == 422
