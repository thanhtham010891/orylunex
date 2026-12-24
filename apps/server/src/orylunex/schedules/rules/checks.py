"""Validation of schedule rules and time zones (see the package docstring)."""

import itertools
import re
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

from croniter import CroniterBadDateError, CroniterError, croniter

from orylunex.core.errors import InvalidError
from orylunex.schedules.rules.dates import _cron_next, _localize, first_due, local_day

TRIGGERS = ("fixed", "after_completion")
MISSED_POLICIES = ("skip", "stack")
FREQUENCIES = ("daily", "weekly", "monthly", "yearly")
BASES = ("due", "completion")
MAX_INTERVAL = 365
MAX_RUNS = 1000
MAX_SPAN_DAYS = 365
COMMON_FIELDS = {"trigger", "kind", "frequency", "interval", "weekdays", "starts_on", "until", "max_runs", "span_days"}
TRIGGER_FIELDS = {"after_completion": {"basis"}, "fixed": {"time", "timezone", "missed"}}
TIME_PATTERN = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
MAX_TIMEZONE_LENGTH = 64
KINDS = ("rule", "cron")
CRON_FIELDS = {"trigger", "kind", "expr", "starts_on", "until", "max_runs", "span_days", "timezone", "missed"}
MAX_CRON_LENGTH = 100
MIN_CRON_GAP_MINUTES = 15
_CRON_NAMES = (
    (),
    (),
    (),
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
    ("mon", "tue", "wed", "thu", "fri", "sat", "sun"),
)


def _int(rule: dict[str, Any], name: str, default: int | None, low: int, high: int) -> int | None:
    value = rule.get(name, default)
    if value is None and default is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise InvalidError(f"{name} must be an integer between {low} and {high}")
    return value


def _date(rule: dict[str, Any], name: str) -> date:
    """A date field of the rule; for an optional one, check that it is not None first."""
    value = rule.get(name)
    if value is None:
        raise InvalidError(f"{name} is required")
    if isinstance(value, date):
        return value
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise InvalidError(f"{name} must be a date in YYYY-MM-DD format")


@lru_cache(maxsize=1)
def _known_timezones() -> frozenset[str]:
    # "Factory" is tzdata's placeholder for a machine whose zone is not set: not a place, and browsers refuse it.
    return frozenset(available_timezones() - {"Factory"})


def clean_timezone(value: object) -> str:
    """An IANA zone name known to this system (no file paths, no POSIX TZ strings)."""
    if not isinstance(value, str) or len(value) > MAX_TIMEZONE_LENGTH or value not in _known_timezones():
        raise InvalidError("timezone must be an IANA time zone name, e.g. 'Asia/Ho_Chi_Minh'")
    return value


