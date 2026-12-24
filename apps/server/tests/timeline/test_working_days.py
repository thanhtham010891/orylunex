"""The critical path counts working days."""

import random
from datetime import date, timedelta

import pytest

from orylunex.tasks.models import Task, TaskType
from orylunex.timeline.api import to_json
from orylunex.timeline.cpm import ALL_DAYS, critical_path, duration_days, work_days

MON_FRI = frozenset({0, 1, 2, 3, 4})


def task(id, start, due, type=TaskType.NORMAL):
    return Task(id=id, title=f"T{id}", start_date=start, due=due, type=type)


def test_task_001_counts_19_working_days():
    t = task(1, date(2026, 12, 15), date(2027, 1, 9))  # Tue Dec 15 to Sat Jan 9: 26 calendar days
    assert duration_days(t) == 26
    assert work_days(t, MON_FRI) == 19
    assert critical_path([t], [], MON_FRI)["days"] == 19


def test_a_saturday_only_task_still_takes_a_day_and_stays_on_the_path():
    saturday = task(1, None, date(2026, 12, 19))
    after = task(2, date(2026, 12, 21), date(2026, 12, 22))  # Mon-Tue
    assert work_days(saturday, MON_FRI) == 1
    result = critical_path([saturday, after], [(2, 1)], MON_FRI)
    assert result["path"] == [1, 2] and result["days"] == 3


def test_a_milestone_takes_no_time():
    assert work_days(task(1, None, date(2026, 12, 19), TaskType.MILESTONE), MON_FRI) == 0


def test_every_day_working_is_the_calendar():
    rng = random.Random(7)
    for _ in range(300):
        start = date(2026, 1, 1) + timedelta(days=rng.randrange(800))
        t = task(1, start if rng.random() < 0.8 else None, start + timedelta(days=rng.randrange(60)))
        assert work_days(t, ALL_DAYS) == duration_days(t)


def test_slack_is_in_working_days():
    long = task(1, date(2026, 12, 14), date(2026, 12, 25))  # Mon..Fri next week: 10 working days
    short = task(2, date(2026, 12, 14), date(2026, 12, 18))  # Mon..Fri: 5
    assert critical_path([long, short], [], MON_FRI)["slack"] == {1: 0, 2: 5}


@pytest.fixture
def timeline(services):
    return services.timeline_queries


def test_timeline_follows_the_setting(services, timeline):
    t = services.tasks.add("Task 001", start_date=date(2026, 12, 15), due=date(2027, 1, 9))
    assert to_json(timeline.build())["critical_path_days"] == 26
    services.settings.update(working_days=[0, 1, 2, 3, 4])
    result = to_json(timeline.build())
    assert result["working_days"] == [0, 1, 2, 3, 4]
    assert result["critical_path_days"] == 19
    (row,) = result["tasks"]
    assert (row["id"], row["duration_days"], row["work_days"]) == (t.id, 26, 19)


def test_counting_by_weeks_matches_counting_each_day():
    rng = random.Random(11)
    for _ in range(500):
        working = frozenset(d for d in range(7) if rng.random() < 0.6) or frozenset({rng.randrange(7)})
        start = date(2026, 1, 1) + timedelta(days=rng.randrange(800))
        due = start + timedelta(days=rng.randrange(80))
        each = sum(1 for i in range((due - start).days + 1) if (start + timedelta(days=i)).weekday() in working)
        assert work_days(task(1, start, due), working) == max(each, 1)
