"""Every "today" of the server is the org's date: the current date in the org's time zone."""

from datetime import UTC, date, datetime

import pytest

from orylunex.tasks.serializer import TaskSerializer


def at(clock, *args):
    clock.now = datetime(*args, tzinfo=UTC)


@pytest.fixture
def serializer(services):
    return TaskSerializer(services.task_queries, services.projects, services.actors)


def test_late_evening_utc_is_already_tomorrow_east_of_utc(services, clock, serializer):
    services.settings.update(timezone="Asia/Ho_Chi_Minh")  # UTC+7
    task = services.tasks.add("Report", due=date(2026, 12, 10))
    at(clock, 2026, 12, 10, 23, 30)  # Dec 11, 06:30 in Ho Chi Minh City

    assert services.settings.today() == date(2026, 12, 11)
    assert serializer.one(services.tasks.get(task.id))["overdue"] is True
    assert services.task_queries.stats(today=services.tasks.today())["overdue"] == 1


def test_a_task_due_on_the_org_date_is_not_overdue_west_of_utc(services, clock, serializer):
    services.settings.update(timezone="America/New_York")  # UTC-5 in December
    task = services.tasks.add("Report", due=date(2026, 12, 10))
    at(clock, 2026, 12, 11, 2, 0)  # the next UTC day, but Dec 10, 21:00 in New York

    assert serializer.one(services.tasks.get(task.id))["overdue"] is False


def test_closing_a_run_counts_the_next_one_from_the_org_date(services, clock):
    services.settings.update(timezone="Asia/Ho_Chi_Minh")
    at(clock, 2026, 12, 10, 12, 0)
    schedule = services.schedules.add(
        "Water the plants",
        {"trigger": "after_completion", "frequency": "daily", "basis": "completion", "starts_on": "2026-12-10"},
    )
    (run,) = services.schedule_queries.runs(schedule.id)
    at(clock, 2026, 12, 10, 23, 30)  # Dec 11 in the org: done today means next due Dec 12

    services.tasks.complete(run.id)

    assert [r.due for r in services.schedule_queries.runs(schedule.id)] == [date(2026, 12, 10), date(2026, 12, 12)]
