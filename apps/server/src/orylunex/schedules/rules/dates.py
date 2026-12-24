"""Dates and instants of schedule runs (see the package docstring). Pure: no database, no clock."""

import calendar
from collections.abc import Collection
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from croniter import CroniterError, croniter

# Upper bound on the catch-up loop (a late daily run skips the days that already passed, at most this many steps).
_MAX_STEPS = 100_000
# No run is due after this date: the last date a task accepts. A rule that reaches it ends.
LAST_DUE = date(2100, 12, 31)


def _add_months(anchor: date, months: int) -> date:
    year, month = divmod(anchor.month - 1 + months, 12)
    year += anchor.year
    if not 1 <= year <= 9999:
        raise OverflowError
    day = min(anchor.day, calendar.monthrange(year, month + 1)[1])
    return date(year, month + 1, day)


def _months_between(start: date, d: date) -> int:
    return (d.year - start.year) * 12 + d.month - start.month


def _week_index(start: date, d: date, week_start: int) -> int:
    """Whole weeks between the week of `start` and the week of `d`, weeks starting on `week_start` (0 Monday,
    6 Sunday)."""

    def first_day(x: date) -> date:
        return x - timedelta(days=(x.weekday() - week_start) % 7)

    return (first_day(d) - first_day(start)).days // 7


