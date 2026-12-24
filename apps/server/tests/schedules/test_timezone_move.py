"""Moving fixed schedules to the org's new time zone."""

from datetime import UTC, datetime

import pytest

from orylunex.schedules.models import ScheduleState


def fixed(zone: str) -> dict:
    return {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "18:00", "timezone": zone}


@pytest.fixture
def schedules(services):
    return services.schedules


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_only_schedules_in_the_old_zone_move(schedules):
    # The clock is Dec 10, 09:00 UTC: 18:00 in Ho Chi Minh City (UTC+7) is 11:00 UTC.
    moving = schedules.add("Report", fixed("Asia/Ho_Chi_Minh"))
    paused = schedules.pause(schedules.add("Paused", fixed("Asia/Ho_Chi_Minh")).id)
    trashed = schedules.add("Trashed", fixed("Asia/Ho_Chi_Minh"))
    schedules.delete(trashed.id)
    other = schedules.add("Paris", fixed("Europe/Paris"))
    after = schedules.add("Plants", {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-10"})
    assert moving.next_run_at == utc(2026, 12, 10, 11, 0)

    assert schedules.move_timezone("Asia/Ho_Chi_Minh", "Europe/Berlin") == 2

    moved = schedules.get(moving.id)
    assert moved.rule["timezone"] == "Europe/Berlin"
    assert moved.next_run_at == utc(2026, 12, 10, 17, 0)  # 18:00 in Berlin (UTC+1)
    still_paused = schedules.get(paused.id)
    assert (still_paused.rule["timezone"], still_paused.state) == ("Europe/Berlin", ScheduleState.PAUSED)
    assert schedules._schedules.get(trashed.id).rule["timezone"] == "Asia/Ho_Chi_Minh"
    assert schedules.get(other.id).rule["timezone"] == "Europe/Paris"
    assert schedules.get(after.id).rule == after.rule


def test_each_moved_schedule_gets_one_rule_event(schedules, schedule_queries):
    s = schedules.add("Report", fixed("Asia/Ho_Chi_Minh"))
    schedules.move_timezone("Asia/Ho_Chi_Minh", "Asia/Tokyo")
    events, _ = schedule_queries.history(s.id)
    updates = [e for e in events if e.type == "updated"]
    assert len(updates) == 1
    assert updates[0].changes["rule"]["from"]["timezone"] == "Asia/Ho_Chi_Minh"
    assert updates[0].changes["rule"]["to"]["timezone"] == "Asia/Tokyo"


def test_open_runs_keep_their_dates(schedules, services, clock, schedule_queries):
    s = schedules.add("Report", fixed("Asia/Ho_Chi_Minh"))
    clock.now = utc(2026, 12, 10, 11, 0)
    schedules.run_due()
    (run,) = schedule_queries.runs(s.id)
    schedules.move_timezone("Asia/Ho_Chi_Minh", "Europe/Berlin")
    assert services.tasks.get(run.id).due_at == run.due_at


def test_the_move_is_all_or_nothing(schedules, monkeypatch, schedule_queries):
    first = schedules.add("One", fixed("Asia/Ho_Chi_Minh"))
    second = schedules.add("Two", fixed("Asia/Ho_Chi_Minh"))
    update = schedules.update
    calls = []

    def failing_update(schedule_id, *args, **kwargs):
        calls.append(schedule_id)
        if len(calls) == 2:
            raise RuntimeError("disk full")
        return update(schedule_id, *args, **kwargs)

    monkeypatch.setattr(schedules, "update", failing_update)
    with pytest.raises(RuntimeError):
        schedules.move_timezone("Asia/Ho_Chi_Minh", "Europe/Berlin")
    monkeypatch.undo()
    assert [schedules.get(i).rule["timezone"] for i in (first.id, second.id)] == ["Asia/Ho_Chi_Minh"] * 2
    assert [e.type for e in schedule_queries.history(first.id)[0]] == ["created"]


@pytest.mark.parametrize("zones", [("Asia/Ho_Chi_Minh", "Nowhere/City"), ("../etc/passwd", "UTC")])
def test_unknown_zones_are_refused(schedules, zones):
    with pytest.raises(ValueError):
        schedules.move_timezone(*zones)


def test_a_move_west_gives_no_second_run_to_a_day_that_has_one(schedules, clock, schedule_queries):
    # 09:00 in Ho Chi Minh City (02:00 UTC) has run on Dec 11; 09:00 in New York that day is 14:00 UTC.
    clock.now = utc(2026, 12, 10, 9, 0)
    s = schedules.add("Report", {**fixed("Asia/Ho_Chi_Minh"), "time": "09:00"})
    clock.now = utc(2026, 12, 11, 2, 0)
    schedules.run_due()
    (first,) = schedule_queries.runs(s.id)
    schedules.move_timezone("Asia/Ho_Chi_Minh", "America/New_York")
    assert schedules.get(s.id).next_run_at == utc(2026, 12, 12, 14, 0)  # Dec 12, not Dec 11 again
    clock.now = utc(2026, 12, 11, 14, 1)
    schedules.run_due()
    assert [(r.due.isoformat(), r.status.value) for r in schedule_queries.runs(s.id)] == [("2026-12-11", "open")]
    assert schedule_queries.runs(s.id)[0].id == first.id


def test_a_later_time_gives_no_second_run_to_a_day_that_has_one(schedules, clock, schedule_queries):
    s = schedules.add("Report", {**fixed("UTC"), "time": "08:00"})
    clock.now = utc(2026, 12, 11, 8, 0)
    schedules.run_due()
    schedules.update(s.id, rule={**s.rule, "time": "20:00"})
    assert schedules.get(s.id).next_run_at == utc(2026, 12, 12, 20, 0)


def test_a_run_keeps_the_zone_its_time_was_set_in(schedules, clock, schedule_queries, client, services):
    s = schedules.add("Report", {**fixed("Asia/Ho_Chi_Minh"), "time": "09:00", "missed": "stack"})
    clock.now = utc(2026, 12, 11, 2, 0)
    schedules.run_due()
    schedules.move_timezone("Asia/Ho_Chi_Minh", "America/New_York")
    clock.now = utc(2026, 12, 12, 14, 0)
    schedules.run_due()
    schedules.move_timezone("America/New_York", "Europe/Paris")
    new, old = schedule_queries.run_refs(s.id)[0]
    assert (old["due_at"], old["timezone"]) == (utc(2026, 12, 11, 2, 0), "Asia/Ho_Chi_Minh")  # 09:00 on its due date
    assert (new["due_at"], new["timezone"]) == (utc(2026, 12, 12, 14, 0), "America/New_York")
    assert schedule_queries.run_timezones([old["id"], new["id"]]) == {
        old["id"]: "Asia/Ho_Chi_Minh",
        new["id"]: "America/New_York",
    }
