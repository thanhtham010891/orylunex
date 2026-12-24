"""Counting and moving dates in working days."""

import random
from datetime import date, timedelta

import pytest

from orylunex.timeline.workdays import WorkCalendar

MON_FRI = frozenset({0, 1, 2, 3, 4})
NEW_YEAR = date(2027, 1, 1)  # a Friday
FRIDAY, MONDAY = date(2026, 12, 25), date(2026, 12, 28)


@pytest.fixture
def calendar():
    return WorkCalendar(MON_FRI, lambda start, end: {NEW_YEAR: "New Year"} if start <= NEW_YEAR <= end else {})


def test_between_counts_the_working_days_after_the_start(calendar):
    assert calendar.between(FRIDAY, MONDAY) == 1
    assert calendar.between(MONDAY, FRIDAY) == -1
    assert calendar.between(FRIDAY, FRIDAY) == 0
    assert calendar.between(date(2026, 12, 31), date(2027, 1, 4)) == 1  # over the holiday and the weekend
    assert calendar.between(date(2026, 12, 26), date(2026, 12, 27)) == 0  # Saturday to Sunday


def test_add_skips_days_off(calendar):
    assert calendar.add(FRIDAY, 1) == MONDAY
    assert calendar.add(MONDAY, -1) == FRIDAY
    assert calendar.add(date(2026, 12, 31), 1) == date(2027, 1, 4)
    assert calendar.add(date(2026, 12, 26), 1) == MONDAY  # a Saturday lands on the next working day
    assert calendar.add(FRIDAY, 0) == FRIDAY


def test_add_and_between_agree_from_a_working_day(calendar):
    rng = random.Random(3)
    for _ in range(500):
        day = date(2026, 1, 1) + timedelta(days=rng.randrange(900))
        days = rng.randint(-60, 60)
        moved = calendar.add(day, days)
        assert calendar.works_on(moved) or days == 0
        if calendar.works_on(day):
            assert calendar.between(day, moved) == days


def test_holidays_are_read_once_a_year():
    asked = []
    calendar = WorkCalendar(MON_FRI, lambda start, end: asked.append(start.year) or {})
    calendar.add(date(2026, 12, 1), 40)
    assert asked == [2026, 2027]


def test_a_calendar_without_working_days_is_refused():
    with pytest.raises(ValueError, match="Cannot move"):
        WorkCalendar(MON_FRI, lambda start, end: {start + timedelta(days=i): "" for i in range(366)}).add(FRIDAY, 1)


def test_a_count_over_a_century_reads_no_day_one_by_one(monkeypatch):
    """A baseline slip to 2100 is counted by weeks, with each year's holidays
    read once and bisected, not by looking at each of its 36,000 days."""
    asked = []
    calendar = WorkCalendar(
        MON_FRI, lambda start, end: asked.append(start.year) or {date(start.year, 1, 1): "New Year"}
    )
    looked = []
    monkeypatch.setattr(calendar, "works_on", lambda day: looked.append(day) or True)
    days = calendar.between(date(2000, 1, 1), date(2100, 12, 31))
    assert looked == []
    assert asked == list(range(2000, 2101))
    first_days_on_weekdays = sum(date(y, 1, 1).weekday() < 5 for y in range(2001, 2101))  # 1 Jan 2000 is not counted
    assert days == 26350 - first_days_on_weekdays
