"""Schedules with the `after_completion` trigger."""

from datetime import date, time, timedelta

import pytest

from orylunex.core.errors import VersionConflictError
from orylunex.schedules import service as schedule_service
from orylunex.schedules.models import ScheduleState
from orylunex.schedules.queries import run_summary
from orylunex.schedules.service import ScheduleLimitError, ScheduleNotFoundError
from orylunex.tasks.models import Priority, TaskSearch, TaskStatus, TaskType
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.service import ScheduleRunError
from orylunex.timeline.api import to_json

TODAY = date(2026, 12, 10)  # the date of the `clock` fixture
WEEKLY = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}  # Mondays


@pytest.fixture
def schedules(services):
    return services.schedules


@pytest.fixture
def tasks(services):
    return services.tasks


@pytest.fixture
def weekly(schedules):
    return schedules.add(
        "Weekly report",
        dict(WEEKLY),
        description="Numbers\n\n- [ ] Collect\n- [ ] Send",
        tags=["work"],
    )


def runs(schedule_queries, schedule):
    return schedule_queries.runs(schedule.id)


def open_run(schedule_queries, schedule):
    (run,) = [r for r in runs(schedule_queries, schedule) if r.is_open]
    return run


# ---------------- creating ----------------


def test_create_makes_the_first_run(schedules, weekly, schedule_queries):
    (run,) = runs(schedule_queries, weekly)
    assert (run.type, run.run_no, run.due, run.status, run.schedule_id) == (
        TaskType.SCHEDULE,
        1,
        date(2026, 12, 7),
        TaskStatus.OPEN,
        weekly.id,
    )
    assert (run.title, run.description, run.tags) == ("Weekly report", "Numbers\n\n- [ ] Collect\n- [ ] Send", ["work"])
    assert run.content_id == weekly.content_id  # shared, not copied
    assert weekly.state == ScheduleState.ACTIVE


def test_create_records_an_event_and_none_for_the_run(schedules, tasks, weekly, queries, schedule_queries):
    events, total = schedule_queries.history(weekly.id)
    assert (total, events[0].type, events[0].changes) == (1, "created", {"title": "Weekly report"})
    assert queries.history(open_run(schedule_queries, weekly).id) == ([], 0)


def test_first_run_is_on_the_pattern(schedules, schedule_queries):
    s = schedules.add("Gym", {**WEEKLY, "weekdays": [2, 4], "span_days": 1})
    run = open_run(schedule_queries, s)
    assert (run.due, run.start_date) == (date(2026, 12, 9), date(2026, 12, 8))


def test_create_validates_before_writing(schedules, schedule_queries):
    with pytest.raises(ValueError, match="frequency"):
        schedules.add("Bad", {**WEEKLY, "frequency": "hourly"})
    with pytest.raises(ValueError, match="Project 9"):
        schedules.add("Bad", dict(WEEKLY), project_id=9)
    with pytest.raises(ValueError, match="Title"):
        schedules.add("  ", dict(WEEKLY))
    assert schedule_queries.list() == []


def test_limit_on_schedules(schedules, monkeypatch):
    monkeypatch.setattr(schedule_service, "MAX_SCHEDULES", 1)
    schedules.add("One", dict(WEEKLY))
    with pytest.raises(ScheduleLimitError):
        schedules.add("Two", dict(WEEKLY))


# ---------------- the next run ----------------


