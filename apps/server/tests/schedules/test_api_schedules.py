"""HTTP routes of schedules."""

import itertools
from datetime import UTC, datetime

import pytest
from signing import make_app, signed_in

from orylunex import config
from orylunex.core.db import Database
from orylunex.services import build_services

RULE = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}


@pytest.mark.parametrize("path", ["/schedules", "/schedules/new", "/schedules/1", "/schedules/1/edit"])
def test_schedule_ui_routes_serve_html_shell(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert "<title>Orylunex</title>" in res.text


def add_schedule(client, title="Weekly report", **fields):
    res = client.post("/api/schedules", json={"title": title, "rule": RULE, **fields})
    assert res.status_code == 201, res.text
    return res.json()


def test_create_returns_the_schedule_with_its_first_run(client):
    schedule = add_schedule(client, tags=["work"])
    assert schedule["rule"] == {
        **RULE,
        "kind": "rule",
        "interval": 1,
        "weekdays": [],
        "basis": "due",
        "until": None,
        "max_runs": None,
        "span_days": 0,
    }
    assert (schedule["state"], schedule["version"], schedule["run_count"], schedule["next_due"]) == (
        "active",
        1,
        1,
        "2026-12-07",
    )
    (run,) = schedule["open_runs"]
    assert (run["type"], run["schedule"], run["title"]) == (
        "schedule",
        {"id": schedule["id"], "run_no": 1},
        "Weekly report",
    )


@pytest.mark.parametrize(
    "rule",
    [
        {**RULE, "trigger": "fixed"},
        {**RULE, "frequency": "hourly"},
        {**RULE, "starts_on": "2026-12-7"},
        {**RULE, "interval": "2"},
        {**RULE, "time": "08:00"},
        {key: value for key, value in RULE.items() if key != "starts_on"},
    ],
)
def test_create_rejects_bad_rules(client, rule):
    assert client.post("/api/schedules", json={"title": "X", "rule": rule}).status_code == 422
    assert client.get("/api/schedules").json() == []


def test_create_rejects_unknown_fields(client):
    assert client.post("/api/schedules", json={"title": "X", "rule": RULE, "state": "paused"}).status_code == 422


def test_list_and_get(client):
    schedule = add_schedule(client)
    listed = client.get("/api/schedules").json()
    assert [s["id"] for s in listed] == [schedule["id"]]
    assert "open_runs" not in listed[0]
    assert client.get(f"/api/schedules/{schedule['id']}").json()["open_runs"][0]["schedule"]["run_no"] == 1
    assert client.get("/api/schedules?state=paused").json() == []
    assert client.get("/api/schedules/999").status_code == 404
    assert client.get("/api/schedules?color=red").status_code == 422


def test_the_schedules_can_be_counted_without_loading_them(client):
    """The sidebar shows how many schedules are active: it asks for one, and reads the total."""
    ids = [add_schedule(client, f"S{n}")["id"] for n in range(3)]
    client.post(f"/api/schedules/{ids[1]}/pause")
    res = client.get("/api/schedules?state=active&limit=1")
    assert [s["id"] for s in res.json()] == [ids[0]]
    assert res.headers["X-Total-Count"] == "2"
    assert client.get("/api/schedules").headers["X-Total-Count"] == "3"
    assert client.get("/api/schedules?limit=0").status_code == 422


def test_completing_a_run_creates_the_next(client):
    schedule = add_schedule(client)
    run = schedule["open_runs"][0]
    res = client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "status": "skipped"})
    assert res.status_code == 200, res.text
    after = client.get(f"/api/schedules/{schedule['id']}").json()
    assert [r["schedule"]["run_no"] for r in after["open_runs"]] == [2]
    assert after["counts"]["skipped"] == 1


def test_update_is_versioned(client):
    schedule = add_schedule(client)
    res = client.patch(f"/api/schedules/{schedule['id']}", json={"version": 1, "title": "Report", "priority": "high"})
    assert res.status_code == 200
    assert (res.json()["title"], res.json()["open_runs"][0]["priority"]) == ("Report", "high")
    stale = client.patch(f"/api/schedules/{schedule['id']}", json={"version": 1, "title": "Mine"})
    assert stale.status_code == 409
    assert (stale.json()["code"], stale.json()["current"]["title"]) == ("version_conflict", "Report")


@pytest.mark.parametrize(
    "body",
    [
        {"version": 1},
        {"version": 1, "title": None},
        {"version": 1, "rule": None},
        {"version": 1, "state": "ended"},
        {"title": "No version"},
    ],
)
def test_update_rejects_bad_bodies(client, body):
    schedule = add_schedule(client)
    assert client.patch(f"/api/schedules/{schedule['id']}", json=body).status_code == 422


