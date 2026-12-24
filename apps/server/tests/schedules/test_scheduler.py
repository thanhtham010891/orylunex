"""Fixed schedules and the scheduler. The clock starts on
Thu 2026-12-10 09:00 UTC, which is 16:00 in Asia/Ho_Chi_Minh (UTC+7)."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from orylunex.schedules import runs as schedule_runs
from orylunex.schedules.models import ScheduleState
from orylunex.tasks.models import TaskStatus

ZONE = "Asia/Ho_Chi_Minh"
DAILY_8AM = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "08:00", "timezone": ZONE}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


@pytest.fixture
def schedules(services):
    return services.schedules


@pytest.fixture
def tasks(services):
    return services.tasks


def runs(schedule_queries, schedule):
    return schedule_queries.runs(schedule.id)


def statuses(schedule_queries, schedule):
    return [(r.run_no, r.status.value) for r in runs(schedule_queries, schedule)]


def run_at(schedules, clock, when):
    clock.now = when
    return schedules.run_due()


# ---------------- creating ----------------


def test_timed_rule_waits_for_its_first_time(schedules, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    assert runs(schedule_queries, s) == []
    assert s.next_run_at == at(11, 1)  # 08:00 today has passed: tomorrow 08:00 local


def test_date_only_rule_due_today_gets_its_run_at_once(schedules, schedule_queries):
    s = schedules.add("Plants", {**DAILY_8AM, "time": None})
    (run,) = runs(schedule_queries, s)
    assert (run.due, run.due_at) == (date(2026, 12, 10), None)
    assert schedules.get(s.id).next_run_at == at(10, 17)  # local midnight starting Dec 11


def test_rule_later_today_is_due_today(schedules, clock, schedule_queries):
    s = schedules.add("Evening", {**DAILY_8AM, "time": "20:00"})
    assert s.next_run_at == at(10, 13)
    run_at(schedules, clock, at(10, 13))
    (run,) = runs(schedule_queries, s)
    assert (run.due, run.due_at) == (date(2026, 12, 10), at(10, 13))


# ---------------- the scheduler ----------------


def test_run_is_created_when_its_time_comes(schedules, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM, span_days=1))
    run_at(schedules, clock, at(11, 0, 59))
    assert runs(schedule_queries, s) == []
    assert run_at(schedules, clock, at(11, 1)) == 1
    (run,) = runs(schedule_queries, s)
    assert (run.run_no, run.due, run.due_at, run.start_date, run.content_id) == (
        1,
        date(2026, 12, 11),
        at(11, 1),
        date(2026, 12, 10),
        s.content_id,
    )
    assert schedules.get(s.id).next_run_at == at(12, 1)


def test_running_twice_creates_no_duplicate(schedules, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(11, 2))
    assert [r.run_no for r in runs(schedule_queries, s)] == [1]


def test_skip_marks_the_open_run_missed(schedules, tasks, clock, queries, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(12, 2))
    assert statuses(schedule_queries, s) == [(1, "missed"), (2, "open")]
    missed = runs(schedule_queries, s)[0]
    assert (missed.completed_at, missed.version) == (at(12, 2), 2)
    assert queries.history(missed.id) == ([], 0)  # no event: the row records it


def test_a_missed_run_can_still_be_done(schedules, tasks, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(12, 2))
    late = tasks.complete(runs(schedule_queries, s)[0].id)
    assert late.status == TaskStatus.DONE
    assert [r.run_no for r in runs(schedule_queries, s)] == [1, 2]  # closing a fixed run creates nothing


def test_stack_keeps_open_runs(schedules, clock, schedule_queries):
    s = schedules.add("Review", {**DAILY_8AM, "missed": "stack"})
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(12, 2))
    assert statuses(schedule_queries, s) == [(1, "open"), (2, "open")]


def test_stack_has_a_limit_of_open_runs(schedules, clock, monkeypatch, schedule_queries):
    monkeypatch.setattr(schedule_runs, "MAX_OPEN_RUNS", 2)
    s = schedules.add("Review", {**DAILY_8AM, "missed": "stack"})
    for day in (11, 12, 13):
        run_at(schedules, clock, at(day, 2))
    assert statuses(schedule_queries, s) == [(1, "missed"), (2, "open"), (3, "open")]


def test_closing_a_run_of_a_fixed_schedule_creates_nothing(schedules, tasks, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    tasks.complete(runs(schedule_queries, s)[0].id)
    assert [r.run_no for r in runs(schedule_queries, s)] == [1]


def test_after_completion_schedules_are_left_alone(schedules, clock, schedule_queries):
    s = schedules.add("Water", {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-10"})
    run_at(schedules, clock, at(20, 2))
    assert [r.run_no for r in runs(schedule_queries, s)] == [1]


# ---------------- downtime ----------------


def test_after_downtime_skip_creates_only_the_latest_run(schedules, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(20, 2))  # Dec 12 to Dec 20 passed while down
    assert statuses(schedule_queries, s) == [(1, "missed"), (2, "open")]
    assert runs(schedule_queries, s)[1].due == date(2026, 12, 20)
    assert schedules.get(s.id).next_run_at == at(21, 1)


def test_after_downtime_stack_creates_every_run(schedules, clock, schedule_queries):
    s = schedules.add("Review", {**DAILY_8AM, "missed": "stack"})
    run_at(schedules, clock, at(20, 2))
    assert [r.due.day for r in runs(schedule_queries, s)] == list(range(11, 21))
    assert all(r.is_open for r in runs(schedule_queries, s))


def test_stack_catch_up_is_spread_over_passes(schedules, clock, monkeypatch, schedule_queries):
    monkeypatch.setattr(schedule_runs, "MAX_RUNS_PER_PASS", 3)
    s = schedules.add("Review", {**DAILY_8AM, "missed": "stack"})
    run_at(schedules, clock, at(20, 2))
    assert len(runs(schedule_queries, s)) == 3
    assert schedules.get(s.id).next_run_at == at(14, 1)  # still due: the next pass goes on
    schedules.run_due()
    assert len(runs(schedule_queries, s)) == 6


def test_a_failing_schedule_is_skipped_and_the_others_still_run(schedules, clock, monkeypatch, schedule_queries):
    """Another process created the same run first: the unique index refuses the second insert."""
    first = schedules.add("First", dict(DAILY_8AM))
    second = schedules.add("Second", dict(DAILY_8AM))
    run_at(schedules, clock, at(11, 2))
    real = schedules._schedules.last_run_no
    monkeypatch.setattr(schedules._schedules, "last_run_no", lambda sid: 0 if sid == first.id else real(sid))
    assert run_at(schedules, clock, at(12, 2)) == 1
    assert statuses(schedule_queries, first) == [(1, "open")]  # nothing half done: the run was not marked missed
    assert schedules.get(first.id).next_run_at == at(12, 1)  # tried again on the next pass
    assert statuses(schedule_queries, second) == [(1, "missed"), (2, "open")]


# ---------------- end ----------------


def test_max_runs_ends_the_schedule(schedules, clock, schedule_queries):
    s = schedules.add("Twice", {**DAILY_8AM, "max_runs": 2})
    run_at(schedules, clock, at(11, 2))
    run_at(schedules, clock, at(12, 2))
    ended = schedules.get(s.id)
    assert (ended.state, ended.next_run_at) == (ScheduleState.ENDED, None)
    assert schedule_queries.history(s.id)[0][0].changes == {"reason": "max_runs"}


def test_max_runs_also_limits_the_stack_catch_up(schedules, clock, schedule_queries):
    s = schedules.add("Three", {**DAILY_8AM, "missed": "stack", "max_runs": 3})
    run_at(schedules, clock, at(20, 2))
    assert len(runs(schedule_queries, s)) == 3
    assert schedules.get(s.id).state == ScheduleState.ENDED


def test_skip_with_one_run_left_creates_the_latest_run(schedules, clock, schedule_queries):
    s = schedules.add("Once", {**DAILY_8AM, "max_runs": 1})
    run_at(schedules, clock, at(14, 2))  # 08:00 local on Dec 11, 12, 13 and 14 passed: only the 14th is created
    (run,) = runs(schedule_queries, s)
    assert (run.due, run.due_at) == (date(2026, 12, 14), at(14, 1))
    assert schedules.get(s.id).state == ScheduleState.ENDED


def test_until_ends_the_schedule(schedules, clock, schedule_queries):
    s = schedules.add("Short", {**DAILY_8AM, "until": "2026-12-11"})
    run_at(schedules, clock, at(11, 2))
    assert (schedules.get(s.id).state, len(runs(schedule_queries, s))) == (ScheduleState.ENDED, 1)
    assert schedule_queries.history(s.id)[0][0].changes == {"reason": "until"}


# ---------------- pause, rule changes, trash ----------------


def test_pause_stops_the_scheduler_and_resume_does_not_catch_up(schedules, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    assert schedules.pause(s.id).next_run_at is None
    run_at(schedules, clock, at(15, 2))
    assert runs(schedule_queries, s) == []
    resumed = schedules.resume(s.id)
    assert resumed.next_run_at == at(16, 1)
    assert runs(schedule_queries, s) == []


def test_editing_the_rule_computes_the_next_time_again(schedules, clock):
    s = schedules.add("Report", dict(DAILY_8AM))
    updated = schedules.update(s.id, rule={**DAILY_8AM, "time": "20:00"})
    assert updated.next_run_at == at(10, 13)


def test_editing_a_date_only_rule_does_not_repeat_todays_run(schedules, schedule_queries):
    s = schedules.add("Plants", {**DAILY_8AM, "time": None})
    schedules.update(s.id, rule={**DAILY_8AM, "time": None, "span_days": 1})
    assert [r.due for r in runs(schedule_queries, s)] == [date(2026, 12, 10)]


def test_switching_to_after_completion(schedules, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    updated = schedules.update(
        s.id, rule={"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-10"}
    )
    assert updated.next_run_at is None
    assert [r.due for r in runs(schedule_queries, s)] == [date(2026, 12, 10)]


def test_trash_stops_the_scheduler_and_restore_does_not_catch_up(schedules, clock, schedule_queries):
    s = schedules.add("Report", dict(DAILY_8AM))
    assert schedules.delete(s.id).next_run_at is None
    run_at(schedules, clock, at(15, 2))
    restored = schedules.restore(s.id)
    assert (restored.next_run_at, runs(schedule_queries, s)) == (at(16, 1), [])


def test_deleting_the_project_stops_the_scheduler(schedules, project_service, clock):
    project = project_service.add("Ops")
    s = schedules.add("Report", dict(DAILY_8AM), project_id=project.id)
    project_service.delete(project.id)
    run_at(schedules, clock, at(15, 2))
    assert schedules._schedules.get(s.id).next_run_at is None
    assert schedules._schedules.runs(s.id) == []


# ---------------- time zones ----------------


def test_run_due_is_the_local_date(schedules, clock, schedule_queries):
    s = schedules.add("Standup", {**DAILY_8AM, "timezone": "Pacific/Auckland"})
    run_at(schedules, clock, s.next_run_at)
    (run,) = runs(schedule_queries, s)
    assert run.due == run.due_at.astimezone(timezone(timedelta(hours=13))).date()
    assert run.due != run.due_at.date()


def test_spring_forward(services, clock):
    clock.now = datetime(2027, 3, 13, 12, 0, tzinfo=UTC)
    s = services.schedules.add(
        "Night job",
        {
            "trigger": "fixed",
            "frequency": "daily",
            "starts_on": "2027-03-13",
            "time": "02:30",
            "timezone": "America/New_York",
        },
    )
    assert s.next_run_at == datetime(2027, 3, 14, 7, 30, tzinfo=UTC)  # 03:30 EDT, after the gap


def test_preview(schedules, schedule_queries):
    shown = schedule_queries.preview(dict(DAILY_8AM), count=2)
    assert [p["local"] for p in shown] == ["2026-12-11T08:00:00+07:00", "2026-12-12T08:00:00+07:00"]
    with pytest.raises(ValueError):
        schedule_queries.preview(dict(DAILY_8AM), count=11)


# ---------------- cron rules ----------------

HOURLY_WORK = {
    "trigger": "fixed",
    "kind": "cron",
    "expr": "0,30 9-17 * * mon-fri",
    "starts_on": "2026-12-10",
    "timezone": ZONE,
}


def test_cron_schedule_creates_several_runs_a_day(schedules, clock, schedule_queries):
    s = schedules.add("Check queue", dict(HOURLY_WORK))
    (first,) = runs(schedule_queries, s)  # 16:00 local is exactly now: created at once
    assert (first.due, first.due_at) == (date(2026, 12, 10), at(10, 9))
    assert s.next_run_at == at(10, 9, 30)
    run_at(schedules, clock, at(10, 9, 30))
    run_at(schedules, clock, at(10, 10, 30))
    assert [(r.run_no, r.due_at, r.status.value) for r in runs(schedule_queries, s)] == [
        (1, at(10, 9), "missed"),
        (2, at(10, 9, 30), "missed"),
        (3, at(10, 10, 30), "open"),
    ]
    assert schedules.get(s.id).next_run_at == at(11, 2)  # 17:30 was the last: Friday 09:00 local


def test_cron_after_downtime_skip_creates_only_the_latest_run(schedules, clock, schedule_queries):
    s = schedules.add("Check queue", dict(HOURLY_WORK))
    run_at(schedules, clock, at(14, 4, 10))  # Monday 11:10 local
    assert [(r.run_no, r.due_at, r.status.value) for r in runs(schedule_queries, s)] == [
        (1, at(10, 9), "missed"),
        (2, at(14, 4), "open"),
    ]
    assert schedules.get(s.id).next_run_at == at(14, 4, 30)


def test_cron_after_downtime_stack_creates_every_run(schedules, clock, schedule_queries):
    s = schedules.add("Check queue", {**HOURLY_WORK, "missed": "stack"})
    run_at(schedules, clock, at(10, 10, 15))
    assert [r.due_at for r in runs(schedule_queries, s)] == [at(10, 9), at(10, 9, 30), at(10, 10)]


def test_cron_until_ends_the_schedule(schedules, clock, schedule_queries):
    s = schedules.add("Check queue", {**HOURLY_WORK, "until": "2026-12-10"})
    run_at(schedules, clock, at(10, 10))
    assert schedules.get(s.id).state == ScheduleState.ACTIVE
    run_at(schedules, clock, at(10, 10, 30))  # 17:30, the last time on Dec 10
    assert schedules.get(s.id).state == ScheduleState.ENDED
    assert [r.due_at for r in runs(schedule_queries, s)] == [at(10, 9), at(10, 10), at(10, 10, 30)]


def test_switching_to_cron_does_not_repeat_the_latest_run(schedules, clock, schedule_queries):
    s = schedules.add("Evening", {**DAILY_8AM, "time": "20:00"})
    run_at(schedules, clock, at(10, 13))  # the 20:00 run
    updated = schedules.update(s.id, rule={**HOURLY_WORK, "expr": "0 20,21 * * *"})
    assert updated.next_run_at == at(10, 14)  # 21:00: 20:00 already has its run
    assert len(runs(schedule_queries, s)) == 1


def test_switching_a_date_only_rule_to_cron_starts_the_next_day(schedules, schedule_queries):
    s = schedules.add("Plants", {**DAILY_8AM, "time": None})  # its run is due today, all day
    updated = schedules.update(s.id, rule={**HOURLY_WORK, "expr": "0 20 * * *"})
    assert updated.next_run_at == at(11, 13)  # not 20:00 today
    assert [r.due for r in runs(schedule_queries, s)] == [date(2026, 12, 10)]


def test_latest_run_puts_a_date_only_run_after_the_times_of_its_day(schedules, clock):
    s = schedules.add("Evening", {**DAILY_8AM, "time": "20:00"})
    run_at(schedules, clock, at(10, 13))
    schedules.update(s.id, rule={**DAILY_8AM, "time": None, "starts_on": "2026-12-11"})
    run_at(schedules, clock, at(10, 17))  # local midnight: the date-only run of Dec 11
    assert schedules._schedules.last_run(s.id) == (date(2026, 12, 11), None)
    updated = schedules.update(s.id, rule={**HOURLY_WORK, "expr": "0 9 * * *"})
    assert updated.next_run_at == at(12, 2)  # Dec 11 is taken by the date-only run


def test_latest_run_of_a_day_with_both_kinds_of_run_is_the_date_only_one(schedules, tasks, clock, schedule_queries, db):
    s = schedules.add("Evening", {**DAILY_8AM, "time": "20:00"})
    run_at(schedules, clock, at(10, 13))
    tasks.complete(runs(schedule_queries, s)[0].id)  # the 20:00 run of Dec 10
    schedules.update(s.id, rule={"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-10"})
    with db.transaction() as conn:  # no rule change gives a day a second run, but a stored schedule may have one
        conn.execute("UPDATE tasks SET due = '2026-12-10' WHERE schedule_id = ? AND run_no = 2", (s.id,))
    assert [(r.due, r.due_at) for r in runs(schedule_queries, s)] == [
        (date(2026, 12, 10), at(10, 13)),
        (date(2026, 12, 10), None),
    ]
    updated = schedules.update(s.id, rule={**HOURLY_WORK, "expr": "0 21 * * *"})
    assert updated.next_run_at == at(11, 14)  # Dec 10 is taken all day by its date-only run


def test_cron_fall_back_runs_the_repeated_hour_once(services, clock, schedule_queries):
    clock.now = datetime(2027, 11, 7, 4, 50, tzinfo=UTC)  # 00:50 EDT
    s = services.schedules.add(
        "Sync",
        {
            "trigger": "fixed",
            "kind": "cron",
            "expr": "30 * * * *",
            "starts_on": "2027-11-07",
            "timezone": "America/New_York",
        },
    )
    for hour in range(5, 9):
        run_at(services.schedules, clock, datetime(2027, 11, 7, hour, 45, tzinfo=UTC))
    assert [r.due_at.isoformat() for r in services.schedule_queries.runs(s.id)] == [
        "2027-11-07T05:30:00+00:00",  # 01:30 EDT
        "2027-11-07T07:30:00+00:00",  # 02:30 EST: 01:30 EST (06:30 UTC) is not run again
        "2027-11-07T08:30:00+00:00",
    ]


def test_preview_cron(schedules, schedule_queries):
    shown = schedule_queries.preview(dict(HOURLY_WORK), count=3)
    assert [p["local"] for p in shown] == [
        "2026-12-10T16:00:00+07:00",
        "2026-12-10T16:30:00+07:00",
        "2026-12-10T17:00:00+07:00",
    ]
    with pytest.raises(ValueError, match="15 minutes"):
        schedule_queries.preview({**HOURLY_WORK, "expr": "*/10 * * * *"})


# ---------------- report fixes ----------------


def test_a_fixed_schedule_whose_until_has_passed_is_refused(schedules):
    with pytest.raises(ValueError, match="no run left"):
        schedules.add("Old", {**DAILY_8AM, "starts_on": "2026-12-01", "until": "2026-12-05"})
    with pytest.raises(ValueError, match="no run left"):
        schedules.add("Today, passed", {**DAILY_8AM, "until": "2026-12-10"})  # 08:00 today has passed
    assert schedules.add("Today, date only", {**DAILY_8AM, "time": None, "until": "2026-12-10"}).id


NUUK = {"trigger": "fixed", "starts_on": "2027-03-25", "timezone": "America/Nuuk"}


@pytest.mark.parametrize(
    "rule",
    [
        {**NUUK, "frequency": "daily", "time": "23:30"},
        {**NUUK, "kind": "cron", "expr": "30 23 * * *"},
        {**NUUK, "frequency": "daily"},
        {**NUUK, "frequency": "daily", "missed": "stack"},
        {**NUUK, "frequency": "daily", "time": "00:00"},
    ],
    ids=["pattern", "cron", "date only", "date only, kept open", "at midnight"],
)
def test_a_clock_change_at_midnight_keeps_one_run_a_day(schedules, clock, schedule_queries, rule):
    # In Nuuk the clock jumps from 23:00 to 00:00 on Mar 27, 2027: 23:30 runs at 00:30 on Mar 28.
    clock.now = datetime(2027, 3, 25, tzinfo=UTC)
    s = schedules.add("Late", rule)
    for hour in range(6 * 24 + 1):  # to 23:45 on Mar 30
        run_at(schedules, clock, datetime(2027, 3, 25, 0, 45, tzinfo=UTC) + timedelta(hours=hour))
    dues = [r.due.isoformat() for r in runs(schedule_queries, s)]
    assert dues == [f"2027-03-{d}" for d in range(25, 31)]


def test_skip_after_a_long_stop_creates_the_latest_run_without_stepping_through_each(
    schedules, clock, schedule_queries, monkeypatch
):
    s = schedules.add(
        "Often",
        {"trigger": "fixed", "kind": "cron", "expr": "*/15 * * * *", "starts_on": "2026-12-10", "timezone": ZONE},
    )
    calls = 0
    real = schedule_runs.next_instant

    def counted(rule, at):
        nonlocal calls
        calls += 1
        return real(rule, at)

    monkeypatch.setattr(schedule_runs, "next_instant", counted)
    monkeypatch.setattr("orylunex.schedules.rules.dates.next_instant", counted)
    run_at(schedules, clock, datetime(2027, 12, 10, 9, 7, tzinfo=UTC))  # a year later
    (first, run) = runs(schedule_queries, s)  # the first was created with the schedule
    assert first.status == TaskStatus.MISSED
    assert run.due_at == datetime(2027, 12, 10, 9, 0, tzinfo=UTC)
    assert schedules.get(s.id).next_run_at == datetime(2027, 12, 10, 9, 15, tzinfo=UTC)
    assert calls < 10


def test_skip_after_a_long_stop_ends_at_until(schedules, clock, schedule_queries):
    s = schedules.add(
        "Often",
        {
            "trigger": "fixed",
            "kind": "cron",
            "expr": "*/15 * * * *",
            "starts_on": "2026-12-10",
            "until": "2026-12-20",
            "timezone": "UTC",
        },
    )
    run_at(schedules, clock, datetime(2027, 6, 1, tzinfo=UTC))
    (_, run) = runs(schedule_queries, s)
    assert run.due_at == datetime(2026, 12, 20, 23, 45, tzinfo=UTC)
    assert schedules.get(s.id).state == ScheduleState.ENDED


def test_a_long_pass_lets_other_processes_write(schedules, clock, db, monkeypatch):
    for i in range(4):
        schedules.add(f"S{i}", dict(DAILY_8AM))
    pauses, now = [], [0.0]
    monkeypatch.setattr("orylunex.core.busy.time.sleep", lambda _seconds: pauses.append(db._depth))
    monkeypatch.setattr("orylunex.core.busy.time.monotonic", lambda: now[0])
    assert run_at(schedules, clock, at(11, 1)) == 4
    assert pauses == []  # quick: nobody waited
    real = schedules._runs._run_schedule

    def slow(schedule, when):
        now[0] += 0.25
        return real(schedule, when)

    monkeypatch.setattr(schedules._runs, "_run_schedule", slow)
    assert run_at(schedules, clock, at(12, 1)) == 4
    assert pauses == [0, 0]  # after each 0.5 seconds, outside every transaction


def test_one_failing_schedule_does_not_stop_the_others(schedules, clock, schedule_queries, db, caplog):
    broken = schedules.add("Broken", dict(DAILY_8AM))
    fine = schedules.add("Fine", dict(DAILY_8AM))
    with db.transaction() as conn:  # a rule the code cannot read any more, e.g. a zone tzdata dropped
        conn.execute(
            "UPDATE schedules SET rule = json_set(rule, '$.timezone', 'Nowhere/Gone') WHERE id = ?", (broken.id,)
        )
    assert run_at(schedules, clock, at(11, 1)) == 1
    assert len(runs(schedule_queries, fine)) == 1
    assert runs(schedule_queries, broken) == []
    assert "failed in the scheduler" in caplog.text


def test_the_last_run_of_an_after_completion_rule_is_due_by_2100(schedules, tasks, clock, schedule_queries):
    s = schedules.add(
        "Rare", {"trigger": "after_completion", "frequency": "yearly", "interval": 50, "starts_on": "2026-12-10"}
    )
    (first,) = runs(schedule_queries, s)
    tasks.complete(first.id)
    (_, second) = runs(schedule_queries, s)
    assert second.due == date(2076, 12, 10)
    tasks.complete(second.id)
    assert len(runs(schedule_queries, s)) == 2  # 2126 is past the last date a task can have
    assert schedules.get(s.id).state == ScheduleState.ENDED


# ---------------- another first day of the week ----------------

EVERY_2_SUNDAYS = {
    "trigger": "fixed",
    "frequency": "weekly",
    "weekdays": [6],
    "interval": 2,
    "starts_on": "2026-12-07",
    "time": "09:00",
    "timezone": "UTC",
}


def test_another_first_day_of_the_week_moves_the_next_run(schedules, services, clock, schedule_queries):
    s = schedules.add("Every 2 weeks", EVERY_2_SUNDAYS)
    assert s.next_run_at == at(13, 9)
    services.settings.update(week_start=6)
    shown = schedule_queries.preview(EVERY_2_SUNDAYS, 3, s.id)
    assert schedules.get(s.id).next_run_at == at(20, 9)
    for day in range(11, 29):
        run_at(schedules, clock, at(day, 12))
    for day in (4, 11, 18):
        run_at(schedules, clock, datetime(2027, 1, day, tzinfo=UTC))
    dues = [r.due.isoformat() for r in runs(schedule_queries, s)]
    assert dues == [p["due"] for p in shown] == ["2026-12-20", "2027-01-03", "2027-01-17"]


def test_another_first_day_of_the_week_can_end_a_schedule(schedules, services):
    s = schedules.add("Every 2 weeks", {**EVERY_2_SUNDAYS, "until": "2026-12-15"})
    services.settings.update(week_start=6)
    ended = schedules.get(s.id)
    assert (ended.state, ended.next_run_at) == (ScheduleState.ENDED, None)


def test_another_first_day_of_the_week_leaves_the_other_schedules(schedules, services, clock, schedule_queries, db):
    weekly = schedules.add("Weekly", {**EVERY_2_SUNDAYS, "interval": 1})
    daily = schedules.add("Daily", dict(DAILY_8AM))
    paused = schedules.pause(schedules.add("Paused", EVERY_2_SUNDAYS).id)
    due = schedules.add("Due", EVERY_2_SUNDAYS)
    broken = schedules.add("Broken", EVERY_2_SUNDAYS)
    with db.transaction() as conn:  # a rule the code cannot read any more does not refuse the setting
        conn.execute(
            "UPDATE schedules SET rule = json_set(rule, '$.timezone', 'Nowhere/Gone') WHERE id = ?", (broken.id,)
        )
    clock.now = at(13, 9)  # its time came, and the scheduler has not passed yet: the run is still made
    services.settings.update(week_start=6)
    for s in (weekly, daily, paused, due):
        assert schedules.get(s.id) == s
    run_at(schedules, clock, at(13, 9))
    assert [r.due for r in runs(schedule_queries, due)] == [date(2026, 12, 13)]
    assert schedules.get(due.id).next_run_at == at(20, 9)


# ---------------- from "after completion" to fixed ----------------


@pytest.mark.parametrize("missed", ["skip", "stack"])
def test_a_run_due_far_ahead_does_not_hold_back_a_fixed_rule(schedules, clock, schedule_queries, missed):
    """Only its own day is taken: the days before it get their runs, and it is not missed before it is due."""
    monthly = {"trigger": "after_completion", "frequency": "monthly", "starts_on": "2026-12-14", "basis": "due"}
    s = schedules.add("Report", monthly)  # its run is open, due on Dec 14
    daily = {**DAILY_8AM, "missed": missed}
    assert [p["due"][-2:] for p in schedule_queries.preview(daily, 5, s.id)] == ["11", "12", "13", "15", "16"]
    s = schedules.update(s.id, rule=daily)
    for day in range(11, 17):
        run_at(schedules, clock, at(day, 1))
        if day == 13:
            assert runs(schedule_queries, s)[0].status == TaskStatus.OPEN
    assert [r.due.day for r in runs(schedule_queries, s)] == [14, 11, 12, 13, 15, 16]
