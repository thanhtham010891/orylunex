import json
from datetime import date, timedelta

import pytest

from orylunex.core.errors import VersionConflictError


@pytest.fixture
def settings(services):
    return services.settings


def org_events(db):
    return [
        (r["type"], r["changes"])
        for r in db.query("SELECT type, changes FROM events WHERE task_id IS NULL AND schedule_id IS NULL ORDER BY id")
    ]


def test_defaults_are_unconfirmed_utc(settings):
    s = settings.get()
    assert (s.timezone, s.week_start, s.trash_retention_days, s.confirmed, s.version) == ("UTC", 0, 30, False, 1)


def test_update_confirms_and_records_the_change(settings, db, clock):
    saved = settings.update(expected_version=1, timezone="Asia/Ho_Chi_Minh", week_start=6)
    assert (saved.timezone, saved.week_start, saved.version) == ("Asia/Ho_Chi_Minh", 6, 2)
    assert saved.confirmed_at == clock.now
    assert settings.get() == saved
    assert org_events(db) == [
        (
            "settings_changed",
            '{"timezone": {"from": "UTC", "to": "Asia/Ho_Chi_Minh"}, "week_start": {"from": 0, "to": 6}}',
        )
    ]


def test_saving_unchanged_settings_confirms_them_once(settings, db, clock):
    first = settings.update(timezone="UTC")
    assert first.confirmed and first.version == 2
    clock.now += timedelta(hours=1)
    again = settings.update(timezone="UTC")
    assert again == first  # no-op: confirmed_at keeps the first save
    later = settings.update(week_start=6)
    assert later.confirmed_at == first.confirmed_at
    assert [e[0] for e in org_events(db)] == ["settings_changed", "settings_changed"]


@pytest.mark.parametrize(
    "changes",
    [
        {"timezone": "Mars/Olympus"},
        {"timezone": "../../etc/passwd"},
        {"timezone": "/usr/share/zoneinfo/UTC"},
        {"timezone": "EST5EDT,M3.2.0,M11.1.0"},
        {"timezone": ""},
        {"week_start": 1},
        {"week_start": True},
        {"trash_retention_days": 6},
        {"trash_retention_days": 91},
        {"trash_retention_days": 30.0},
        {"color": "red"},
        {},
    ],
)
def test_invalid_changes_are_refused_and_change_nothing(settings, changes):
    with pytest.raises(ValueError):
        settings.update(**changes)
    assert settings.get().version == 1


def test_outdated_version_is_a_conflict(settings):
    settings.update(timezone="Europe/Berlin")
    with pytest.raises(VersionConflictError) as err:
        settings.update(expected_version=1, timezone="Asia/Tokyo")
    assert err.value.current.timezone == "Europe/Berlin"


def test_retention_moves_purge_dates_and_purges_sooner(services, clock, queries):
    tasks, settings = services.tasks, services.settings
    task = tasks.delete(tasks.add("Old").id)
    assert queries.purge_at(task) == clock.now + timedelta(days=30)
    settings.update(trash_retention_days=7)
    assert queries.purge_at(task) == clock.now + timedelta(days=7)
    clock.now += timedelta(days=8)
    assert tasks.purge_expired() == 1