def test_update_rule(client):
    schedule = add_schedule(client)
    res = client.patch(f"/api/schedules/{schedule['id']}", json={"version": 1, "rule": {**RULE, "interval": 2}})
    assert res.json()["rule"]["interval"] == 2


def test_pause_and_resume(client):
    schedule = add_schedule(client)
    assert client.post(f"/api/schedules/{schedule['id']}/pause").json()["state"] == "paused"
    assert client.post(f"/api/schedules/{schedule['id']}/resume").json()["state"] == "active"


def test_runs_and_history(client):
    schedule = add_schedule(client)
    run = schedule["open_runs"][0]
    client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "status": "done"})
    res = client.get(f"/api/schedules/{schedule['id']}/runs")
    runs = res.json()
    assert [(r["run_no"], r["status"]) for r in runs] == [(2, "open"), (1, "done")]  # newest first
    assert res.headers["X-Total-Count"] == "2"
    assert set(runs[0]) == {"id", "run_no", "due", "due_at", "timezone", "status", "completed_at"}
    assert len(client.get(f"/api/schedules/{schedule['id']}/runs?from=2026-12-08").json()) == 1
    assert len(client.get(f"/api/schedules/{schedule['id']}/runs?to=2026-12-07").json()) == 1
    assert client.get(f"/api/schedules/{schedule['id']}/runs?from=2026-12-09&to=2026-12-08").status_code == 422
    history = client.get(f"/api/schedules/{schedule['id']}/history")
    assert (history.headers["X-Total-Count"], history.json()[0]["type"]) == ("1", "created")


def test_runs_come_one_page_at_a_time(client):
    schedule = add_schedule(client)
    for _ in range(3):
        run = client.get(f"/api/schedules/{schedule['id']}").json()["open_runs"][0]
        client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "status": "done"})
    res = client.get(f"/api/schedules/{schedule['id']}/runs?limit=2&offset=1")
    assert [r["run_no"] for r in res.json()] == [3, 2]
    assert res.headers["X-Total-Count"] == "4"
    assert client.get(f"/api/schedules/{schedule['id']}/runs?limit=201").status_code == 422


def test_preview_of_a_schedule_goes_on_after_its_runs(client):
    schedule = add_schedule(client, rule={**RULE, "max_runs": 3})
    run = schedule["open_runs"][0]
    client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "status": "done"})
    body = {"rule": {**RULE, "max_runs": 3}, "count": 5}
    assert [p["due"] for p in client.post("/api/schedules/preview", json=body).json()] == [
        "2026-12-07",
        "2026-12-14",
        "2026-12-21",
    ]
    res = client.post("/api/schedules/preview", json={**body, "schedule_id": schedule["id"]})
    assert [p["due"] for p in res.json()] == ["2026-12-21"]  # runs 1 and 2 exist: one run is left
    assert client.post("/api/schedules/preview", json={**body, "schedule_id": 999}).status_code == 404


def test_run_cannot_be_deleted_alone(client):
    schedule = add_schedule(client)
    run = schedule["open_runs"][0]
    res = client.delete(f"/api/tasks/{run['id']}", params={"version": run["version"]})
    assert res.status_code == 409
    assert (res.json()["code"], res.json()["schedule_id"]) == ("schedule_run", schedule["id"])


def test_run_due_cannot_be_moved(client):
    run = add_schedule(client)["open_runs"][0]
    res = client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "due": "2026-12-08"})
    assert res.status_code == 422


def test_task_list_filters_runs_of_a_schedule(client):
    schedule = add_schedule(client)
    client.post("/api/tasks", json={"title": "Normal"})
    runs = client.get(f"/api/tasks?schedule_id={schedule['id']}").json()
    assert [t["schedule"]["id"] for t in runs] == [schedule["id"]]
    assert client.get("/api/tasks?schedule_id=0").status_code == 422


def test_trash_flow(client):
    schedule = add_schedule(client)
    deleted = client.delete(f"/api/schedules/{schedule['id']}")
    assert deleted.status_code == 200 and deleted.json()["deleted_at"] is not None
    assert client.get("/api/tasks").json() == []
    assert client.get("/api/trash").json() == []
    trashed = client.get("/api/trash/schedules").json()
    assert [s["id"] for s in trashed] == [schedule["id"]] and trashed[0]["purge_at"]
    assert client.post(f"/api/schedules/{schedule['id']}/restore").status_code == 200
    assert len(client.get("/api/tasks").json()) == 1


def test_the_trashed_schedules_come_in_pages_with_their_total(client):
    ids = [add_schedule(client)["id"] for _ in range(3)]
    for schedule_id in ids:
        client.delete(f"/api/schedules/{schedule_id}")

    first = client.get("/api/trash/schedules?limit=2")
    assert [s["id"] for s in first.json()] == [ids[2], ids[1]]  # most recently deleted first
    assert first.headers["X-Total-Count"] == "3"
    rest = client.get("/api/trash/schedules?limit=2&offset=2")
    assert [s["id"] for s in rest.json()] == [ids[0]]
    assert rest.headers["X-Total-Count"] == "3"
    assert client.get("/api/trash/schedules?limit=201").status_code == 422


