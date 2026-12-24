"""The `pending` category: waiting or on hold, still unfinished work."""

import sqlite3
from datetime import date

import pytest

from orylunex.dependencies.service import BlockedTaskError
from orylunex.tasks.models import TaskSearch, TaskStatus, TaskType
from orylunex.timeline.api import to_json

WEEKLY = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}


def test_pending_is_unfinished_and_can_be_overdue(service, queries):
    task = service.add("Wait for the customer", due=date(2026, 12, 1))
    waiting = service.update(task.id, status=TaskStatus.PENDING)
    assert waiting.status == TaskStatus.PENDING
    assert waiting.is_open and waiting.completed_at is None
    assert waiting.is_overdue(date(2026, 12, 2))
    assert queries.stats()["pending"] == 1
    assert [t.title for t in queries.query(TaskSearch(status="unfinished"))] == ["Wait for the customer"]


def test_pending_from_in_progress_and_back_is_not_a_completion(service, queries):
    task = service.add("T")
    service.update(task.id, status=TaskStatus.IN_PROGRESS)
    assert service.update(task.id, status=TaskStatus.PENDING).completed_at is None
    assert service.update(task.id, status=TaskStatus.IN_PROGRESS).completed_at is None
    events, _ = queries.history(task.id)
    assert events[1].changes == {"status": {"from": "in_progress", "to": "pending"}}


def test_a_pending_blocker_still_blocks(services):
    tasks, deps = services.tasks, services.dependencies
    a, b = tasks.add("Design"), tasks.add("Build")
    deps.add(b.id, a.id)
    tasks.update(a.id, status="pending")
    assert deps.blocker_counts([b.id])[b.id] == {"total": 1, "open": 1}
    with pytest.raises(BlockedTaskError):
        tasks.complete(b.id)


def test_milestones_and_runs_are_never_pending(services):
    milestone = services.tasks.add("Launch", type=TaskType.MILESTONE, due=date(2026, 12, 20))
    with pytest.raises(ValueError):
        services.tasks.update(milestone.id, status="pending")
    schedule = services.schedules.add("Report", dict(WEEKLY))
    (run,) = services.schedule_queries.runs(schedule.id)
    with pytest.raises(ValueError):
        services.tasks.update(run.id, status="pending")


def test_filter_and_default_order_treat_pending_as_unfinished(service, queries):
    done = service.add("Done")
    service.complete(done.id)
    waiting = service.add("Waiting")
    service.update(waiting.id, status="pending")
    assert [t.title for t in queries.query(TaskSearch(status="pending"))] == ["Waiting"]
    assert [t.title for t in queries.query()] == ["Waiting", "Done"]


def test_pending_tasks_stay_on_the_critical_path(services):
    tasks = services.tasks
    a = tasks.add("A", start_date=date(2026, 12, 14), due=date(2026, 12, 16))
    b = tasks.add("B", start_date=date(2026, 12, 17), due=date(2026, 12, 18))
    services.dependencies.add(b.id, a.id)
    tasks.update(a.id, status="pending")
    timeline = to_json(services.timeline_queries.build())
    assert timeline["critical_path"] == [a.id, b.id]


@pytest.mark.parametrize(
    "values",
    [
        "status = 'pending', completed_at = 't'",  # pending is not closed
        "type = 'milestone', status = 'pending'",  # a milestone is reached or not
    ],
)
def test_task_checks_of_migration_5(db, values):
    db.query("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', 't')")
    db.query(
        "INSERT INTO tasks (id, type, content_id, due, created_at, updated_at)"
        " VALUES (1, 'normal', 'c', '2026-12-03', 't', 't')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        db.query(f"UPDATE tasks SET {values} WHERE id = 1")


def test_database_refuses_a_pending_run(services, db):
    schedule = services.schedules.add("Report", dict(WEEKLY))
    (run,) = services.schedule_queries.runs(schedule.id)
    with pytest.raises(sqlite3.IntegrityError):
        db.query("UPDATE tasks SET status = 'pending' WHERE id = ?", (run.id,))