def test_schedule_retention_follows_the_setting(services, clock):
    schedule = services.schedules.add(
        "Weekly", {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-10"}
    )
    trashed = services.schedules.delete(schedule.id)
    services.settings.update(trash_retention_days=90)
    assert services.schedule_queries.purge_at(trashed) == clock.now + timedelta(days=90)


def test_working_days_default_to_every_day_and_record_lists(settings, db):
    assert settings.get().working_days == frozenset(range(7))
    saved = settings.update(working_days=[4, 0, 1, 2, 3])
    assert saved.working_days == frozenset({0, 1, 2, 3, 4})
    assert saved.to_dict()["working_days"] == [0, 1, 2, 3, 4]
    assert org_events(db)[-1] == (
        "settings_changed",
        '{"working_days": {"from": [0, 1, 2, 3, 4, 5, 6], "to": [0, 1, 2, 3, 4]}}',
    )


@pytest.mark.parametrize("value", [[], [0, 0], [7], [-1], [True], ["1"], [0, 1, 2, 3, 4, 5, 6, 0], "0,1", None])
def test_invalid_working_days_are_refused(settings, value):
    with pytest.raises(ValueError):
        settings.update(working_days=value)
    assert settings.get().version == 1


TET = {"date": "2027-02-06", "name": "Tết", "yearly": False}
NEW_YEAR = {"date": "2026-01-01", "name": "New Year", "yearly": True}


def test_holidays_are_replaced_sorted_and_recorded(settings, db):
    assert settings.holidays() == []
    saved = settings.set_holidays([TET, {**NEW_YEAR, "name": "  New Year  "}], expected_version=1)
    assert [h.to_dict() for h in saved] == [NEW_YEAR, TET]
    assert settings.get().version == 2
    assert not settings.get().confirmed  # holidays do not confirm the time zone
    assert [h.to_dict() for h in settings.holidays()] == [NEW_YEAR, TET]
    assert org_events(db)[-1][0] == "settings_changed"
    assert json.loads(org_events(db)[-1][1]) == {"holidays": {"from": [], "to": [NEW_YEAR, TET]}}
    # The same list again is a no-op; an empty list removes them all.
    settings.set_holidays([TET, NEW_YEAR], expected_version=2)
    assert settings.get().version == 2 and len(org_events(db)) == 1
    settings.set_holidays([], expected_version=2)
    assert settings.holidays() == [] and settings.get().version == 3


def test_holiday_dates_expand_yearly_ones(settings):
    settings.set_holidays([NEW_YEAR, TET])
    assert settings.holiday_dates(date(2026, 12, 1), date(2027, 3, 1)) == {
        date(2027, 1, 1): "New Year",
        date(2027, 2, 6): "Tết",
    }


def test_holidays_with_an_outdated_version_are_a_conflict(settings):
    settings.update(week_start=6)
    with pytest.raises(VersionConflictError):
        settings.set_holidays([TET], expected_version=1)
    assert settings.holidays() == []


@pytest.mark.parametrize(
    "value",
    [
        [TET, {**TET, "name": "Again"}],  # same date
        [NEW_YEAR, {"date": "2030-01-01", "name": "Again"}],  # a one-off on a yearly day
        [{**NEW_YEAR, "date": "2020-01-01"}, NEW_YEAR],  # two yearly on the same day
        [{**TET, "name": ""}],
        [{**TET, "name": "   "}],
        [{**TET, "name": "x" * 51}],
        [{**TET, "date": "2027-02-30"}],
        [{**TET, "date": 20270206}],
        [{**TET, "yearly": 1}],
        [{**TET, "color": "red"}],
        ["2027-02-06"],
        "2027-02-06",
        [{"date": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}", "name": f"H{i}"} for i in range(101)],
    ],
)
def test_invalid_holidays_are_refused(settings, value):
    with pytest.raises(ValueError):
        settings.set_holidays(value)
    assert settings.holidays() == [] and settings.get().version == 1


def test_a_hundred_holidays_are_allowed(settings):
    many = [{"date": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}", "name": f"H{i}"} for i in range(100)]
    assert len(settings.set_holidays(many)) == 100


DEFAULTS = [
    {"name": "To do", "color": "slate", "category": "open", "position": 0},
    {"name": "In progress", "color": "blue", "category": "in_progress", "position": 0},
    {"name": "On hold", "color": "amber", "category": "pending", "position": 0},
    {"name": "Done", "color": "green", "category": "done", "position": 0},
]
MINE = [
    {"name": "Review", "color": "violet", "category": "in_progress"},
    {"name": "Backlog", "color": "slate", "category": "open"},
    {"name": "To do", "color": "teal", "category": "open"},
    {"name": "Doing", "color": "blue", "category": "in_progress"},
    {"name": "Waiting for customer", "color": "amber", "category": "pending"},
    {"name": "Done", "color": "green", "category": "done"},
]


def test_default_statuses_start_as_the_built_in_ones(settings):
    assert settings.default_statuses() == DEFAULTS


def test_default_statuses_are_replaced_in_order_and_recorded(settings, db):
    saved = settings.set_default_statuses(MINE, expected_version=1)
    assert [(s["name"], s["category"], s["position"]) for s in saved] == [
        ("Backlog", "open", 0),
        ("To do", "open", 1),
        ("Review", "in_progress", 0),
        ("Doing", "in_progress", 1),
        ("Waiting for customer", "pending", 0),
        ("Done", "done", 0),
    ]
    assert settings.default_statuses() == saved
    assert settings.get().version == 2
    changes = json.loads(org_events(db)[-1][1])
    assert changes["default_statuses"]["from"][0] == {"name": "To do", "color": "slate", "category": "open"}
    assert [s["name"] for s in changes["default_statuses"]["to"]][:2] == ["Backlog", "To do"]
    # The same list again changes nothing.
    settings.set_default_statuses(MINE, expected_version=2)
    assert settings.get().version == 2 and len(org_events(db)) == 1


def test_new_projects_copy_the_default_statuses_and_old_ones_keep_theirs(services):
    old = services.projects.add("Old")
    services.settings.set_default_statuses(MINE)
    new = services.projects.add("New")
    assert [s.name for s in services.projects.statuses(old.id)] == ["To do", "In progress", "On hold", "Done"]
    statuses = services.projects.statuses(new.id)
    assert [(s.name, s.color, s.position) for s in statuses] == [
        ("Backlog", "slate", 0),
        ("To do", "teal", 1),
        ("Review", "violet", 0),
        ("Doing", "blue", 1),
        ("Waiting for customer", "amber", 0),
        ("Done", "green", 0),
    ]
    # A new task of the project gets the first open status: Backlog.
    task = services.tasks.add("T", project_id=new.id)
    assert task.status_id == statuses[0].id


def test_default_statuses_with_an_outdated_version_are_a_conflict(settings):
    settings.update(week_start=6)
    with pytest.raises(VersionConflictError):
        settings.set_default_statuses(MINE, expected_version=1)
    assert settings.default_statuses() == DEFAULTS


@pytest.mark.parametrize(
    "value",
    [
        [s for s in MINE if s["category"] != "pending"],  # a category without a status
        [*MINE, {"name": "done", "color": "green", "category": "done"}],  # same name, case ignored
        [{**MINE[0], "color": "black"}, *MINE[1:]],
        [{**MINE[0], "name": " "}, *MINE[1:]],
        [{**MINE[0], "name": "x" * 31}, *MINE[1:]],
        [{**MINE[0], "category": "missed"}, *MINE[1:]],
        [{**MINE[0], "id": 1}, *MINE[1:]],
        MINE + [{"name": f"Extra {i}", "color": "slate", "category": "open"} for i in range(7)],  # 13 statuses
    ],
)
def test_invalid_default_statuses_are_refused(settings, value):
    with pytest.raises(ValueError):
        settings.set_default_statuses(value)
    assert settings.default_statuses() == DEFAULTS and settings.get().version == 1


def test_without_org_defaults_new_projects_get_the_built_in_statuses(services, db):
    db.query("DELETE FROM org_default_statuses")
    project = services.projects.add("P")
    assert [s.name for s in services.projects.statuses(project.id)] == ["To do", "In progress", "On hold", "Done"]


@pytest.mark.parametrize(
    ("write", "call"),
    [
        ("update", lambda s: s.update(timezone="Asia/Tokyo")),
        ("set_holidays", lambda s: s.set_holidays([TET])),
        ("set_default_statuses", lambda s: s.set_default_statuses(MINE)),
    ],
)
def test_a_write_that_finds_another_version_is_a_conflict_and_records_nothing(settings, db, monkeypatch, write, call):
    """Another process saved between the read and the write: the write finds another version and stores nothing."""
    settings.holidays()
    monkeypatch.setattr(settings._settings, write, lambda *_args, **_kwargs: False)
    with pytest.raises(VersionConflictError, match="someone else") as err:
        call(settings)
    assert err.value.current.version == 1
    assert org_events(db) == []
    monkeypatch.undo()
    assert settings.get().timezone == "UTC"
    assert settings.holidays() == []
