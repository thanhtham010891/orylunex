from datetime import UTC, date, datetime

import pytest

from orylunex.tasks.models import Priority, Task, TaskStatus, TaskType

TODAY = date(2026, 12, 10)


@pytest.mark.parametrize(
    "due, status, expected",
    [
        (date(2026, 12, 9), TaskStatus.OPEN, True),  # yesterday, open -> overdue
        (date(2026, 12, 10), TaskStatus.OPEN, False),  # due today -> not overdue yet (boundary)
        (date(2026, 12, 11), TaskStatus.OPEN, False),  # tomorrow
        (date(2026, 12, 9), TaskStatus.DONE, False),  # done tasks are never overdue
        (date(2026, 12, 9), TaskStatus.MISSED, False),  # neither are missed or skipped runs
        (date(2026, 12, 9), TaskStatus.SKIPPED, False),
        (None, TaskStatus.OPEN, False),  # no due date
    ],
)
def test_is_overdue(due, status, expected):
    task = Task(id=1, title="x", due=due, status=status)
    assert task.is_overdue(TODAY) is expected


def test_to_dict():
    task = Task(
        id=7,
        title="Đi chợ",
        description="Mua rau\nMua thịt",
        priority=Priority.HIGH,
        due=date(2026, 12, 31),
        tags=["home"],
        status=TaskStatus.DONE,
        completed_at=datetime(2026, 12, 3, 9, 0, tzinfo=UTC),
        created_at=datetime(2026, 12, 1, 8, 30, tzinfo=UTC),
        updated_at=datetime(2026, 12, 2, 8, 30, tzinfo=UTC),
        content_id="secret-internal-id",
    )
    assert task.to_dict() == {
        "id": 7,
        "type": "normal",
        "title": "Đi chợ",
        "description": "Mua rau\nMua thịt",
        "priority": "high",
        "status": "done",
        "status_id": None,
        "resume_on": None,
        "completed_at": "2026-12-03T09:00:00+00:00",
        "due": "2026-12-31",
        "due_at": None,
        "start_date": None,
        "start_time": None,
        "due_time": None,
        "tags": ["home"],
        "project_id": None,
        "assignee_id": None,
        "schedule": None,
        "created_at": "2026-12-01T08:30:00+00:00",
        "updated_at": "2026-12-02T08:30:00+00:00",
        "deleted_at": None,
        "version": 1,
    }


def test_run_refers_to_its_schedule():
    run = Task(id=1, title="Report", type=TaskType.SCHEDULE, schedule_id=4, run_no=12, due=TODAY)
    assert run.to_dict()["schedule"] == {"id": 4, "run_no": 12}


def test_defaults():
    task = Task(id=1, title="Minimal")
    assert task.type == TaskType.NORMAL
    assert task.status == TaskStatus.OPEN
    assert task.is_open and not task.done
    assert task.priority == Priority.MEDIUM
    assert task.tags == [] and task.description == ""