def _next_on_pattern(rule: dict[str, Any], after: date) -> date:
    """The first date strictly after `after` that matches the rule's pattern (anchored on `starts_on`)."""
    start = date.fromisoformat(rule["starts_on"])
    interval = rule["interval"]
    frequency = rule["frequency"]
    if frequency == "daily":
        if after < start:
            return start
        return start + timedelta(days=((after - start).days // interval + 1) * interval)
    if frequency == "weekly":
        weekdays = set(rule["weekdays"] or [start.weekday()])
        week_start = rule.get("week_start", 0)
        d = max(after + timedelta(days=1), start)
        for _ in range(7 * interval + 7):
            if d.weekday() in weekdays and _week_index(start, d, week_start) % interval == 0:
                return d
            d += timedelta(days=1)
        raise AssertionError("unreachable: a matching day exists in every period")
    if frequency == "monthly":
        k = max(0, _months_between(start, after) // interval * interval)
        candidate = _add_months(start, k)
        while candidate <= after:
            k += interval
            candidate = _add_months(start, k)
        return candidate
    # yearly
    k = max(0, (after.year - start.year) // interval * interval)
    candidate = _add_months(start, 12 * k)
    while candidate <= after:
        k += interval
        candidate = _add_months(start, 12 * k)
    return candidate


def _after_completion(rule: dict[str, Any], completed_on: date) -> date:
    interval = rule["interval"]
    frequency = rule["frequency"]
    if frequency == "daily":
        return completed_on + timedelta(days=interval)
    if frequency == "weekly":
        return completed_on + timedelta(weeks=interval)
    if frequency == "monthly":
        return _add_months(completed_on, interval)
    return _add_months(completed_on, 12 * interval)


def _within_until(rule: dict[str, Any], candidate: date | None) -> date | None:
    """`candidate`, or None past `until` or past LAST_DUE."""
    until = rule.get("until")
    if candidate is None or candidate > LAST_DUE or (until is not None and candidate > date.fromisoformat(until)):
        return None
    return candidate


def first_due(rule: dict[str, Any], on_or_after: date, check_until: bool = True) -> date | None:
    """The first date on the pattern that is on or after both `on_or_after` and `starts_on`
    (None when it is past `until`). Used for the first run, and when a paused schedule resumes."""
    start = max(on_or_after, date.fromisoformat(rule["starts_on"]))
    try:
        candidate = _next_on_pattern(rule, start - timedelta(days=1))
    except OverflowError:
        return None
    return _within_until(rule, candidate) if check_until else candidate


def next_due(rule: dict[str, Any], current_due: date, closed_on: date) -> date | None:
    """Due date of the run after the one due on `current_due` and closed (done or skipped) on `closed_on`,
    or None when `until` is passed. `max_runs` is checked by the caller, which knows the run count.

    basis "due": the next date on the pattern after `current_due`; dates already in the past (before
    `closed_on`) are skipped, so closing a late run does not create another late one.
    basis "completion": `interval` units after `closed_on`.
    """
    try:
        if rule["basis"] == "completion":
            candidate = _after_completion(rule, closed_on)
        else:
            candidate = _next_on_pattern(rule, current_due)
            for _ in range(_MAX_STEPS):
                if candidate >= closed_on:
                    break
                candidate = _next_on_pattern(rule, candidate)
    except OverflowError:
        return None
    return _within_until(rule, candidate)


def due_after(rule: dict[str, Any], last_due: date, closed_on: date, today: date) -> date | None:
    """Due date of the run a schedule gets when it goes on (resumed, restored or continued) with no run open: the one
    after the run due on `last_due` and closed on `closed_on`, on or after `today`, and on or after `starts_on` when
    an edit moved it past that run; None when the rule allows no more. Counted from the day a run was done
    (basis "completion"), it is the date that closing the run would have given: for one done early, it can be before
    `last_due`."""
    if rule["basis"] == "due":
        return next_due(rule, last_due, today)
    try:
        candidate = _after_completion(rule, closed_on)
    except OverflowError:
        return None
    start = date.fromisoformat(rule["starts_on"])
    return _within_until(rule, max(candidate, today, start) if start > last_due else max(candidate, today))


def start_of(rule: dict[str, Any], due: date) -> date | None:
    """start_date of a run due on `due`."""
    span = rule.get("span_days") or 0
    return due - timedelta(days=span) if span else None


# ---------------- fixed rules: instants ----------------


def instant_of(rule: dict[str, Any], day: date) -> datetime:
    """The UTC instant of the run due on the local date `day` (00:00 when the rule has no time)."""
    hour, minute = map(int, rule["time"].split(":")) if rule.get("time") else (0, 0)
    local = datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo(rule["timezone"]))
    return local.astimezone(UTC)


def local_day(rule: dict[str, Any], instant: datetime) -> date:
    """The local date of a UTC instant in the rule's time zone."""
    return instant.astimezone(ZoneInfo(rule["timezone"])).date()


def _skipped_before(zone: ZoneInfo, instant: datetime) -> timedelta:
    """How much time the clock skipped in the day before `instant`; 0 or less when it did not move forward."""
    before, after = (instant - timedelta(days=1)).astimezone(zone).utcoffset(), instant.astimezone(zone).utcoffset()
    return after - before if before is not None and after is not None else timedelta(0)


def run_day(rule: dict[str, Any], instant: datetime) -> date:
    """The date of the run at `instant`: its local date, except for a time of the day before that a clock change
    skipped (a gap that crosses midnight, e.g. 23:30 in America/Nuuk): the run falls just after the gap, on the
    next local date, but it is still the run of the day before. A run whose own time is just after the gap (00:00
    where 23:00 was skipped) falls at the same instant, and is of its local date."""
    zone = ZoneInfo(rule["timezone"])
    local = instant.astimezone(zone)
    shift = _skipped_before(zone, instant)
    if shift > timedelta(0):
        # In a gap the time is read with the offset before it (fold 0): moved back by the gap, it maps to `instant`.
        skipped = local.replace(tzinfo=None) - shift
        if (
            skipped.date() < local.date()
            and skipped.replace(tzinfo=zone).astimezone(UTC) == instant
            and not _is_time_of(rule, local.replace(tzinfo=None))
        ):
            return skipped.date()
    return local.date()


def _is_time_of(rule: dict[str, Any], local: datetime) -> bool:
    """Whether a run of the rule can be due at the naive local time `local`, as the rule is written."""
    if is_cron(rule):
        return bool(croniter.match(rule["expr"], local))
    return local.strftime("%H:%M") == (rule.get("time") or "00:00")


def next_day(rule: dict[str, Any], day: date) -> date | None:
    """The date on the pattern after `day`, or None past `until` (or past year 9999)."""
    try:
        return _within_until(rule, _next_on_pattern(rule, day))
    except OverflowError:
        return None


def first_occurrence(rule: dict[str, Any], now: datetime) -> date | None:
    """The date of the first run of a fixed rule that has not passed at `now`: its instant is at or after
    `now`. A rule without a time keeps today's date (a date-only run is due all day). None when the rule
    allows no more dates."""
    today = local_day(rule, now)
    # From the day before with a time: its run can still come, moved past midnight by a clock change (run_day).
    day = first_due(rule, today - timedelta(days=1) if rule.get("time") else today)
    for _ in range(4):  # at most the day before, today, then the next date
        if day is None or not rule.get("time") or instant_of(rule, day) >= now:
            return day
        day = next_day(rule, day)
    return day


# ---------------- fixed rules: the instants of runs, for both kinds ----------------


def is_cron(rule: dict[str, Any]) -> bool:
    return rule.get("kind") == "cron"


def has_time(rule: dict[str, Any]) -> bool:
    """Whether the runs of a fixed rule have a time of day (else a date only)."""
    return is_cron(rule) or bool(rule.get("time"))


def _localize(rule: dict[str, Any], naive: datetime) -> datetime:
    return naive.replace(tzinfo=ZoneInfo(rule["timezone"])).astimezone(UTC)


def _cron_next(rule: dict[str, Any], after_local: datetime) -> datetime | None:
    """The first match of a cron rule strictly after the naive local time `after_local`, in local time too,
    or None past year 9999. Raises CroniterBadDateError when the expression matches no date."""
    try:
        match: datetime = croniter(rule["expr"], after_local).get_next(datetime)
        return match
    except CroniterError:
        raise
    except (ValueError, OverflowError):  # past year 9999
        return None


def _cron_from(rule: dict[str, Any], after: datetime, inclusive: bool) -> datetime | None:
    """The first cron instant later than the UTC instant `after` (or equal to it when `inclusive`), on or
    after `starts_on`; None past `until`. Matches are read in local time: a time in a spring-forward gap
    falls after the gap, and a time that happens twice (fall back) runs the first time only. Matches whose
    instant is not later than `after` (in or after such a gap or overlap) are passed over."""
    zone = ZoneInfo(rule["timezone"])
    skipped = _skipped_before(zone, after)
    starts = [timedelta(0), skipped] if skipped > timedelta(0) else [timedelta(0)]
    # Just after a gap, the times in it that fall later than `after` are still to come: looked for from before it too.
    found = [at for back in starts if (at := _cron_after(rule, after, inclusive, back)) is not None]
    first = min(found, default=None)
    return first if first is not None and _within_until(rule, run_day(rule, first)) else None


def _cron_after(rule: dict[str, Any], after: datetime, inclusive: bool, back: timedelta) -> datetime | None:
    """The first cron instant later than `after`, in the order of the matches from the local time `back` before it."""
    zone = ZoneInfo(rule["timezone"])
    floor = datetime.combine(date.fromisoformat(rule["starts_on"]), time()) - timedelta(microseconds=1)
    naive = after.astimezone(zone).replace(tzinfo=None) - back
    naive = max(naive - timedelta(microseconds=1) if inclusive else naive, floor)
    for _ in range(_MAX_STEPS):
        match = _cron_next(rule, naive)
        if match is None:
            return None
        candidate = _localize(rule, match)
        if candidate > after or (inclusive and candidate == after):
            return candidate
        naive = match
    return None


def first_instant(rule: dict[str, Any], now: datetime) -> datetime | None:
    """The UTC instant of the first run of a fixed rule that has not passed at `now` (a date-only run due
    today has not passed: it is due all day, at local midnight), or None when the rule allows no more."""
    if is_cron(rule):
        return _cron_from(rule, now, inclusive=True)
    day = first_occurrence(rule, now)
    return instant_of(rule, day) if day is not None else None


def next_instant(rule: dict[str, Any], at: datetime) -> datetime | None:
    """The UTC instant of the run after the one at `at`, or None when the rule allows no more."""
    if is_cron(rule):
        return _cron_from(rule, at, inclusive=False)
    day = next_day(rule, run_day(rule, at))
    # The run of a date the clock skipped whole falls at the instant of the next one: passed over.
    while day is not None and (following := instant_of(rule, day)) <= at:
        day = next_day(rule, day)
    return following if day is not None else None


def first_instant_after(
    rule: dict[str, Any],
    now: datetime,
    last: tuple[date, datetime | None] | None,
    ahead: Collection[date] = (),
) -> datetime | None:
    """The UTC instant of the first run of a fixed rule that has not passed at `now` and comes after the latest
    run, `last` (its due date and time, None without runs), or None when the rule allows no more.

    A date-only run takes its whole day. A rule of one run a day (not cron) never gives a second run to a date
    that already has one, even when its time zone or time of day moved (open runs
    keep their dates). `ahead`: the days to come that have a date-only run already, made while the schedule counted
    from its completions. They are passed over, and not the days before them."""
    at = first_instant(rule, now)
    last_due, last_at = last or (date.min, None)
    bound = last_at or (instant_of(rule, last_due + timedelta(days=1)) - timedelta(microseconds=1) if last else None)
    for _ in range(_MAX_STEPS):
        if at is None:
            return None
        day = run_day(rule, at)
        free = day not in ahead and (day > last_due or (is_cron(rule) and day == last_due))
        if free and (bound is None or at > bound):
            return at
        at = next_instant(rule, at)
    return None


def _period_days(rule: dict[str, Any]) -> int:
    """At least the number of days between two dates of a pattern rule."""
    days = {"daily": 1, "weekly": 7, "monthly": 31, "yearly": 366}[rule["frequency"]]
    return days * int(rule["interval"]) + 2


def _recent_instant(rule: dict[str, Any], now: datetime) -> datetime | None:
    """An instant of a fixed rule at or before `now`, close to the latest one (a few runs at most before it), or
    None when none is found that way."""
    zone = ZoneInfo(rule["timezone"])
    if is_cron(rule):
        naive = now.astimezone(zone).replace(tzinfo=None) + timedelta(microseconds=1)
        try:
            itr = croniter(rule["expr"], naive)
            for _ in range(5):  # a match in a gap can fall after `now`: take the one before
                candidate = _localize(rule, itr.get_prev(datetime))
                if candidate <= now:
                    return candidate
        except (CroniterError, ValueError, OverflowError):
            return None
        return None
    day = next_day(rule, local_day(rule, now) - timedelta(days=_period_days(rule)))
    if day is None:
        return None
    candidate = instant_of(rule, day)
    return candidate if candidate <= now else None


def latest_passed(rule: dict[str, Any], first: datetime, now: datetime) -> tuple[datetime, datetime | None]:
    """The latest run of a fixed rule from the run at `first` (at or before `now`) to `now`, and the instant of
    the run after it (None when the rule allows no more). It jumps over the runs between them instead of
    stepping through each one."""
    at = first
    recent = _recent_instant(rule, now)
    if recent is not None and recent > first and _within_until(rule, run_day(rule, recent)) is not None:
        at = recent
    following = next_instant(rule, at)
    for _ in range(_MAX_STEPS):
        if following is None or following > now:
            break
        at, following = following, next_instant(rule, following)
    return at, following


def preview(
    rule: dict[str, Any],
    now: datetime,
    count: int,
    last: tuple[date, datetime | None] | None = None,
    run_count: int = 0,
    closed: tuple[date, date] | None = None,
    ahead: Collection[date] = (),
) -> list[dict[str, Any]]:
    """The next `count` runs of a schedule with this rule: {"due"} and, for fixed rules, {"at"} (UTC) and
    {"local"} (in the rule's time zone), from `now`. An after_completion rule starts at `starts_on` and is shown
    as if each run were closed on its due date. For a schedule that has runs, `last` is the due date and time of
    the latest one and `run_count` their number: the preview goes on after them, as the scheduler would.
    `ahead` are the days to come that a fixed rule passes over (first_instant_after).
    An after_completion schedule with no run open goes on as when it is resumed: `closed` is then the day its latest
    run was closed and the org's date (due_after)."""
    result: list[dict[str, Any]] = []
    if rule["trigger"] == "fixed":
        at = first_instant_after(rule, now, last, ahead)
        zone = ZoneInfo(rule["timezone"])
        while at is not None and len(result) < count:
            on = run_day(rule, at)
            if on not in ahead:
                local = at.astimezone(zone).isoformat()
                result.append({"due": on.isoformat(), "at": at.isoformat(), "local": local})
            at = next_instant(rule, at)
    else:
        if last is None:
            day = first_due(rule, date.fromisoformat(rule["starts_on"]))  # as when the schedule is created
        elif closed is None:
            day = next_due(rule, last[0], last[0])
        else:
            day = due_after(rule, last[0], *closed)
        while day is not None and len(result) < count:
            result.append({"due": day.isoformat(), "at": None, "local": None})
            day = next_due(rule, day, day)
    max_runs = rule.get("max_runs")
    return result[: max(0, max_runs - run_count)] if max_runs else result
