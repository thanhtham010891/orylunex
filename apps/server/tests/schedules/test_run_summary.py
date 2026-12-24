"""Run summaries of schedules, computed in SQL, compared with a plain summary in Python, on random runs."""

import random
from datetime import date, timedelta

import pytest

from orylunex.tasks.models import Task, TaskStatus

NOW = "2026-12-10T09:00:00+00:00"


def python_summary(runs: list[Task]) -> dict:
    """The summary computed in Python from every run."""
    counts = {s.value: sum(1 for r in runs if r.status == s) for s in TaskStatus if s != TaskStatus.PENDING}
    counted = counts["done"] + counts["missed"]  # closed runs only: open and skipped ones are left out
    streak = 0
    for run in sorted((r for r in runs if not r.is_open), key=lambda r: r.run_no, reverse=True):
        if run.status != TaskStatus.DONE:
            break
        streak += 1
    open_runs = [r for r in runs if r.is_open]
    return {
        "run_count": len(runs),
        "counts": counts,
        "percent_done": round(counts["done"] * 100 / counted) if counted else 0,
        "streak": streak,
        "next_due": min(r.due for r in open_runs).isoformat() if open_runs else None,
    }


def add_schedule(conn, rng: random.Random) -> int:
    conn.execute(
        "INSERT INTO schedules (content_id, rule, state, created_at, updated_at) VALUES ('c', '{}', 'ended', ?, ?)",
        (NOW, NOW),
    )
    schedule_id = conn.execute("SELECT MAX(id) FROM schedules").fetchone()[0]
    run_nos = rng.sample(range(1, 200), rng.randint(0, 25))  # gaps and any order, as after purges
    for run_no in run_nos:
        status = rng.choice(["open", "in_progress", "done", "done", "missed", "skipped"])
        due = date(2026, 1, 1) + timedelta(days=rng.randint(0, 300))
        conn.execute(
            "INSERT INTO tasks (type, content_id, status, completed_at, due, schedule_id, run_no, created_at,"
            " updated_at) VALUES ('schedule', 'c', ?, ?, ?, ?, ?, ?, ?)",
            (
                status,
                None if status in ("open", "in_progress") else NOW,
                due.isoformat(),
                schedule_id,
                run_no,
                NOW,
                NOW,
            ),
        )
    return schedule_id


@pytest.mark.parametrize("seed_value", range(20))
def test_sql_summaries_match_the_python_summary(db, services, seed_value):
    rng = random.Random(seed_value)
    conn = db._conn  # the test writes runs the scheduler would not write in one go (any status, any order)
    conn.execute("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'template', 'T', ?)", (NOW,))
    ids = [add_schedule(conn, rng) for _ in range(rng.randint(1, 6))]
    schedules = [services.schedules._schedules.get(i) for i in ids]
    found = services.schedule_queries.summaries(schedules)
    for schedule_id in ids:
        assert found[schedule_id] == python_summary(services.schedules._schedules.runs(schedule_id))


def test_open_runs_are_the_unfinished_ones_in_run_order(db, services):
    conn = db._conn
    conn.execute("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'template', 'T', ?)", (NOW,))
    schedule_id = add_schedule(conn, random.Random(3))
    runs = services.schedules._schedules.runs(schedule_id)
    assert services.schedule_queries.open_runs(schedule_id) == [r for r in runs if r.is_open]