def clean_rule(rule: dict[str, Any], week_start: int = 0) -> dict[str, Any]:
    """Validate a rule and return it in stored form (defaults filled in, dates as strings). `week_start` is the
    org's first day of the week, from which a weekly rule counts its weeks (it is not stored)."""
    if not isinstance(rule, dict):
        raise InvalidError("rule must be an object")
    trigger = rule.get("trigger")
    if trigger not in TRIGGERS:
        raise InvalidError(f"trigger must be one of: {', '.join(TRIGGERS)}")
    kind = rule.get("kind", "rule")
    if kind not in KINDS:
        raise InvalidError(f"kind must be one of: {', '.join(KINDS)}")
    if kind == "cron":
        if trigger != "fixed":
            raise InvalidError("A cron rule needs trigger 'fixed'")
        return _clean_cron(rule)
    unknown = set(rule) - COMMON_FIELDS - TRIGGER_FIELDS[trigger]
    if unknown:
        raise InvalidError(f"Unknown rule field(s) for trigger '{trigger}': {', '.join(sorted(unknown))}")

    frequency = rule.get("frequency")
    if frequency not in FREQUENCIES:
        raise InvalidError(f"frequency must be one of: {', '.join(FREQUENCIES)}")
    interval = _int(rule, "interval", 1, 1, MAX_INTERVAL)
    basis = rule.get("basis", "due") if trigger == "after_completion" else None
    if trigger == "after_completion" and basis not in BASES:
        raise InvalidError("basis must be 'due' or 'completion'")

    weekdays = rule.get("weekdays") or []
    if not isinstance(weekdays, list) or any(
        isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in weekdays
    ):
        raise InvalidError("weekdays must be a list of integers 0 (Monday) to 6 (Sunday)")
    if len(set(weekdays)) != len(weekdays):
        raise InvalidError("weekdays must not contain duplicates")
    if weekdays and frequency != "weekly":
        raise InvalidError("weekdays can only be used with a weekly frequency")
    if weekdays and basis == "completion":
        raise InvalidError("weekdays cannot be combined with basis 'completion'")

    starts_on = _date(rule, "starts_on")
    until = _date(rule, "until") if rule.get("until") is not None else None
    cleaned = {
        "trigger": trigger,
        "kind": "rule",
        "frequency": frequency,
        "interval": interval,
        "weekdays": sorted(weekdays),
        "starts_on": starts_on.isoformat(),
        "until": until.isoformat() if until else None,
        "max_runs": _int(rule, "max_runs", None, 1, MAX_RUNS),
        "span_days": _int(rule, "span_days", 0, 0, MAX_SPAN_DAYS),
    }
    if trigger == "after_completion":
        cleaned["basis"] = basis
    else:
        at = rule.get("time")
        if at is not None and (not isinstance(at, str) or not re.fullmatch(TIME_PATTERN, at)):
            raise InvalidError("time must be HH:MM (00:00 to 23:59) or null")
        cleaned.update(time=at, timezone=clean_timezone(rule.get("timezone")), missed=_missed(rule))
    first = first_due({**cleaned, "week_start": week_start}, starts_on, check_until=False) if until else None
    if until is not None and first is not None and until < first:
        raise InvalidError("until must be on or after the first run")
    return cleaned


def _missed(rule: dict[str, Any]) -> str:
    missed = rule.get("missed", "skip")
    if not isinstance(missed, str) or missed not in MISSED_POLICIES:
        raise InvalidError("missed must be 'skip' or 'stack'")
    return missed


def _cron_field_ok(text: str, names: tuple[str, ...]) -> bool:
    for name in names:
        text = text.replace(name, "0")
    return bool(re.fullmatch(r"[0-9*,/\-]+", text))


def _min_cron_gap(fields: list[list[int | str]]) -> int:
    """The shortest time in minutes between two matches of an expanded cron expression, ignoring days:
    within an hour, and from the last minute of an hour to the first of the next one when both hours match
    (23 → 0 counts, whatever the days allow)."""
    minutes = list(range(60)) if fields[0] == ["*"] else sorted(int(m) for m in fields[0])
    hours = set(range(24)) if fields[1] == ["*"] else {int(h) for h in fields[1]}
    gaps = [b - a for a, b in itertools.pairwise(minutes)]
    if any((h + 1) % 24 in hours for h in hours):
        gaps.append(60 - minutes[-1] + minutes[0])
    return min(gaps, default=24 * 60)


def _minutes_of_day(fields: list[list[int | str]]) -> list[int]:
    """The minutes of the day (0..1439) at which an expanded cron expression matches, ignoring days."""
    minutes = range(60) if fields[0] == ["*"] else sorted(int(m) for m in fields[0])
    hours = range(24) if fields[1] == ["*"] else sorted(int(h) for h in fields[1])
    return [60 * h + m for h in hours for m in minutes]


