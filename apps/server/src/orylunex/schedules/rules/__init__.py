"""Rules of schedules: validation, the due date of each run and, for fixed rules, its instant.

A rule is stored as one JSON object on the schedule. Fields of both triggers:

    {"trigger":   "fixed" | "after_completion",
     "kind":      "rule",
     "frequency": "daily" | "weekly" | "monthly" | "yearly",
     "interval":  1..365,                      # every N days / weeks / months / years
     "weekdays":  [0..6],                      # weekly only, 0 = Monday; empty = the weekday of starts_on
     "starts_on": "YYYY-MM-DD",                # anchor of the pattern; the first run is due on or after it
     "until":     "YYYY-MM-DD" | null,         # no run is due after this date
     "max_runs":  1..1000 | null,              # total number of runs
     "span_days": 0..365,                      # start_date of a run = due - span_days (0: no start date)

trigger "after_completion" (the next run is created when the current one is done or skipped):

     "basis":     "due" | "completion"}        # next date counted from the run's due date or the day it closed

trigger "fixed" (runs are created by the scheduler when their time comes):

     "time":      "HH:MM" | null,              # local time of day; null: the run has a date only (due at 00:00)
     "timezone":  "Area/City",                 # IANA zone in which dates and times are read
     "missed":    "skip" | "stack"}            # what happens to a run still open when the next one is due

A fixed rule can instead be a cron expression (kind "cron"): it has no frequency, interval, weekdays nor
time, and every run has a time:

    {"trigger": "fixed", "kind": "cron",
     "expr": "*/30 9-17 * * mon-fri",          # minute hour day-of-month month day-of-week, local time
     "starts_on", "until", "max_runs", "span_days", "timezone", "missed"}   # as above

Only the five standard fields are accepted (numbers, '*', ',', '-', '/', and month and weekday names); two
runs are at least MIN_CRON_GAP_MINUTES apart. As in cron, when both day fields are restricted a day that
matches either one is due.

Monthly and yearly rules keep the anchor day: a series starting on Jan 31 is due Feb 28 (or 29), then Mar 31.
Instants are computed with zoneinfo and returned in UTC. A local time that does not exist (spring forward)
falls at the same offset after the gap (02:30 → 03:30) and keeps its date, even when the gap moves it past
midnight (run_day); a local time that happens twice (fall back) is taken the first time (fold = 0). No run is
due after LAST_DUE (2100-12-31): a rule that reaches it ends, as at `until`.

Weekly rules with an interval count their weeks from the org's first day of the week: the services add it to the
rule they pass here as "week_start" (0 Monday, 6 Sunday; Monday when absent). It is not stored with the rule.
This package is pure: no database, no clock.
"""

from orylunex.schedules.rules.checks import (
    BASES,
    COMMON_FIELDS,
    CRON_FIELDS,
    FREQUENCIES,
    KINDS,
    MAX_CRON_LENGTH,
    MAX_INTERVAL,
    MAX_RUNS,
    MAX_SPAN_DAYS,
    MAX_TIMEZONE_LENGTH,
    MIN_CRON_GAP_MINUTES,
    MISSED_POLICIES,
    TIME_PATTERN,
    TRIGGER_FIELDS,
    TRIGGERS,
    clean_cron,
    clean_rule,
    clean_timezone,
)
from orylunex.schedules.rules.dates import (
    LAST_DUE,
    due_after,
    first_due,
    first_instant,
    first_instant_after,
    first_occurrence,
    has_time,
    instant_of,
    is_cron,
    latest_passed,
    local_day,
    next_day,
    next_due,
    next_instant,
    preview,
    run_day,
    start_of,
)

__all__ = [
    "BASES",
    "COMMON_FIELDS",
    "CRON_FIELDS",
    "FREQUENCIES",
    "KINDS",
    "LAST_DUE",
    "MAX_CRON_LENGTH",
    "MAX_INTERVAL",
    "MAX_RUNS",
    "MAX_SPAN_DAYS",
    "MAX_TIMEZONE_LENGTH",
    "MIN_CRON_GAP_MINUTES",
    "MISSED_POLICIES",
    "TIME_PATTERN",
    "TRIGGERS",
    "TRIGGER_FIELDS",
    "clean_cron",
    "clean_rule",
    "clean_timezone",
    "due_after",
    "first_due",
    "first_instant",
    "first_instant_after",
    "first_occurrence",
    "has_time",
    "instant_of",
    "is_cron",
    "latest_passed",
    "local_day",
    "next_day",
    "next_due",
    "next_instant",
    "preview",
    "run_day",
    "start_of",
]