def test_purge_one(client):
    schedule = add_schedule(client)
    client.delete(f"/api/schedules/{schedule['id']}")
    assert client.delete(f"/api/trash/schedules/{schedule['id']}").status_code == 204
    assert client.get("/api/trash/schedules").json() == []
    assert client.delete(f"/api/trash/schedules/{schedule['id']}").status_code == 404


def test_emptying_the_trash_includes_schedules(client):
    schedule = add_schedule(client)
    task = client.post("/api/tasks", json={"title": "Normal"}).json()
    client.delete(f"/api/schedules/{schedule['id']}")
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.delete("/api/trash").json() == {"deleted": 2}
    assert client.get("/api/trash/schedules").json() == []


# ---------------- fixed schedules ----------------

FIXED = {
    "trigger": "fixed",
    "frequency": "daily",
    "starts_on": "2026-12-07",
    "time": "08:00",
    "timezone": "Asia/Ho_Chi_Minh",
}


def test_create_fixed_schedule(client):
    res = client.post(
        "/api/schedules", json={"title": "Standup", "rule": {**FIXED, "time": "23:59", "missed": "stack"}}
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert (body["rule"]["missed"], body["rule"]["time"], body["rule"]["timezone"]) == (
        "stack",
        "23:59",
        "Asia/Ho_Chi_Minh",
    )
    assert "basis" not in body["rule"]
    assert body["next_run_at"] is not None


def test_date_only_fixed_schedule_gets_todays_run_at_once(client):
    body = client.post("/api/schedules", json={"title": "Plants", "rule": {**FIXED, "time": None}}).json()
    (run,) = body["open_runs"]
    assert run["due_at"] is None


@pytest.mark.parametrize(
    "rule",
    [
        {**FIXED, "timezone": "Mars/Olympus"},
        {**FIXED, "timezone": "../../etc/passwd"},
        {key: value for key, value in FIXED.items() if key != "timezone"},
        {**FIXED, "time": "24:00"},
        {**FIXED, "missed": "later"},
        {**FIXED, "basis": "due"},
        {**RULE, "timezone": "Asia/Ho_Chi_Minh"},
    ],
)
def test_fixed_rule_validation(client, rule):
    assert client.post("/api/schedules", json={"title": "X", "rule": rule}).status_code == 422


def test_switch_trigger_with_patch(client):
    schedule = add_schedule(client)
    res = client.patch(f"/api/schedules/{schedule['id']}", json={"version": schedule["version"], "rule": FIXED})
    assert res.status_code == 200, res.text
    assert res.json()["rule"]["trigger"] == "fixed" and res.json()["next_run_at"] is not None


def test_preview(client):
    res = client.post("/api/schedules/preview", json={"rule": FIXED, "count": 3})
    assert res.status_code == 200, res.text
    assert len(res.json()) == 3 and all(p["local"].endswith("T08:00:00+07:00") for p in res.json())
    assert client.post("/api/schedules/preview", json={"rule": FIXED, "count": 11}).status_code == 422


def test_preview_after_completion(client):
    res = client.post("/api/schedules/preview", json={"rule": RULE, "count": 2})
    assert [p["due"] for p in res.json()] == ["2026-12-07", "2026-12-14"]


CRON = {
    "trigger": "fixed",
    "kind": "cron",
    "expr": "0 9 * * mon-fri",
    "starts_on": "2026-12-07",
    "timezone": "Asia/Ho_Chi_Minh",
}


def test_create_cron_schedule(client):
    res = client.post("/api/schedules", json={"title": "Standup", "rule": {**CRON, "expr": "0 9 * * MON-FRI"}})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["rule"] == {
        "trigger": "fixed",
        "kind": "cron",
        "expr": "0 9 * * mon-fri",
        "starts_on": "2026-12-07",
        "until": None,
        "max_runs": None,
        "span_days": 0,
        "timezone": "Asia/Ho_Chi_Minh",
        "missed": "skip",
    }
    assert body["next_run_at"] is not None


@pytest.mark.parametrize(
    "rule",
    [
        {**CRON, "expr": "*/5 * * * *"},  # too often
        {**CRON, "expr": "0 9 * *"},
        {**CRON, "expr": "0 9 L * *"},
        {**CRON, "expr": "0 0 30 2 *"},  # never matches
        {**CRON, "expr": "0 9 * * 1" + ",1" * 60},  # too long
        {**CRON, "expr": 900},
        {key: value for key, value in CRON.items() if key != "expr"},
        {**CRON, "frequency": "daily"},
        {**CRON, "time": "08:00"},
        {**CRON, "trigger": "after_completion"},
        {**CRON, "kind": "interval"},
        {**FIXED, "frequency": None},  # a pattern rule needs a frequency
    ],
)
def test_cron_rule_validation(client, rule):
    assert client.post("/api/schedules", json={"title": "X", "rule": rule}).status_code == 422


def test_switch_to_cron_with_patch(client):
    schedule = add_schedule(client)
    res = client.patch(f"/api/schedules/{schedule['id']}", json={"version": schedule["version"], "rule": CRON})
    assert res.status_code == 200, res.text
    assert res.json()["rule"]["kind"] == "cron" and "frequency" not in res.json()["rule"]


def test_preview_cron(client):
    res = client.post("/api/schedules/preview", json={"rule": {**CRON, "expr": "0 9,17 * * *"}, "count": 4})
    assert res.status_code == 200, res.text
    # Which run comes first depends on the time the test runs (the app's real clock); the exact order is tested
    # with a fixed clock in test_scheduler.py. Here: the two times of the expression alternate, in time order.
    times = [p["local"][11:16] for p in res.json()]
    assert sorted(set(times)) == ["09:00", "17:00"] and all(a != b for a, b in itertools.pairwise(times))
    assert [p["at"] for p in res.json()] == sorted(p["at"] for p in res.json())
    res = client.post("/api/schedules/preview", json={"rule": {**CRON, "expr": "* * * * *"}})
    assert res.status_code == 422 and "15 minutes" in res.text


def test_startup_creates_runs_that_came_due_while_stopped(tmp_path, static_dir):
    db_path = tmp_path / "orylunex.db"
    db = Database(db_path)
    past = build_services(db, tmp_path / "files", clock=lambda: datetime(2026, 1, 5, 0, 0, tzinfo=UTC))
    schedule = past.schedules.add("Report", {**FIXED, "starts_on": "2026-01-05"})
    assert past.schedule_queries.runs(schedule.id) == []
    db.close()

    with signed_in(make_app(db_path, static_dir=static_dir)) as test_client:
        body = test_client.get(f"/api/schedules/{schedule.id}").json()
    assert [r["schedule"]["run_no"] for r in body["open_runs"]] == [1]  # skip: only the latest passed time


def test_a_run_at_a_time_carries_its_schedules_time_zone(tmp_path, static_dir):
    db_path = tmp_path / "orylunex.db"
    db = Database(db_path)
    past = build_services(db, tmp_path / "files", clock=lambda: datetime(2026, 1, 5, 0, 0, tzinfo=UTC))
    timed = past.schedules.add("Report", {**FIXED, "starts_on": "2026-01-05", "timezone": "America/New_York"})
    past.schedules.add("Plants", {**FIXED, "starts_on": "2026-01-05", "time": None})
    db.close()

    with signed_in(make_app(db_path, static_dir=static_dir)) as test_client:
        tasks = test_client.get("/api/tasks").json()
        (run,) = test_client.get(f"/api/schedules/{timed.id}").json()["open_runs"]
    zones = {t["title"]: t["schedule_timezone"] for t in tasks}
    assert zones == {"Report": "America/New_York", "Plants": None}
    assert run["schedule_timezone"] == "America/New_York"


@pytest.mark.parametrize("value, expected", [("", 60), ("0", 0), ("15", 15)])
def test_scheduler_interval_setting(monkeypatch, value, expected):
    monkeypatch.setenv("ORYLUNEX_SCHEDULER_INTERVAL", value)
    assert config.scheduler_interval() == expected


@pytest.mark.parametrize("value", ["-1", "abc", "3601"])
def test_scheduler_interval_rejects_bad_values(monkeypatch, value):
    monkeypatch.setenv("ORYLUNEX_SCHEDULER_INTERVAL", value)
    with pytest.raises(ValueError, match="ORYLUNEX_SCHEDULER_INTERVAL"):
        config.scheduler_interval()


def test_move_schedules_to_another_time_zone(client):
    rule = {
        "trigger": "fixed",
        "frequency": "daily",
        "starts_on": "2026-12-10",
        "time": "18:00",
        "timezone": "Asia/Ho_Chi_Minh",
    }
    created = client.post("/api/schedules", json={"title": "Report", "rule": rule}).json()
    res = client.post("/api/schedules/timezone", json={"from": "Asia/Ho_Chi_Minh", "to": "Europe/Berlin"})
    assert res.status_code == 200 and res.json() == {"changed": 1}
    assert client.get(f"/api/schedules/{created['id']}").json()["rule"]["timezone"] == "Europe/Berlin"
    for body in ({"from": "Asia/Ho_Chi_Minh", "to": "Nowhere/City"}, {"from_": "UTC", "to": "UTC"}, {"to": "UTC"}):
        assert client.post("/api/schedules/timezone", json=body).status_code == 422
