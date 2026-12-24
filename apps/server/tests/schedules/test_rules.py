"""Rules of schedules: validation and due dates (pure functions)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from orylunex.schedules.rules import (
    MAX_CRON_LENGTH,
    MAX_INTERVAL,
    MAX_RUNS,
    MAX_SPAN_DAYS,
    clean_cron,
    clean_rule,
    first_due,
    first_instant,
    first_occurrence,
    has_time,
    instant_of,
    latest_passed,
    local_day,
    next_day,
    next_due,
    next_instant,
    preview,
    run_day,
    start_of,
)

D = date


def rule(starts_on, **fields):
    return clean_rule({"trigger": "after_completion", "frequency": "daily", "starts_on": starts_on, **fields})


# ---------------- validation ----------------


def test_clean_rule_fills_defaults():
    assert rule(D(2026, 1, 5), interval=2) == {
        "trigger": "after_completion",
        "kind": "rule",
        "frequency": "daily",
        "interval": 2,
        "weekdays": [],
        "basis": "due",
        "starts_on": "2026-01-05",
        "until": None,
        "max_runs": None,
        "span_days": 0,
    }


def test_clean_rule_accepts_dates_as_strings_and_is_idempotent():
    cleaned = rule("2026-01-05", until="2026-02-01", max_runs=3)
    assert clean_rule(cleaned) == cleaned


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"frequency": "hourly"}, "frequency"),
        ({"interval": 0}, "interval"),
        ({"interval": MAX_INTERVAL + 1}, "interval"),
        ({"interval": True}, "interval"),
        ({"interval": "2"}, "interval"),
        ({"basis": "start"}, "basis"),
        ({"weekdays": [0]}, "weekly"),
        ({"frequency": "weekly", "weekdays": [7]}, "weekdays"),
        ({"frequency": "weekly", "weekdays": [1, 1]}, "duplicates"),
        ({"frequency": "weekly", "weekdays": "1"}, "weekdays"),
        ({"frequency": "weekly", "weekdays": [1], "basis": "completion"}, "completion"),
        ({"until": D(2025, 12, 31)}, "until"),
        ({"until": "2026-13-01"}, "until"),
        ({"until": "2026-1-1"}, "until"),
        ({"max_runs": 0}, "max_runs"),
        ({"max_runs": MAX_RUNS + 1}, "max_runs"),
        ({"span_days": -1}, "span_days"),
        ({"span_days": MAX_SPAN_DAYS + 1}, "span_days"),
        ({"kind": "cron"}, "trigger 'fixed'"),
        ({"kind": "interval"}, "kind"),
        ({"trigger": "fixed"}, "timezone"),  # a fixed rule needs a time zone
        ({"trigger": "fixed", "timezone": "Factory"}, "timezone"),  # tzdata's placeholder, which browsers refuse
        ({"time": "08:00"}, "Unknown"),
        ({"trigger": "sometimes"}, "trigger"),
        ({"starts_on": None}, "starts_on is required"),
        ({"starts_on": 20260101}, "starts_on"),
    ],
)
def test_clean_rule_rejects(fields, message):
    with pytest.raises(ValueError, match=message):
        clean_rule({"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-01-01", **fields})


def test_rule_must_be_an_object():
    with pytest.raises(ValueError, match="object"):
        clean_rule(["daily"])


def test_until_is_checked_against_the_first_run_not_the_start():
    # Weekly on Fridays from Monday Mar 9: the first run is Friday Mar 13.
    fields = {"frequency": "weekly", "weekdays": [4]}
    with pytest.raises(ValueError, match="until"):
        rule(D(2026, 3, 9), until=D(2026, 3, 12), **fields)
    assert rule(D(2026, 3, 9), until=D(2026, 3, 13), **fields)["until"] == "2026-03-13"


# ---------------- first run ----------------


@pytest.mark.parametrize(
    "fields, on_or_after, expected",
    [
        ({}, D(2026, 3, 9), D(2026, 3, 9)),
        ({}, D(2026, 3, 1), D(2026, 3, 9)),  # never before starts_on
        ({"interval": 3}, D(2026, 3, 13), D(2026, 3, 15)),  # on the pattern from starts_on
        ({"frequency": "weekly", "weekdays": [2, 4]}, D(2026, 3, 9), D(2026, 3, 11)),
        ({"frequency": "monthly"}, D(2026, 3, 10), D(2026, 4, 9)),
    ],
)
def test_first_due(fields, on_or_after, expected):
    assert first_due(rule(D(2026, 3, 9), **fields), on_or_after) == expected


def test_first_due_past_until_is_none():
    assert first_due(rule(D(2026, 3, 9), until=D(2026, 3, 20)), D(2026, 3, 21)) is None


def test_start_of_a_run():
    assert start_of(rule(D(2026, 3, 9)), D(2026, 3, 9)) is None
    assert start_of(rule(D(2026, 3, 9), span_days=2), D(2026, 3, 9)) == D(2026, 3, 7)


# ---------------- next run: basis "due" ----------------


@pytest.mark.parametrize(
    "fields, due, expected",
    [
        ({"frequency": "daily"}, D(2026, 3, 10), D(2026, 3, 11)),
        ({"frequency": "daily", "interval": 3}, D(2026, 3, 10), D(2026, 3, 13)),
        ({"frequency": "weekly"}, D(2026, 3, 10), D(2026, 3, 17)),
        ({"frequency": "weekly", "interval": 2}, D(2026, 3, 10), D(2026, 3, 24)),
        ({"frequency": "monthly"}, D(2026, 3, 10), D(2026, 4, 10)),
        ({"frequency": "monthly", "interval": 3}, D(2026, 11, 15), D(2027, 2, 15)),
        ({"frequency": "yearly"}, D(2026, 3, 10), D(2027, 3, 10)),
    ],
)
def test_next_due_simple(fields, due, expected):
    assert next_due(rule(due, **fields), due, closed_on=due) == expected


def test_monthly_keeps_the_anchor_day():
    r = rule(D(2026, 1, 31), frequency="monthly")
    feb = next_due(r, D(2026, 1, 31), D(2026, 1, 31))
    mar = next_due(r, feb, feb)
    assert (feb, mar) == (D(2026, 2, 28), D(2026, 3, 31))
    assert next_due(r, D(2028, 1, 31), D(2028, 1, 31)) == D(2028, 2, 29)  # leap year


def test_yearly_from_leap_day():
    r = rule(D(2028, 2, 29), frequency="yearly")
    assert next_due(r, D(2028, 2, 29), D(2028, 2, 29)) == D(2029, 2, 28)
    assert next_due(r, D(2031, 2, 28), D(2031, 2, 28)) == D(2032, 2, 29)


def test_weekly_on_several_weekdays():
    r = rule(D(2026, 3, 9), frequency="weekly", weekdays=[0, 3])  # Monday
    assert next_due(r, D(2026, 3, 9), D(2026, 3, 9)) == D(2026, 3, 12)  # Thursday
    assert next_due(r, D(2026, 3, 12), D(2026, 3, 12)) == D(2026, 3, 16)  # next Monday


def test_every_two_weeks_on_weekdays_skips_off_weeks():
    r = rule(D(2026, 3, 10), frequency="weekly", interval=2, weekdays=[1, 4])  # Tuesday
    assert next_due(r, D(2026, 3, 10), D(2026, 3, 10)) == D(2026, 3, 13)  # Friday, same week
    assert next_due(r, D(2026, 3, 13), D(2026, 3, 13)) == D(2026, 3, 24)  # Tuesday two weeks later


def test_late_run_skips_dates_that_passed():
    r = rule(D(2026, 3, 1))
    assert next_due(r, D(2026, 3, 1), closed_on=D(2026, 3, 10)) == D(2026, 3, 10)
    weekly = rule(D(2026, 3, 2), frequency="weekly")
    assert next_due(weekly, D(2026, 3, 2), closed_on=D(2026, 3, 20)) == D(2026, 3, 23)


def test_closing_early_moves_to_the_next_date_after_due():
    r = rule(D(2026, 3, 20), frequency="weekly")
    assert next_due(r, D(2026, 3, 20), closed_on=D(2026, 3, 1)) == D(2026, 3, 27)


# ---------------- basis "completion" ----------------


@pytest.mark.parametrize(
    "frequency, interval, expected",
    [
        ("daily", 2, D(2026, 3, 22)),
        ("weekly", 1, D(2026, 3, 27)),
        ("monthly", 1, D(2026, 4, 20)),
        ("yearly", 1, D(2027, 3, 20)),
    ],
)
def test_completion_basis(frequency, interval, expected):
    r = rule(D(2026, 3, 1), frequency=frequency, interval=interval, basis="completion")
    assert next_due(r, D(2026, 3, 1), closed_on=D(2026, 3, 20)) == expected


def test_completion_basis_clamps_month_end():
    r = rule(D(2026, 1, 1), frequency="monthly", basis="completion")
    assert next_due(r, D(2026, 1, 1), closed_on=D(2026, 1, 31)) == D(2026, 2, 28)


# ---------------- end of series ----------------


def test_until_ends_the_series():
    r = rule(D(2026, 3, 10), frequency="weekly", until=D(2026, 3, 20))
    assert next_due(r, D(2026, 3, 10), D(2026, 3, 10)) == D(2026, 3, 17)
    assert next_due(r, D(2026, 3, 17), D(2026, 3, 17)) is None


def test_far_future_dates_end_the_series_instead_of_crashing():
    r = rule(D(9800, 1, 1), frequency="yearly", interval=365)
    assert next_due(r, D(9800, 1, 1), D(9800, 1, 1)) is None
    assert first_due(r, D(9999, 12, 31)) is None


# ---------------- fixed rules ----------------


def fixed(starts_on="2026-12-10", **fields):
    return clean_rule(
        {"trigger": "fixed", "frequency": "daily", "starts_on": starts_on, "timezone": "Asia/Ho_Chi_Minh", **fields}
    )


def test_fixed_rule_defaults():
    assert fixed(time="08:00") == {
        "trigger": "fixed",
        "kind": "rule",
        "frequency": "daily",
        "interval": 1,
        "weekdays": [],
        "starts_on": "2026-12-10",
        "until": None,
        "max_runs": None,
        "span_days": 0,
        "time": "08:00",
        "timezone": "Asia/Ho_Chi_Minh",
        "missed": "skip",
    }
    assert fixed()["time"] is None
    assert clean_rule(fixed(time="08:00", missed="stack")) == fixed(time="08:00", missed="stack")


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"timezone": None}, "timezone"),
        ({"timezone": "Mars/Olympus"}, "timezone"),
        ({"timezone": "../../etc/passwd"}, "timezone"),
        ({"timezone": "/usr/share/zoneinfo/UTC"}, "timezone"),
        ({"timezone": "x" * 100}, "timezone"),
        ({"timezone": 7}, "timezone"),
        ({"time": "24:00"}, "time"),
        ({"time": "8:00"}, "time"),
        ({"time": "08:00:00"}, "time"),
        ({"time": 800}, "time"),
        ({"missed": "queue"}, "missed"),
        ({"basis": "due"}, "Unknown"),
    ],
)
def test_fixed_rule_rejects(fields, message):
    with pytest.raises(ValueError, match=message):
        fixed(**fields)


def test_instant_is_local_time_in_utc():
    assert instant_of(fixed(time="08:00"), D(2026, 12, 11)) == datetime(2026, 12, 11, 1, 0, tzinfo=UTC)
    assert instant_of(fixed(), D(2026, 12, 11)) == datetime(2026, 12, 10, 17, 0, tzinfo=UTC)  # local midnight


def test_due_is_the_local_date():
    auckland = fixed(time="08:00", timezone="Pacific/Auckland")
    at = instant_of(auckland, D(2026, 12, 11))
    assert (at.date(), local_day(auckland, at)) == (D(2026, 12, 10), D(2026, 12, 11))


def test_time_in_the_spring_forward_gap_runs_at_the_same_offset_after_it():
    rule = fixed(starts_on="2027-03-13", time="02:30", timezone="America/New_York")
    assert [instant_of(rule, D(2027, 3, d)).isoformat() for d in (13, 14, 15)] == [
        "2027-03-13T07:30:00+00:00",  # 02:30 EST
        "2027-03-14T07:30:00+00:00",  # 02:30 does not exist: 03:30 EDT
        "2027-03-15T06:30:00+00:00",  # 02:30 EDT
    ]


def test_time_that_happens_twice_runs_the_first_time():
    rule = fixed(starts_on="2026-10-31", time="01:30", timezone="America/New_York")
    assert instant_of(rule, D(2026, 11, 1)) == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)  # 01:30 EDT


@pytest.mark.parametrize(
    "fields, now, expected",
    [
        ({"time": "20:00"}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), D(2026, 12, 10)),  # 16:00 local: later today
        ({"time": "08:00"}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), D(2026, 12, 11)),  # 08:00 passed: tomorrow
        ({"time": "16:00"}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), D(2026, 12, 10)),  # exactly now
        ({}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), D(2026, 12, 10)),  # date only: today
        ({"starts_on": "2026-12-20"}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), D(2026, 12, 20)),
        ({"until": "2026-12-10", "time": "08:00"}, datetime(2026, 12, 10, 9, 0, tzinfo=UTC), None),
    ],
)
def test_first_occurrence(fields, now, expected):
    assert first_occurrence(fixed(**fields), now) == expected


def test_next_day_stops_at_until():
    rule = fixed(until="2026-12-11")
    assert (next_day(rule, D(2026, 12, 10)), next_day(rule, D(2026, 12, 11))) == (D(2026, 12, 11), None)


def test_preview_fixed():
    shown = preview(
        fixed(time="08:00", frequency="weekly", weekdays=[0, 3]), datetime(2026, 12, 10, 9, 0, tzinfo=UTC), 3
    )
    assert shown == [
        {"due": "2026-12-14", "at": "2026-12-14T01:00:00+00:00", "local": "2026-12-14T08:00:00+07:00"},
        {"due": "2026-12-17", "at": "2026-12-17T01:00:00+00:00", "local": "2026-12-17T08:00:00+07:00"},
        {"due": "2026-12-21", "at": "2026-12-21T01:00:00+00:00", "local": "2026-12-21T08:00:00+07:00"},
    ]


def test_preview_after_completion_and_max_runs():
    shown = preview(rule(D(2026, 12, 7), frequency="weekly", max_runs=2), datetime(2026, 12, 10, 9, 0, tzinfo=UTC), 5)
    assert shown == [{"due": "2026-12-07", "at": None, "local": None}, {"due": "2026-12-14", "at": None, "local": None}]


# ---------------- cron rules ----------------


def cron(expr, starts_on="2026-12-10", timezone="Asia/Ho_Chi_Minh", **fields):
    return clean_rule(
        {"trigger": "fixed", "kind": "cron", "expr": expr, "starts_on": starts_on, "timezone": timezone, **fields}
    )


def instants(rule, now, count):
    result, at = [], first_instant(rule, now)
    while at is not None and len(result) < count:
        result.append(at.isoformat())
        at = next_instant(rule, at)
    return result


def test_cron_rule_defaults():
    assert cron("  0 9  * * MON-FRI ") == {
        "trigger": "fixed",
        "kind": "cron",
        "expr": "0 9 * * mon-fri",
        "starts_on": "2026-12-10",
        "until": None,
        "max_runs": None,
        "span_days": 0,
        "timezone": "Asia/Ho_Chi_Minh",
        "missed": "skip",
    }
    assert clean_rule(cron("0 9 * * 1", missed="stack")) == cron("0 9 * * 1", missed="stack")
    assert has_time(cron("0 9 * * *")) and has_time(fixed(time="08:00")) and not has_time(fixed())


@pytest.mark.parametrize(
    "expr",
    [
        "*/15 * * * *",  # exactly the minimum
        "0,45 * * * *",  # 45 within the hour, 15 across it
        "50 23 * * *",
        "0 9 1,15 jan-jun *",
        "30 8 * * mon,wed,fri",
        "0 0 29 2 *",  # leap years only
        "0 9 * * 7",  # 7 is Sunday, as 0
        "0 9 * * fri-mon",  # a range can wrap around: Friday to Monday
    ],
)
def test_cron_accepts(expr):
    assert cron(expr)["expr"] == expr


@pytest.mark.parametrize(
    "expr, message",
    [
        (None, "required"),
        ("", "required"),
        (15, "required"),
        ("0 9 * *", "five fields"),
        ("0 0 9 * * *", "five fields"),  # no seconds field
        ("@daily", "five fields"),
        ("0 9 L * *", "only use"),
        ("0 9 15W * *", "only use"),
        ("0 9 * * 1#2", "only use"),
        ("0 9 ? * *", "only use"),
        ("H 9 * * *", "only use"),
        ("0 9 * * monday", "only use"),
        ("0 9 * jan-mon *", "only use"),  # a weekday name in the month field
        ("61 * * * *", "not a valid"),
        ("0 24 * * *", "not a valid"),
        ("0 9 * 13 *", "not a valid"),
        ("* * * * *", "15 minutes"),
        ("*/5 * * * *", "15 minutes"),
        ("0,10 * * * *", "15 minutes"),
        ("0,50 * * * *", "15 minutes"),  # 50 → 0 of the next hour is 10 minutes
        ("0,55 0,23 * * *", "15 minutes"),  # 23:55 → 00:00
        ("0 0 30 2 *", "never matches"),
        ("0 0 31 4,6,9,11 *", "never matches"),
    ],
)
def test_cron_rejects(expr, message):
    with pytest.raises(ValueError, match=message):
        cron(expr)


def test_cron_long_expression_is_rejected_before_parsing():
    with pytest.raises(ValueError, match=f"at most {MAX_CRON_LENGTH}"):
        clean_cron("0 9 * * " + ",".join(["1"] * 60))


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"frequency": "daily"}, "Unknown"),
        ({"time": "08:00"}, "Unknown"),
        ({"basis": "due"}, "Unknown"),
        ({"timezone": "../../etc/passwd"}, "timezone"),
        ({"missed": "queue"}, "missed"),
        ({"until": "2026-12-11"}, "until must be on or after the first run"),  # first run: Monday Dec 14
        ({"max_runs": 0}, "max_runs"),
    ],
)
def test_cron_rule_rejects(fields, message):
    with pytest.raises(ValueError, match=message):
        cron("0 9 * * mon", **fields)


def test_cron_instants_are_local_times_in_utc():
    rule = cron("0 9,17 * * mon-fri")
    assert instants(rule, datetime(2026, 12, 11, 3, 0, tzinfo=UTC), 4) == [  # Friday 10:00 local
        "2026-12-11T10:00:00+00:00",  # Friday 17:00
        "2026-12-14T02:00:00+00:00",  # Monday 09:00
        "2026-12-14T10:00:00+00:00",
        "2026-12-15T02:00:00+00:00",
    ]


def test_cron_first_instant_includes_now_and_starts_on_starts_at_local_midnight():
    rule = cron("0 0,9 * * *", starts_on="2026-12-20")
    assert first_instant(rule, datetime(2026, 12, 10, tzinfo=UTC)) == datetime(2026, 12, 19, 17, 0, tzinfo=UTC)
    rule = cron("0 9 * * *")
    assert first_instant(rule, datetime(2026, 12, 11, 2, 0, tzinfo=UTC)) == datetime(2026, 12, 11, 2, 0, tzinfo=UTC)
    assert first_instant(rule, datetime(2026, 12, 11, 2, 0, 1, tzinfo=UTC)) == datetime(2026, 12, 12, 2, 0, tzinfo=UTC)
    assert next_instant(rule, datetime(2026, 12, 11, 2, 0, tzinfo=UTC)) == datetime(2026, 12, 12, 2, 0, tzinfo=UTC)


def test_cron_due_is_the_local_date():
    rule = cron("30 6 * * *", timezone="Pacific/Auckland")
    at = first_instant(rule, datetime(2026, 12, 10, tzinfo=UTC))
    assert (at, local_day(rule, at)) == (datetime(2026, 12, 10, 17, 30, tzinfo=UTC), D(2026, 12, 11))


def test_cron_stops_at_until_by_local_date():
    rule = cron("0 23 * * *", until="2026-12-11")  # 23:00 local is 16:00 UTC the same day
    assert instants(rule, datetime(2026, 12, 10, tzinfo=UTC), 5) == [
        "2026-12-10T16:00:00+00:00",
        "2026-12-11T16:00:00+00:00",
    ]


def test_cron_spring_forward_gap():
    rule = cron("*/15 * * * *", starts_on="2027-03-14", timezone="America/New_York")
    assert instants(rule, datetime(2027, 3, 14, 6, 30, tzinfo=UTC), 5) == [
        "2027-03-14T06:30:00+00:00",  # 01:30 EST
        "2027-03-14T06:45:00+00:00",  # 01:45 EST
        "2027-03-14T07:00:00+00:00",  # 03:00 EDT: 02:00 to 02:45 do not exist, and are not run twice
        "2027-03-14T07:15:00+00:00",
        "2027-03-14T07:30:00+00:00",
    ]
    daily = cron("30 2 * * *", starts_on="2027-03-13", timezone="America/New_York")
    assert instants(daily, datetime(2027, 3, 13, tzinfo=UTC), 3) == [
        "2027-03-13T07:30:00+00:00",  # 02:30 EST
        "2027-03-14T07:30:00+00:00",  # 03:30 EDT, the same offset after the gap
        "2027-03-15T06:30:00+00:00",  # 02:30 EDT
    ]


def test_cron_fall_back_overlap_runs_once():
    rule = cron("*/30 * * * *", starts_on="2027-11-07", timezone="America/New_York")
    assert instants(rule, datetime(2027, 11, 7, 5, 0, tzinfo=UTC), 4) == [
        "2027-11-07T05:00:00+00:00",  # 01:00 EDT
        "2027-11-07T05:30:00+00:00",  # 01:30 EDT
        "2027-11-07T07:00:00+00:00",  # 02:00 EST: 01:00 and 01:30 EST are not run again
        "2027-11-07T07:30:00+00:00",
    ]
    # From inside the second 01:xx, the next run is after the overlap.
    assert first_instant(rule, datetime(2027, 11, 7, 6, 10, tzinfo=UTC)) == datetime(2027, 11, 7, 7, 0, tzinfo=UTC)


def test_cron_ends_past_year_9999():
    rule = cron("0 0 1 1 *")
    assert next_instant(rule, datetime(9999, 1, 1, tzinfo=UTC)) is None
    with pytest.raises(ValueError, match="no run after starts_on"):
        cron("0 0 1 1 *", starts_on="9999-06-01")


def test_preview_cron():
    shown = preview(cron("0 9 * * mon", max_runs=2), datetime(2026, 12, 10, tzinfo=UTC), 5)
    assert shown == [
        {"due": "2026-12-14", "at": "2026-12-14T02:00:00+00:00", "local": "2026-12-14T09:00:00+07:00"},
        {"due": "2026-12-21", "at": "2026-12-21T02:00:00+00:00", "local": "2026-12-21T09:00:00+07:00"},
    ]


@pytest.mark.parametrize("fields", [{"time": "08:00"}, {}])
def test_next_instant_of_a_pattern_rule(fields):
    rule = fixed(**fields)
    at = first_instant(rule, datetime(2026, 12, 10, 0, 30, tzinfo=UTC))
    assert local_day(rule, next_instant(rule, at)) == D(2026, 12, 11)
    assert next_instant(fixed(until="2026-12-10", **fields), at) is None
    assert (
        first_instant(fixed(until="2026-12-09", starts_on="2026-12-01", **fields), datetime(2026, 12, 10, tzinfo=UTC))
        is None
    )


# ---------------- report fixes ----------------


def test_cron_runs_stay_15_minutes_apart_across_a_clock_change():
    cron = {"trigger": "fixed", "kind": "cron", "starts_on": "2027-01-01"}
    # In New York 02:00 becomes 03:00 on Mar 14, 2027: 01:50 and 03:00 are then 10 minutes apart.
    with pytest.raises(ValueError, match="clock moves forward"):
        clean_rule({**cron, "expr": "0,50 1,3 * * *", "timezone": "America/New_York"})
    assert clean_rule({**cron, "expr": "0,50 1,3 * * *", "timezone": "Asia/Ho_Chi_Minh"})  # no clock change
    assert clean_rule({**cron, "expr": "*/15 * * * *", "timezone": "America/New_York"})
    assert clean_rule({**cron, "expr": "10,55 1,3 * * *", "timezone": "America/New_York"})  # 01:55 → 03:10


def test_weekly_interval_counts_weeks_from_the_orgs_first_day():
    # Every 2 weeks on Monday and Sunday from Monday Jan 4, 2027.
    weekly = rule(D(2027, 1, 4), frequency="weekly", interval=2, weekdays=[0, 6])

    def series(week_start):
        days, day = [], first_due({**weekly, "week_start": week_start}, D(2027, 1, 4))
        while len(days) < 4:
            days.append(day)
            day = next_day({**weekly, "week_start": week_start}, day)
        return days

    assert series(0) == [D(2027, 1, 4), D(2027, 1, 10), D(2027, 1, 18), D(2027, 1, 24)]  # weeks from Monday
    assert series(6) == [D(2027, 1, 4), D(2027, 1, 17), D(2027, 1, 18), D(2027, 1, 31)]  # weeks from Sunday


def test_no_date_past_2100_is_due():
    assert next_due(rule(D(2026, 1, 1), frequency="yearly", interval=50), D(2076, 1, 1), D(2076, 1, 1)) is None
    yearly = rule(D(2026, 1, 1), frequency="yearly", interval=50, basis="completion")
    assert next_due(yearly, D(2076, 1, 1), D(2076, 1, 1)) is None
    daily = clean_rule({"trigger": "fixed", "frequency": "daily", "starts_on": "2100-12-30", "timezone": "UTC"})
    assert next_day(daily, D(2100, 12, 31)) is None


def test_a_time_skipped_past_midnight_keeps_its_date():
    nuuk = clean_rule(
        {
            "trigger": "fixed",
            "frequency": "daily",
            "starts_on": "2027-03-25",
            "time": "23:30",
            "timezone": "America/Nuuk",
        }
    )
    at = instant_of(nuuk, D(2027, 3, 27))  # 23:00 → 00:00: 23:30 falls at 00:30 on Mar 28
    assert (local_day(nuuk, at), run_day(nuuk, at)) == (D(2027, 3, 28), D(2027, 3, 27))
    assert next_instant(nuuk, at) == instant_of(nuuk, D(2027, 3, 28))
    assert [p["due"] for p in preview(nuuk, datetime(2027, 3, 28, tzinfo=UTC), 2)] == ["2027-03-27", "2027-03-28"]


NUUK = {"trigger": "fixed", "starts_on": "2027-03-25", "timezone": "America/Nuuk"}


@pytest.mark.parametrize(
    ("rule", "dues"),
    [
        ({"frequency": "daily"}, ["2027-03-26", "2027-03-27", "2027-03-28", "2027-03-29"]),
        ({"frequency": "daily", "time": "00:00"}, ["2027-03-26", "2027-03-27", "2027-03-28", "2027-03-29"]),
        ({"frequency": "daily", "time": "00:30"}, ["2027-03-26", "2027-03-27", "2027-03-28", "2027-03-29"]),
        ({"frequency": "weekly", "weekdays": [6]}, ["2027-03-28", "2027-04-04", "2027-04-11", "2027-04-18"]),
        ({"kind": "cron", "expr": "15 0 28 * *"}, ["2027-03-28", "2027-04-28", "2027-05-28", "2027-06-28"]),
        ({"kind": "cron", "expr": "15 23 27 * *"}, ["2027-03-27", "2027-04-27", "2027-05-27", "2027-06-27"]),
    ],
    ids=["date only", "at midnight", "after midnight", "weekly", "cron after the gap", "cron in the gap"],
)
def test_a_run_just_after_a_gap_over_midnight_is_of_its_own_date(rule, dues):
    # The clock jumps from 23:00 on Mar 27 to 00:00 on Mar 28: 00:00 is also when 23:00 falls.
    rule = clean_rule({**NUUK, **rule})
    shown = preview(rule, datetime(2027, 3, 26, 2, tzinfo=UTC), 4)  # local midnight
    assert [p["due"] for p in shown] == dues
    assert [p["at"] for p in shown] == sorted({p["at"] for p in shown})


def test_a_run_moved_past_midnight_has_not_passed_until_it_comes():
    nuuk = clean_rule({**NUUK, "frequency": "weekly", "weekdays": [5], "time": "23:30"})
    now = datetime(2027, 3, 28, 1, 10, tzinfo=UTC)  # 00:10: the run of Saturday Mar 27 comes at 00:30
    assert first_instant(nuuk, now) == instant_of(nuuk, D(2027, 3, 27))


def test_the_run_after_a_date_the_clock_skipped_is_later():
    # Samoa had no Dec 30, 2011: its run falls at the instant of the run of Dec 31.
    samoa = clean_rule(
        {**NUUK, "timezone": "Pacific/Apia", "starts_on": "2011-12-28", "frequency": "daily", "time": "08:00"}
    )
    at, seen = instant_of(samoa, D(2011, 12, 29)), []
    for _ in range(3):
        seen.append(at)
        at = next_instant(samoa, at)
    assert seen == sorted(set(seen))
    assert local_day(samoa, at) == D(2012, 1, 2)


def test_every_cron_time_that_the_clock_skips_runs_after_the_gap():
    """02:00 becomes 03:00 in Paris on Mar 28: the four quarters of that hour each move by an hour."""
    rule = cron("*/15 2 * * *", starts_on="2027-03-28", timezone="Europe/Paris")
    first = datetime(2027, 3, 28, 1, 0, tzinfo=UTC)
    quarters = [first + timedelta(minutes=15 * n) for n in range(4)]
    found = [first_instant(rule, first)]
    for _ in range(4):
        found.append(next_instant(rule, found[-1]))
    assert found == [*quarters, datetime(2027, 3, 29, 0, 0, tzinfo=UTC)]
    assert latest_passed(rule, first, quarters[2] + timedelta(minutes=5)) == (quarters[2], quarters[3])


def test_a_cron_time_right_after_a_gap_runs_once():
    rule = cron("0,30 * * * *", starts_on="2027-03-28", timezone="Europe/Paris")
    at, found = datetime(2027, 3, 28, 0, 30, tzinfo=UTC), []
    for _ in range(4):
        found.append(at := next_instant(rule, at))
    assert [f.strftime("%H:%M") for f in found] == ["01:00", "01:30", "02:00", "02:30"]