def test_done_creates_the_next_run(schedules, tasks, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.complete(first.id)
    second = open_run(schedule_queries, weekly)
    # Mon Dec 7 was done on Thu Dec 10: the next date on the pattern is Mon Dec 14.
    assert (second.run_no, second.due, second.content_id) == (2, date(2026, 12, 14), weekly.content_id)


def test_starting_a_run_creates_nothing_and_finishing_it_creates_the_next(schedules, tasks, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.update(first.id, status="in_progress")
    assert [r.run_no for r in runs(schedule_queries, weekly)] == [1]
    tasks.complete(first.id)
    assert open_run(schedule_queries, weekly).run_no == 2


def test_run_dates_and_times_belong_to_the_schedule(schedules, tasks, weekly, schedule_queries):
    with pytest.raises(ValueError):
        tasks.update(open_run(schedule_queries, weekly).id, due_time=time(9, 0))


def test_skip_creates_the_next_run(schedules, tasks, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    skipped = tasks.update(first.id, status="skipped")
    assert skipped.status == TaskStatus.SKIPPED and skipped.completed_at is not None
    assert open_run(schedule_queries, weekly).run_no == 2


def test_reopen_and_close_again_creates_nothing_more(schedules, tasks, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.complete(first.id)
    tasks.reopen(first.id)
    tasks.complete(first.id)
    assert [r.run_no for r in runs(schedule_queries, weekly)] == [1, 2]


def test_late_run_does_not_create_another_late_one(schedules, tasks, clock, schedule_queries):
    s = schedules.add("Daily", {**WEEKLY, "frequency": "daily", "starts_on": "2026-12-01"})
    tasks.complete(open_run(schedule_queries, s).id)
    assert open_run(schedule_queries, s).due == TODAY


def test_completion_basis_counts_from_the_day_it_was_done(schedules, tasks, clock, schedule_queries):
    s = schedules.add("Water", {**WEEKLY, "frequency": "daily", "interval": 3, "basis": "completion"})
    clock.now += timedelta(days=2)
    tasks.complete(open_run(schedule_queries, s).id)
    assert open_run(schedule_queries, s).due == TODAY + timedelta(days=5)


def test_max_runs_ends_the_schedule(schedules, tasks, schedule_queries):
    s = schedules.add("Twice", {**WEEKLY, "max_runs": 2})
    tasks.complete(open_run(schedule_queries, s).id)
    tasks.complete(open_run(schedule_queries, s).id)
    ended = schedules.get(s.id)
    assert ended.state == ScheduleState.ENDED
    assert [r.is_open for r in runs(schedule_queries, s)] == [False, False]
    assert schedule_queries.history(s.id)[0][0].changes == {"reason": "max_runs"}


def test_until_ends_the_schedule(schedules, tasks, schedule_queries):
    s = schedules.add("Short", {**WEEKLY, "until": "2026-12-13"})
    tasks.complete(open_run(schedule_queries, s).id)
    assert schedules.get(s.id).state == ScheduleState.ENDED
    assert schedule_queries.history(s.id)[0][0].changes == {"reason": "until"}


def test_run_creation_is_part_of_the_completion(schedules, tasks, weekly, monkeypatch, schedule_queries):
    """If creating the next run fails, the run is not marked done either."""

    def broken(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(schedules._runs, "_create_run", broken)
    first = open_run(schedule_queries, weekly)
    with pytest.raises(RuntimeError):
        tasks.complete(first.id)
    assert tasks.get(first.id).status == TaskStatus.OPEN


# ---------------- pause and resume ----------------


def test_paused_schedule_creates_no_run(schedules, tasks, weekly, schedule_queries):
    paused = schedules.pause(weekly.id)
    assert paused.state == ScheduleState.PAUSED
    tasks.complete(open_run(schedule_queries, weekly).id)
    assert [r.run_no for r in runs(schedule_queries, weekly)] == [1]


def test_resume_creates_a_run_when_none_is_open(schedules, tasks, weekly, clock, schedule_queries):
    schedules.pause(weekly.id)
    tasks.complete(open_run(schedule_queries, weekly).id)
    clock.now += timedelta(days=10)  # Sun Dec 20
    resumed = schedules.resume(weekly.id)
    assert resumed.state == ScheduleState.ACTIVE
    run = open_run(schedule_queries, weekly)
    assert (run.run_no, run.due) == (2, date(2026, 12, 21))
    assert [e.type for e in schedule_queries.history(weekly.id)[0]] == ["resumed", "paused", "created"]


def test_resume_with_an_open_run_creates_none(schedules, weekly, schedule_queries):
    schedules.pause(weekly.id)
    schedules.resume(weekly.id)
    assert [r.run_no for r in runs(schedule_queries, weekly)] == [1]


def test_pause_and_resume_are_idempotent(schedules, weekly):
    assert schedules.resume(weekly.id).version == weekly.version
    paused = schedules.pause(weekly.id)
    assert schedules.pause(weekly.id).version == paused.version


def test_ended_schedule_cannot_be_paused_or_resumed(schedules, tasks, schedule_queries):
    s = schedules.add("Once", {**WEEKLY, "max_runs": 1})
    tasks.complete(open_run(schedule_queries, s).id)
    with pytest.raises(ValueError, match="ended"):
        schedules.pause(s.id)
    with pytest.raises(ValueError, match="ended"):
        schedules.resume(s.id)


def test_editing_the_rule_continues_an_ended_schedule(schedules, tasks, schedule_queries):
    s = schedules.add("Once", {**WEEKLY, "max_runs": 1})
    tasks.complete(open_run(schedule_queries, s).id)
    continued = schedules.update(s.id, rule={**WEEKLY, "max_runs": 3})
    assert continued.state == ScheduleState.ACTIVE
    assert open_run(schedule_queries, s).due == date(2026, 12, 14)  # on or after today


DAILY = {"trigger": "after_completion", "frequency": "daily", "interval": 1, "starts_on": "2026-12-10", "basis": "due"}


def dues(schedule_queries, schedule):
    return [r.due.isoformat() for r in schedule_queries.runs(schedule.id)]


@pytest.mark.parametrize(
    ("rule", "following"),
    [
        (DAILY, "2026-12-11"),
        ({**DAILY, "interval": 10, "basis": "completion"}, "2026-12-20"),
        ({**DAILY, "interval": 10, "basis": "completion", "starts_on": "2027-01-05"}, "2027-01-05"),
    ],
    ids=["due", "completion", "completion, a later start"],
)
def test_continuing_an_ended_schedule_gives_no_second_run_to_a_date(
    schedules, tasks, schedule_queries, rule, following
):
    s = schedules.add("Once", {**rule, "starts_on": "2026-12-10", "max_runs": 1})
    tasks.complete(open_run(schedule_queries, s).id)
    more = {**rule, "max_runs": 5}
    assert schedule_queries.preview(more, 1, s.id)[0]["due"] == following
    schedules.update(s.id, rule=more)
    assert dues(schedule_queries, s) == ["2026-12-10", following]


def test_resuming_goes_on_after_a_run_closed_early(schedules, tasks, clock, schedule_queries):
    fridays = {**DAILY, "frequency": "weekly", "weekdays": [4]}
    s = schedules.add("Fridays", fridays)
    schedules.pause(s.id)
    tasks.complete(open_run(schedule_queries, s).id)  # on Thursday Dec 10, due on Friday
    assert schedule_queries.preview(fridays, 1, s.id)[0]["due"] == "2026-12-18"
    schedules.resume(s.id)
    assert dues(schedule_queries, s) == ["2026-12-11", "2026-12-18"]


@pytest.mark.parametrize("paused", [True, False], ids=["resumed", "closed as usual"])
def test_a_first_run_done_early_is_followed_by_the_same_date_after_a_pause(schedules, tasks, schedule_queries, paused):
    rule = {**DAILY, "interval": 3, "basis": "completion", "starts_on": "2026-12-20"}
    s = schedules.add("Every 3 days", rule)
    if paused:
        schedules.pause(s.id)
    tasks.complete(open_run(schedule_queries, s).id)  # on Dec 10
    if paused:
        assert schedule_queries.preview(rule, 1, s.id)[0]["due"] == "2026-12-13"
        schedules.resume(s.id)
    assert dues(schedule_queries, s) == ["2026-12-20", "2026-12-13"]


def test_resuming_late_counts_from_today_at_the_earliest(schedules, tasks, clock, schedule_queries):
    every_10 = {**DAILY, "interval": 10, "basis": "completion"}
    s = schedules.add("Every 10 days", every_10)
    schedules.pause(s.id)
    tasks.complete(open_run(schedule_queries, s).id)
    clock.now += timedelta(days=30)
    assert schedule_queries.preview(every_10, 2, s.id)[0]["due"] == "2027-01-09"
    schedules.resume(s.id)
    assert dues(schedule_queries, s) == ["2026-12-10", "2027-01-09"]


def test_continuing_past_the_last_date_ends_the_schedule(schedules, tasks, schedule_queries):
    s = schedules.add("Once", {**DAILY, "max_runs": 1, "basis": "completion"})
    tasks.complete(open_run(schedule_queries, s).id)
    longer = {**DAILY, "basis": "completion", "interval": 10, "until": "2026-12-15"}
    assert schedule_queries.preview(longer, 1, s.id) == []
    assert schedules.update(s.id, rule=longer).state == ScheduleState.ENDED


# ---------------- template versions ----------------


def test_editing_the_content_moves_open_runs_to_the_new_version(schedules, tasks, weekly, schedule_queries):
    tasks.complete(open_run(schedule_queries, weekly).id)
    updated = schedules.update(weekly.id, title="Weekly report v2")
    assert updated.content_id != weekly.content_id
    past, current = runs(schedule_queries, weekly)
    assert past.title == "Weekly report"  # done runs keep the version they were made from
    assert (current.title, current.content_id, current.version) == ("Weekly report v2", updated.content_id, 2)
    tasks.complete(current.id)
    assert open_run(schedule_queries, weekly).title == "Weekly report v2"  # and the next run uses it


def test_editing_one_run_copies_its_content(schedules, tasks, weekly, schedule_queries):
    """Ticking a step of a run is an edit of its description: the run gets its own text, the template keeps its."""
    first = open_run(schedule_queries, weekly)
    ticked = "Numbers\n\n- [x] Collect\n- [ ] Send"
    edited = tasks.update(first.id, description=ticked, expected_version=first.version)
    assert edited.content_id not in (None, weekly.content_id)
    assert (edited.description, edited.version) == (ticked, 2)
    assert schedules.get(weekly.id).description == "Numbers\n\n- [ ] Collect\n- [ ] Send"


def test_a_run_with_its_own_content_keeps_it_when_the_schedule_changes(schedules, tasks, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.update(first.id, description="Only this week")
    schedules.update(weekly.id, description="Every week")
    assert tasks.get(first.id).description == "Only this week"


def test_priority_and_project_are_copied_to_open_runs_only(schedules, tasks, project_service, weekly, schedule_queries):
    project = project_service.add("Ops")
    tasks.complete(open_run(schedule_queries, weekly).id)
    updated = schedules.update(weekly.id, priority="high", project_id=project.id)
    past, current = runs(schedule_queries, weekly)
    assert (past.priority, past.project_id) == (Priority.MEDIUM, None)
    assert (current.priority, current.project_id) == (Priority.HIGH, project.id)
    assert schedule_queries.history(weekly.id)[0][0].changes == {
        "priority": {"from": "medium", "to": "high"},
        "project": {"from": None, "to": {"id": project.id, "name": "Ops"}},
    }
    assert updated.version == weekly.version + 1


def test_a_run_keeps_its_own_priority_when_another_field_changes(schedules, tasks, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    tasks.update(run.id, priority="high")
    schedules.update(weekly.id, tags=["ops"])
    assert tasks.get(run.id).priority == Priority.HIGH
    schedules.update(weekly.id, priority="low")  # a change of the schedule's priority reaches it
    assert tasks.get(run.id).priority == Priority.LOW


def test_a_run_already_in_a_project_stays_there_when_the_schedule_joins_another(
    schedules, tasks, project_service, weekly, schedule_queries, db
):
    mine, theirs = project_service.add("Mine"), project_service.add("Theirs")
    run = open_run(schedule_queries, weekly)
    # A run can no longer be filed on its own (BL-1): this is a run filed before that rule, or by hand in the file.
    with db.transaction() as conn:
        conn.execute("UPDATE tasks SET project_id = ? WHERE id = ?", (theirs.id, run.id))
    schedules.update(weekly.id, project_id=mine.id)
    assert tasks.get(run.id).project_id == theirs.id


def test_update_records_template_and_rule_changes(schedules, weekly, schedule_queries):
    schedules.update(weekly.id, title="Report", rule={**WEEKLY, "interval": 2})
    changes = schedule_queries.history(weekly.id)[0][0].changes
    assert changes["template"] is True
    assert (changes["rule"]["from"]["interval"], changes["rule"]["to"]["interval"]) == (1, 2)


def test_old_template_versions_nobody_uses_are_removed(schedules, db, weekly):
    schedules.update(weekly.id, title="v2")
    stored = {r[0] for r in db.query("SELECT id FROM contents")}
    assert weekly.content_id not in stored  # the only run moved to v2


def test_update_that_changes_nothing_is_a_no_op(schedules, weekly, schedule_queries):
    assert schedules.update(weekly.id, title="Weekly report").version == weekly.version
    assert schedule_queries.history(weekly.id)[1] == 1


def test_update_refuses_an_outdated_version(schedules, weekly):
    schedules.update(weekly.id, title="New")
    with pytest.raises(VersionConflictError) as exc:
        schedules.update(weekly.id, expected_version=weekly.version, title="Mine")
    assert exc.value.current.title == "New"


def test_update_rejects_unknown_fields(schedules, weekly):
    with pytest.raises(ValueError, match="Unknown"):
        schedules.update(weekly.id, state="paused")
    with pytest.raises(ValueError, match="No fields"):
        schedules.update(weekly.id)


# ---------------- runs are owned by their schedule ----------------


def test_run_cannot_be_trashed_alone(schedules, tasks, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    with pytest.raises(ScheduleRunError) as exc:
        tasks.delete(run.id)
    assert exc.value.data == {"schedule_id": weekly.id}


@pytest.mark.parametrize("field, value", [("due", date(2026, 12, 8)), ("start_date", date(2026, 12, 1))])
def test_run_dates_are_set_by_the_schedule(schedules, tasks, weekly, field, value, schedule_queries):
    run = open_run(schedule_queries, weekly)
    with pytest.raises(ValueError, match="set by its schedule"):
        tasks.update(run.id, **{field: value})


def test_run_accepts_its_own_dates_unchanged(schedules, tasks, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    assert tasks.update(run.id, due=run.due, priority="high").priority == Priority.HIGH


def test_run_cannot_have_dependencies(schedules, tasks, services, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    other = tasks.add("Other")
    with pytest.raises(ValueError, match="Runs"):
        services.dependencies.add(other.id, run.id)
    with pytest.raises(ValueError, match="Runs"):
        services.dependencies.add(run.id, other.id)


def test_runs_cannot_be_created_as_tasks(tasks):
    with pytest.raises(ValueError, match="cannot be created"):
        tasks.add("Run", type=TaskType.SCHEDULE)


# ---------------- lists ----------------


def test_task_list_hides_closed_runs_unless_asked(schedules, tasks, weekly, queries, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.complete(first.id)
    second = open_run(schedule_queries, weekly)
    assert [t.id for t in queries.query()] == [second.id]
    assert [t.id for t in queries.query(TaskSearch(status="done"))] == [first.id]
    assert [t.id for t in queries.query(TaskSearch(schedule_id=weekly.id))] == [second.id, first.id]


def test_timeline_leaves_out_closed_runs(schedules, tasks, services, weekly, schedule_queries):
    first = open_run(schedule_queries, weekly)
    tasks.complete(first.id)
    ids = [t["id"] for t in to_json(services.timeline_queries.build())["tasks"]]
    assert ids == [open_run(schedule_queries, weekly).id]


def test_summary_counts_and_streak(schedules, tasks, weekly, schedule_queries):
    tasks.complete(open_run(schedule_queries, weekly).id)
    tasks.update(open_run(schedule_queries, weekly).id, status="skipped")
    tasks.complete(open_run(schedule_queries, weekly).id)
    tasks.complete(open_run(schedule_queries, weekly).id)
    summary = schedule_queries.summary(schedules.get(weekly.id))
    assert summary["counts"] == {"open": 1, "in_progress": 0, "done": 3, "missed": 0, "skipped": 1}
    # The rate counts closed runs only: 3 done of 3 (the open run and the skipped one are left out).
    assert (summary["run_count"], summary["streak"], summary["percent_done"]) == (5, 2, 100)
    assert summary["next_due"] == open_run(schedule_queries, weekly).due.isoformat()


def test_completion_rate_counts_done_out_of_done_and_missed():
    counts = {"open": 1, "in_progress": 1, "done": 3, "missed": 1, "skipped": 4}
    found = {"total": 10, "counts": counts, "streak": 0, "next_due": None}
    assert run_summary(found)["percent_done"] == 75
    assert run_summary({**found, "counts": {**counts, "done": 0, "missed": 0}})["percent_done"] == 0


def test_list_filters_by_project_and_state(schedules, project_service, weekly, schedule_queries):
    project = project_service.add("Home")
    other = schedules.add("Plants", dict(WEEKLY), project_id=project.id)
    schedules.pause(other.id)
    assert [s.id for s in schedule_queries.list(project=project.id)] == [other.id]
    assert [s.id for s in schedule_queries.list(project=None)] == [weekly.id]
    assert [s.id for s in schedule_queries.list(state=ScheduleState.PAUSED)] == [other.id]


# ---------------- trash ----------------


def test_delete_moves_the_schedule_and_its_runs_to_the_trash(schedules, tasks, weekly, queries, schedule_queries):
    tasks.complete(open_run(schedule_queries, weekly).id)
    schedules.delete(weekly.id)
    with pytest.raises(ScheduleNotFoundError):
        schedules.get(weekly.id)
    assert queries.tasks == []
    assert queries.trash() == []  # runs are listed with their schedule
    assert [s.id for s in schedule_queries.trash()] == [weekly.id]


def test_restore_brings_the_runs_back(schedules, tasks, weekly, queries, schedule_queries):
    schedules.delete(weekly.id)
    schedules.restore(weekly.id)
    assert [t.run_no for t in queries.tasks] == [1]
    assert [e.type for e in schedule_queries.history(weekly.id)[0]][:2] == ["restored", "trashed"]


def test_trashed_runs_cannot_be_restored_or_purged_alone(schedules, tasks, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    schedules.delete(weekly.id)
    with pytest.raises(ScheduleRunError):
        tasks.restore(run.id)
    with pytest.raises(ScheduleRunError):
        tasks.purge(run.id)


def test_purge_deletes_runs_and_their_text(schedules, tasks, db, weekly, schedule_queries, clock):
    run = open_run(schedule_queries, weekly)
    tasks.update(run.id, title="Own copy")
    schedules.delete(weekly.id)
    TaskRepository(db).delete_trashed(
        clock.now + timedelta(days=1), 100
    )  # the tasks' part of emptying the trash does not touch runs
    assert db.query("SELECT COUNT(*) FROM tasks")[0][0] == 1
    schedules.purge(weekly.id)
    assert [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("tasks", "schedules", "contents", "events")] == [
        0,
        0,
        0,
        0,
    ]


def test_purge_expired(schedules, clock, weekly):
    schedules.delete(weekly.id)
    clock.now += timedelta(days=29)
    assert schedules.purge_expired() == 0
    clock.now += timedelta(days=2)
    assert schedules.purge_expired() == 1


def test_an_expired_schedule_is_gone_from_the_trash_before_the_purge(schedules, clock, weekly):
    """As for a task: past the retention it is out of the trash list, so it can no longer be restored or purged."""
    other = schedules.add("Other", dict(WEEKLY))
    schedules.delete(weekly.id)
    schedules.delete(other.id)
    clock.now += timedelta(days=31)
    with pytest.raises(ScheduleNotFoundError):
        schedules.restore(weekly.id)
    with pytest.raises(ScheduleNotFoundError):
        schedules.purge(other.id)
    assert schedules.purge_expired() == 2


def test_the_expired_schedules_are_purged_in_batches_with_their_runs(schedules, clock, monkeypatch, db):
    """Each batch in its own transaction, its schedules with all their runs and texts."""
    from orylunex.schedules.repository import ScheduleRepository

    monkeypatch.setattr(schedule_service, "PURGE_BATCH", 2)
    for title in ("A", "B", "C", "D", "E"):
        schedules.delete(schedules.add(title, dict(WEEKLY)).id)
    clock.now += timedelta(days=31)
    batches = []
    delete_trashed = ScheduleRepository.delete_trashed

    def counted(self, *args, **kwargs):
        depths.append(db._depth)  # 1: the batch's own transaction, inside no other one
        batches.append(delete_trashed(self, *args, **kwargs))
        return batches[-1]

    depths: list[int] = []
    monkeypatch.setattr(ScheduleRepository, "delete_trashed", counted)
    assert schedules.purge_expired() == 5
    assert batches == [2, 2, 1, 0]
    assert depths == [1, 1, 1, 1]
    tables = ("tasks", "schedules", "contents", "events")
    assert [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables] == [0, 0, 0, 0]


def test_a_batch_of_schedules_holds_a_bounded_number_of_runs(schedules, clock, db):
    """Twenty schedules may have thousands of runs together. One with more runs than a batch holds goes alone."""
    runs = [1, 2, 5, 3, 0, 0]
    ids = [schedules.add(f"S{i}", dict(WEEKLY)).id for i in range(len(runs))]
    with db.transaction() as conn:
        conn.execute("DELETE FROM tasks")
        for schedule_id, count in zip(ids, runs, strict=True):
            for run_no in range(1, count + 1):
                conn.execute(
                    "INSERT INTO tasks (type, content_id, due, schedule_id, run_no, created_at, updated_at)"
                    " SELECT 'schedule', content_id, '2026-12-10', id, ?, created_at, created_at FROM schedules"
                    " WHERE id = ?",
                    (run_no, schedule_id),
                )
    for schedule_id in ids:
        schedules.delete(schedule_id)
    before = clock.now + timedelta(seconds=1)
    deleted = [schedules._schedules.delete_trashed(before, limit=5, max_runs=3) for _ in range(5)]
    assert deleted == [2, 1, 3, 0, 0]
    assert db.query("SELECT COUNT(*) FROM tasks")[0][0] == 0


def test_trashed_schedule_creates_no_run(schedules, tasks, weekly, schedule_queries):
    run = open_run(schedule_queries, weekly)
    schedules.delete(weekly.id)
    schedules.on_run_closed(run, schedules._clock())
    assert len(schedules._schedules.runs(weekly.id)) == 1


def test_deleting_a_project_trashes_its_schedules(schedules, tasks, project_service, weekly, queries, schedule_queries):
    project = project_service.add("Ops")
    schedules.update(weekly.id, project_id=project.id)
    project_service.delete(project.id)
    assert [s.id for s in schedule_queries.trash()] == [weekly.id]
    assert queries.tasks == []
    schedules.restore(weekly.id)
    assert [e.type for e in schedule_queries.history(weekly.id)[0]][:2] == ["restored", "trashed"]
    assert queries.history(open_run(schedule_queries, weekly).id)[1] == 0  # the run got no event of its own


def test_a_schedule_restored_after_its_project_is_deleted_is_in_the_inbox(
    schedules, project_service, weekly, schedule_queries
):
    project = project_service.add("Ops")
    schedules.update(weekly.id, project_id=project.id)
    project_service.delete(project.id)
    schedules.restore(weekly.id)
    assert (schedules.get(weekly.id).project_id, open_run(schedule_queries, weekly).project_id) == (None, None)
    assert schedule_queries.history(weekly.id)[0][1].changes == {
        "reason": "project_deleted",
        "project": {"id": project.id, "name": "Ops"},
    }


def test_update_cleans_the_tags_of_the_template(schedules, weekly):
    assert schedules.update(weekly.id, tags=["Home", "work", "home"]).tags == ["home", "work"]


def test_the_runs_of_a_schedule_are_listed_without_their_text(monkeypatch, clock, tmp_path):
    """The calendar of a schedule needs six fields per run, not the template text each run would carry."""
    from orylunex.core import sqlfuncs
    from orylunex.core.db import Database
    from orylunex.services import build_services

    seen: list[str] = []
    count = sqlfuncs._count_statement
    monkeypatch.setattr(sqlfuncs, "_count_statement", lambda sql: seen.append(sql) or count(sql))
    database = Database(":memory:")
    services = build_services(database, tmp_path / "files", clock=clock)
    schedule = services.schedules.add("Report", dict(WEEKLY), description="x" * 50_000)
    seen.clear()

    (run,), total = services.schedule_queries.run_refs(schedule.id)
    assert total == 1

    assert (run["run_no"], run["due"], run["due_at"], run["status"], run["completed_at"]) == (
        1,
        date(2026, 12, 7),
        None,
        TaskStatus.OPEN,
        None,
    )
    # The schedule itself is read once with its text; its runs are read without theirs.
    assert not [sql for sql in seen if "FROM tasks" in sql and "contents" in sql]
    database.close()


def test_weekly_interval_counts_weeks_from_the_orgs_first_day(services, schedules, tasks, schedule_queries):
    # Every 2 weeks on Sunday from Saturday Dec 5: in weeks from Sunday, Sunday Dec 6 starts week 1 (skipped).
    services.settings.update(week_start=6)
    rule = {"trigger": "after_completion", "frequency": "weekly", "interval": 2, "weekdays": [6]}
    s = schedules.add("Sundays", {**rule, "starts_on": "2026-12-05"})
    assert open_run(schedule_queries, s).due == date(2026, 12, 13)
    preview = schedule_queries.preview({**rule, "starts_on": "2026-12-05"}, 2)
    assert [p["due"] for p in preview] == ["2026-12-13", "2026-12-27"]
