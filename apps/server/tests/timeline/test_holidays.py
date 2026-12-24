"""Holidays are days off for the critical path."""

import random
from datetime import date, timedelta

from orylunex.settings.models import Holiday, holidays_between
from orylunex.tasks.models import Task, TaskType
from orylunex.timeline.api import to_json
from orylunex.timeline.cpm import ALL_DAYS, critical_path, duration_days, work_days

MON_FRI = frozenset({0, 1, 2, 3, 4})


def task(id, start, due, type=TaskType.NORMAL):
    return Task(id=id, title=f"T{id}", start_date=start, due=due, type=type)


def test_holidays_on_working_days_are_not_counted():
    # Mon Dec 28, 2026 to Fri Jan 8, 2027: 10 working days; Jan 1 (Fri) is a holiday.
    t = task(1, date(2026, 12, 28), date(2027, 1, 8))
    assert work_days(t, MON_FRI) == 10
    assert work_days(t, MON_FRI, frozenset({date(2027, 1, 1)})) == 9
    # A holiday on a Saturday changes nothing in a Mon-Fri week; with every day working it counts.
    assert work_days(t, MON_FRI, frozenset({date(2027, 1, 2)})) == 10
    assert work_days(t, ALL_DAYS, frozenset({date(2027, 1, 2)})) == duration_days(t) - 1
    # Holidays outside the span change nothing.
    assert work_days(t, MON_FRI, frozenset({date(2026, 12, 25), date(2027, 1, 11)})) == 10


def test_a_task_only_on_holidays_still_takes_a_day():
    assert work_days(task(1, None, date(2027, 1, 1)), MON_FRI, frozenset({date(2027, 1, 1)})) == 1
    assert work_days(task(1, None, date(2027, 1, 1), TaskType.MILESTONE), MON_FRI, frozenset({date(2027, 1, 1)})) == 0


def test_the_critical_path_skips_holidays():
    long = task(1, date(2027, 4, 26), date(2027, 5, 7))  # Mon..Fri next week: 10 working days
    short = task(2, date(2027, 4, 26), date(2027, 4, 30))  # Mon..Fri: 5
    days_off = frozenset({date(2027, 4, 30), date(2027, 5, 3)})  # Fri 30/4, Mon 3/5 (in lieu of 1/5)
    result = critical_path([long, short], [], MON_FRI, days_off)
    assert result["days"] == 8
    assert result["slack"] == {1: 0, 2: 4}


def test_counting_with_holidays_matches_counting_each_day():
    rng = random.Random(23)
    for _ in range(500):
        working = frozenset(d for d in range(7) if rng.random() < 0.7) or frozenset({rng.randrange(7)})
        start = date(2026, 1, 1) + timedelta(days=rng.randrange(800))
        due = start + timedelta(days=rng.randrange(80))
        days_off = frozenset(start + timedelta(days=rng.randrange(-20, 100)) for _ in range(rng.randrange(8)))
        each = sum(
            1
            for i in range((due - start).days + 1)
            if (day := start + timedelta(days=i)).weekday() in working and day not in days_off
        )
        assert work_days(task(1, start, due), working, days_off) == max(each, 1)


def test_yearly_holidays_fall_every_year_and_one_offs_once():
    holidays = [
        Holiday(date(2026, 4, 30), "Reunification Day", yearly=True),
        Holiday(date(2027, 2, 8), "Tết"),
        Holiday(date(2024, 2, 29), "Leap day", yearly=True),
    ]
    assert holidays_between(holidays, date(2026, 1, 1), date(2028, 12, 31)) == {
        date(2026, 4, 30): "Reunification Day",
        date(2027, 2, 8): "Tết",
        date(2027, 4, 30): "Reunification Day",
        date(2028, 2, 29): "Leap day",
        date(2028, 4, 30): "Reunification Day",
    }
    # A yearly holiday also falls in years before the one it was entered in; the range bounds are included.
    assert holidays_between(holidays, date(2025, 4, 30), date(2025, 4, 30)) == {date(2025, 4, 30): "Reunification Day"}
    assert holidays_between(holidays, date(2027, 2, 9), date(2027, 4, 29)) == {}


def test_timeline_skips_and_lists_the_holidays(services):
    t = services.tasks.add("Task 001", start_date=date(2026, 12, 28), due=date(2027, 1, 8))
    services.settings.update(working_days=[0, 1, 2, 3, 4])
    assert to_json(services.timeline_queries.build())["critical_path_days"] == 10
    services.settings.set_holidays(
        [
            {"date": "2026-01-01", "name": "New Year", "yearly": True},
            {"date": "2027-02-17", "name": "Tết"},  # far from the range: not listed
            {"date": "2027-01-30", "name": "In the margin"},
        ]
    )
    result = to_json(services.timeline_queries.build())
    assert result["critical_path_days"] == 9
    (row,) = result["tasks"]
    assert (row["id"], row["duration_days"], row["work_days"]) == (t.id, 12, 9)
    assert result["holidays"] == [
        {"date": "2027-01-01", "name": "New Year"},
        {"date": "2027-01-30", "name": "In the margin"},
    ]


def test_empty_timeline_has_no_holidays(services):
    services.settings.set_holidays([{"date": "2026-01-01", "name": "New Year", "yearly": True}])
    assert to_json(services.timeline_queries.build())["holidays"] == []
