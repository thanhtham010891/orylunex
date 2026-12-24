"""Statistics of tasks, computed in SQL, compared with a plain count in Python, on random orgs."""

import random
from datetime import date, timedelta

import pytest

from orylunex.tasks.models import ANY_PROJECT, Task, TaskStatus

TODAY = date(2026, 12, 10)
NOW = "2026-12-10T09:00:00+00:00"


def python_stats(tasks: list[Task], today: date, project) -> dict:
    """The statistics counted in Python from every active task."""
    tasks = [t for t in tasks if project is ANY_PROJECT or t.project_id == project]
    counts = {s.value: sum(1 for t in tasks if t.status == s) for s in TaskStatus}
    counted = len(tasks) - counts["skipped"]
    result = {
        "total": len(tasks),
        **counts,
        "percent_done": round(counts["done"] * 100 / counted) if counted else 0,
    }
    if isinstance(project, int):
        by_status: dict[int, int] = {}
        for t in tasks:
            if t.status_id is not None:
                by_status[t.status_id] = by_status.get(t.status_id, 0) + 1
        result["by_status"] = by_status
    result["overdue"] = sum(1 for t in tasks if t.is_overdue(today))
    return result


def seed(db, services, rng: random.Random) -> list[int]:
    projects = [services.projects.add(f"P{i}").id for i in range(3)]
    statuses = {p: [s.id for s in services.projects.statuses(p)] for p in projects}
    conn = db._conn  # the test writes rows the service would refuse to write in one call (any status, any date)
    conn.execute("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', ?)", (NOW,))
    conn.execute(
        "INSERT INTO schedules (content_id, rule, state, created_at, updated_at) VALUES ('c', '{}', 'ended', ?, ?)",
        (NOW, NOW),
    )
    for i in range(rng.randint(0, 60)):
        project = rng.choice([None, *projects])
        run = rng.random() < 0.3
        status = rng.choice(
            ["open", "in_progress", "done", "missed", "skipped"] if run else ["open", "in_progress", "pending", "done"]
        )
        status_id = rng.choice([None, *statuses[project]]) if project is not None and not run else None
        due = None if (rng.random() < 0.3 and not run) else (TODAY + timedelta(days=rng.randint(-5, 5))).isoformat()
        conn.execute(
            "INSERT INTO tasks (type, project_id, status_id, content_id, status, completed_at, due, schedule_id,"
            " run_no, created_at, updated_at, deleted_at)"
            " VALUES (?, ?, ?, 'c', ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "schedule" if run else "normal",
                project,
                status_id,
                status,
                None if status in ("open", "in_progress", "pending") else NOW,
                due,
                1 if run else None,
                i if run else None,
                NOW,
                NOW,
                NOW if rng.random() < 0.15 else None,
            ),
        )
    return projects


@pytest.mark.parametrize("seed_value", range(25))
def test_sql_stats_match_the_python_counts(db, services, seed_value):
    rng = random.Random(seed_value)
    projects = seed(db, services, rng)
    tasks = services.task_queries.tasks
    for project in (ANY_PROJECT, None, *projects):
        assert services.task_queries.stats(today=TODAY, project=project) == python_stats(tasks, TODAY, project)


def test_stats_without_today_leave_out_overdue(services):
    services.tasks.add("A")
    assert "overdue" not in services.task_queries.stats()
