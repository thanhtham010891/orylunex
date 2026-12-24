"""Properties of counting and moving dates in working days, on generated weeks and holidays."""

from datetime import date, timedelta
from types import SimpleNamespace

from hypothesis import given
from hypothesis import strategies as st

from orylunex.tasks.models import TaskType
from orylunex.timeline.cpm import work_days
from orylunex.timeline.workdays import WorkCalendar

days = st.dates(min_value=date(2025, 1, 1), max_value=date(2028, 12, 31))
moves = st.integers(-300, 300)


@st.composite
def calendars(draw: st.DrawFn) -> WorkCalendar:
    working = draw(st.frozensets(st.integers(0, 6), min_size=1))
    holidays = draw(st.frozensets(days, max_size=60))
    return WorkCalendar(working, lambda start, end: {d: "Off" for d in holidays if start <= d <= end})


def counted(calendar: WorkCalendar, start: date, end: date) -> int:
    """The working days after `start` up to `end`, counted one by one; negative when `end` is earlier."""
    if end < start:
        return -counted(calendar, end, start)
    return sum(calendar.works_on(start + timedelta(days=k)) for k in range(1, (end - start).days + 1))


@given(calendars(), days, days)
def test_between_counts_the_working_days_and_turns_with_its_ends(calendar, start, end):
    assert calendar.between(start, end) == counted(calendar, start, end)
    assert calendar.between(end, start) == -calendar.between(start, end)


def day_by_day(calendar: WorkCalendar, start: date, end: date) -> int:
    """`between` as it was first written: a step per calendar day."""
    step = timedelta(days=1) if end >= start else -timedelta(days=1)
    count, day = 0, start
    while day != end:
        day += step
        count += calendar.works_on(day if end >= start else day + timedelta(days=1))
    return count if end >= start else -count


years = st.dates(min_value=date(1999, 1, 1), max_value=date(2101, 12, 31))


@given(
    st.frozensets(st.integers(0, 6), min_size=1),
    st.frozensets(years, max_size=80),
    st.booleans(),
    years,
    st.integers(-2000, 2000),
)
def test_between_counts_as_the_day_by_day_count_did(working, holidays, sloppy, start, span):
    """Counting by weeks and bisecting the holidays gives what stepping one day at a time gave, over ranges of years,
    whether or not the holidays read for a year hold some of other years."""

    def read(first: date, last: date) -> dict[date, str]:
        return {d: "Off" for d in holidays if sloppy or first <= d <= last}

    end = start + timedelta(days=span)
    assert WorkCalendar(working, read).between(start, end) == day_by_day(WorkCalendar(working, read), start, end)


@given(calendars(), days, days, days)
def test_between_adds_up(calendar, a, b, c):
    assert calendar.between(a, b) + calendar.between(b, c) == calendar.between(a, c)


@given(calendars(), days, moves)
def test_add_lands_on_a_working_day_that_many_working_days_away(calendar, day, n):
    moved = calendar.add(day, n)
    # Counting goes by the working days after a date: going back from a day off, the first working day before it
    # is 0 away, as a due date moved from Saturday to Friday moves nothing.
    assert calendar.between(day, moved) == (n if n >= 0 or calendar.works_on(day) else n + 1)
    if n:
        assert calendar.works_on(moved)
        assert (moved > day) == (n > 0)
    else:
        assert moved == day


@given(calendars(), days, st.integers(1, 150), st.integers(1, 150))
def test_two_moves_the_same_way_are_one(calendar, day, m, n):
    assert calendar.add(calendar.add(day, m), n) == calendar.add(day, m + n)
    assert calendar.add(calendar.add(day, -m), -n) == calendar.add(day, -m - n)


@given(calendars(), days, moves)
def test_moving_back_returns_to_a_working_day(calendar, day, n):
    if calendar.works_on(day):
        assert calendar.add(calendar.add(day, n), -n) == day


@given(
    st.frozensets(st.integers(0, 6)),
    days,
    st.integers(0, 60),
    st.frozensets(st.integers(-3, 63), max_size=20),
    st.booleans(),
    st.booleans(),
    st.sampled_from([TaskType.NORMAL, TaskType.MILESTONE]),
)
def test_the_work_days_of_a_task_are_its_working_days_that_are_not_holidays(
    working, start, span, offsets, off_first, off_last, kind
):
    """The critical path's durations (timeline/cpm.py), against the days counted one by one. Holidays fall in and
    around the task's span, often on its first or last day."""
    due = start + timedelta(days=span)
    holidays = frozenset([start + timedelta(days=k) for k in offsets] + [start] * off_first + [due] * off_last)
    task = SimpleNamespace(id=1, type=kind, start_date=start, due=due)
    on_days = [start + timedelta(days=k) for k in range(span + 1)]
    working_days = sum(d.weekday() in working and d not in holidays for d in on_days)
    assert work_days(task, working, holidays) == (0 if kind == TaskType.MILESTONE else max(1, working_days))
