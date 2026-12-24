"""Properties of the rules of schedules, on generated rules: the dates of a series against a plain listing of its
pattern, and instants across the changes of daylight saving time."""

import calendar
import itertools
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from hypothesis import assume, given
from hypothesis import strategies as st

from orylunex.schedules.rules import (
    LAST_DUE,
    clean_rule,
    first_due,
    first_instant,
    instant_of,
    local_day,
    next_day,
    next_due,
    next_instant,
)

# Zones with daylight saving time on both sides of the equator, one with a 30-minute change, and one without.
ZONES = ["Europe/Berlin", "America/New_York", "Australia/Sydney", "Australia/Lord_Howe", "Asia/Ho_Chi_Minh"]
CRONS = ["*/15 * * * *", "30 2 * * *", "0 9 * * mon-fri", "0 */6 * * *", "0 0 1 * *", "45 1,2,3 * * sun"]
SERIES = 30

starts = st.dates(min_value=date(2000, 1, 1), max_value=date(2090, 12, 31))


def clock_changes(zone: str, years: range) -> list[date]:
    """The days on which the zone's offset changes."""
    tz = ZoneInfo(zone)
    days = (
        date(years.start, 1, 1) + timedelta(days=k)
        for k in range((date(years.stop, 1, 1) - date(years.start, 1, 1)).days)
    )
    return [
        d
        for d in days
        if datetime.combine(d, time(), tz).utcoffset() != datetime.combine(d, time(23, 59), tz).utcoffset()
    ]


CLOCK_CHANGES = [(zone, day) for zone in ZONES for day in clock_changes(zone, range(2024, 2031))]


@st.composite
def pattern_rules(draw: st.DrawFn) -> dict[str, Any]:
    frequency = draw(st.sampled_from(["daily", "weekly", "monthly", "yearly"]))
    fields: dict[str, Any] = {
        "trigger": "fixed",
        "frequency": frequency,
        "interval": draw(st.integers(1, 5)),
        "starts_on": draw(starts).isoformat(),
        "time": draw(st.none() | st.times().map(lambda t: t.strftime("%H:%M"))),
        "timezone": draw(st.sampled_from(ZONES)),
    }
    if frequency == "weekly":
        fields["weekdays"] = draw(st.lists(st.integers(0, 6), unique=True, max_size=7))
    return clean_rule(fields)


def add_months(anchor: date, months: int) -> date:
    year, month = anchor.year + (anchor.month - 1 + months) // 12, (anchor.month - 1 + months) % 12 + 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def pattern(rule: dict[str, Any]) -> Iterator[date]:
    """The dates of the pattern in order, listed from its definition, up to the last date a run can have."""
    return itertools.takewhile(lambda d: d <= LAST_DUE, _pattern(rule))


def _pattern(rule: dict[str, Any]) -> Iterator[date]:
    start, interval = date.fromisoformat(rule["starts_on"]), rule["interval"]
    if rule["frequency"] == "daily":
        yield from (start + timedelta(days=interval * k) for k in itertools.count())
    elif rule["frequency"] in ("monthly", "yearly"):
        months = interval * (12 if rule["frequency"] == "yearly" else 1)
        yield from (add_months(start, months * k) for k in itertools.count())
    else:
        weekdays = set(rule["weekdays"] or [start.weekday()])
        first_monday = start - timedelta(days=start.weekday())
        for day in (start + timedelta(days=k) for k in itertools.count()):
            if day.weekday() in weekdays and (day - first_monday).days // 7 % interval == 0:
                yield day


def listed(rule: dict[str, Any], count: int) -> list[date]:
    return list(itertools.islice(pattern(rule), count))


def series(rule: dict[str, Any], count: int) -> list[date]:
    day = first_due(rule, date.fromisoformat(rule["starts_on"]))
    days = []
    while day is not None and len(days) < count:
        days.append(day)
        day = next_day(rule, day)
    return days


@given(pattern_rules())
def test_a_series_is_its_pattern_in_order(rule):
    assert series(rule, SERIES) == listed(rule, SERIES)


@given(pattern_rules(), st.integers(0, 2000))
def test_the_first_date_from_any_day_is_the_next_one_of_the_pattern(rule, offset):
    day = date.fromisoformat(rule["starts_on"]) + timedelta(days=offset)
    assert first_due(rule, day) == next((d for d in pattern(rule) if d >= day), None)


@given(pattern_rules(), st.integers(0, SERIES - 1), st.integers(0, 400))
def test_closing_a_run_late_skips_the_dates_that_passed(rule, index, late):
    rule = {**rule, "trigger": "after_completion", "basis": "due"}
    dates = listed(rule, SERIES)
    assume(index < len(dates))  # a series that reaches LAST_DUE is shorter
    due = dates[index]
    closed = due + timedelta(days=late)
    assert next_due(rule, due, closed) == next((d for d in pattern(rule) if d > due and d >= closed), None)


@st.composite
def rules_on_clock_changes(draw: st.DrawFn) -> dict[str, Any]:
    """Daily rules that start on a day the clocks change, at a time near the change."""
    zone, day = draw(st.sampled_from(CLOCK_CHANGES))
    at = time(draw(st.integers(0, 3)), draw(st.sampled_from([0, 15, 30, 45])))
    return clean_rule(
        {
            "trigger": "fixed",
            "frequency": "daily",
            "starts_on": day.isoformat(),
            "time": at.strftime("%H:%M"),
            "timezone": zone,
        }
    )


@given(pattern_rules() | rules_on_clock_changes())
def test_every_run_falls_on_its_date_and_time_across_daylight_saving(rule):
    zone = ZoneInfo(rule["timezone"])
    wanted = time.fromisoformat(rule["time"]) if rule["time"] else time()
    instants = [instant_of(rule, day) for day in series(rule, SERIES)]
    assert instants == sorted(set(instants))
    for day, at in zip(series(rule, SERIES), instants, strict=True):
        assert local_day(rule, at) == day
        local = at.astimezone(zone).replace(tzinfo=None)
        asked = datetime.combine(day, wanted)
        exists = asked.replace(tzinfo=zone).astimezone(UTC).astimezone(zone).replace(tzinfo=None) == asked
        if exists:  # a time that happens twice (fall back) is taken the first time
            assert local == asked
            assert at == asked.replace(tzinfo=zone, fold=0).astimezone(UTC)
        else:  # a time skipped by spring forward falls after the gap, at most an hour later
            assert asked < local <= asked + timedelta(hours=1)


@given(
    st.sampled_from(CRONS),
    st.sampled_from(CLOCK_CHANGES).flatmap(
        lambda change: st.tuples(
            st.just(change[0]),
            st.integers(-48, 24).map(lambda h: datetime.combine(change[1], time(), UTC) + timedelta(hours=h)),
        )
    ),
)
def test_cron_runs_come_in_order_and_never_twice_at_one_local_time(expr, zone_and_now):
    zone, now = zone_and_now
    rule = clean_rule({"trigger": "fixed", "kind": "cron", "expr": expr, "starts_on": "2020-01-01", "timezone": zone})
    at = first_instant(rule, now)
    assert at is not None and at >= now
    seen = []
    for _ in range(20):
        nxt = next_instant(rule, at)
        assert nxt is not None and nxt > at
        seen.append(at.astimezone(ZoneInfo(zone)).replace(tzinfo=None))
        at = nxt
    assert len(seen) == len(set(seen))