@lru_cache(maxsize=64)
def _clock_gaps(timezone: str, year: int) -> frozenset[tuple[int, int]]:
    """The times the clock jumps forward in `timezone` during `year` and the next one: (local minute of the day
    the gap starts, its length in minutes)."""
    zone = ZoneInfo(timezone)
    gaps: set[tuple[int, int]] = set()
    day = datetime(min(year, 9997), 1, 1, tzinfo=UTC)
    for _ in range(2 * 366):
        after = day + timedelta(days=1)
        old, new = day.astimezone(zone).utcoffset(), after.astimezone(zone).utcoffset()
        if old is not None and new is not None and new > old:
            low, high = day, after  # the first minute of the new offset
            while high - low > timedelta(minutes=1):
                middle = low + (high - low) / 2
                low, high = (low, middle) if middle.astimezone(zone).utcoffset() == new else (middle, high)
            start = (high + old).replace(tzinfo=None)
            gaps.add((start.hour * 60 + start.minute, int((new - old).total_seconds()) // 60))
        day = after
    return frozenset(gaps)


def _min_gap_across(minutes: list[int], gap_start: int, gap_length: int) -> int:
    """The shortest time in minutes between two runs at `minutes` of the day on the day the clock jumps forward
    by `gap_length` at `gap_start` (and the day after): a time in the gap runs at the same offset as before it,
    and a match no later than the run before it is passed over (as rules.dates._cron_from does)."""
    gap_end = gap_start + gap_length
    instants: list[int] = []
    for position in [*minutes, *(m + 24 * 60 for m in minutes)]:
        instant = position if position < gap_end else position - gap_length
        if not instants or instant > instants[-1]:
            instants.append(instant)
    return min((b - a for a, b in itertools.pairwise(instants)), default=24 * 60)


def check_cron_gaps(expr: str, timezone: str, starts_on: date) -> None:
    """Refuse a cron rule whose runs come less than MIN_CRON_GAP_MINUTES apart when the clock jumps forward in
    `timezone` (e.g. 01:50 and 03:00 are 10 minutes apart across a one-hour gap at 02:00), in the year of
    `starts_on` or the next one."""
    minutes = _minutes_of_day(croniter.expand(expr)[0])
    for gap_start, gap_length in _clock_gaps(timezone, starts_on.year):
        if _min_gap_across(minutes, gap_start, gap_length) < MIN_CRON_GAP_MINUTES:
            raise InvalidError(
                f"Runs of a cron rule must be at least {MIN_CRON_GAP_MINUTES} minutes apart, also on the day the"
                f" clock moves forward in {timezone}"
            )


def clean_cron(expr: object) -> str:
    """A five-field cron expression in a normal form (lower case, single spaces), at least
    MIN_CRON_GAP_MINUTES between runs. Raises InvalidError otherwise."""
    if not isinstance(expr, str) or not expr.strip():
        raise InvalidError("expr is required: minute hour day-of-month month day-of-week")
    if len(expr) > MAX_CRON_LENGTH:
        raise InvalidError(f"expr must be at most {MAX_CRON_LENGTH} characters")
    fields = expr.lower().split()
    if len(fields) != 5:
        raise InvalidError("expr must have five fields: minute hour day-of-month month day-of-week")
    if not all(_cron_field_ok(f, names) for f, names in zip(fields, _CRON_NAMES, strict=True)):
        raise InvalidError("expr may only use numbers, '*', ',', '-', '/' and month or weekday names")
    normal = " ".join(fields)
    try:
        expanded, _ = croniter.expand(normal)
    except CroniterError as exc:
        raise InvalidError(f"expr is not a valid cron expression: {exc}") from None
    if _min_cron_gap(expanded) < MIN_CRON_GAP_MINUTES:
        raise InvalidError(f"Runs of a cron rule must be at least {MIN_CRON_GAP_MINUTES} minutes apart")
    return normal


def _clean_cron(rule: dict[str, Any]) -> dict[str, Any]:
    unknown = set(rule) - CRON_FIELDS
    if unknown:
        raise InvalidError(f"Unknown rule field(s) for kind 'cron': {', '.join(sorted(unknown))}")
    starts_on = _date(rule, "starts_on")
    until = _date(rule, "until") if rule.get("until") is not None else None
    expr, timezone = clean_cron(rule.get("expr")), clean_timezone(rule.get("timezone"))
    check_cron_gaps(expr, timezone, starts_on)
    cleaned = {
        "trigger": "fixed",
        "kind": "cron",
        "expr": expr,
        "starts_on": starts_on.isoformat(),
        "until": until.isoformat() if until else None,
        "max_runs": _int(rule, "max_runs", None, 1, MAX_RUNS),
        "span_days": _int(rule, "span_days", 0, 0, MAX_SPAN_DAYS),
        "timezone": timezone,
        "missed": _missed(rule),
    }
    try:
        first = _cron_next(cleaned, datetime.combine(starts_on, time()) - timedelta(microseconds=1))
    except CroniterBadDateError:
        raise InvalidError("expr never matches a date (e.g. 31 in a month that has 30 days)") from None
    if first is None:
        raise InvalidError("expr has no run after starts_on")
    if until is not None and local_day(cleaned, _localize(cleaned, first)) > until:
        raise InvalidError("until must be on or after the first run")
    return cleaned
