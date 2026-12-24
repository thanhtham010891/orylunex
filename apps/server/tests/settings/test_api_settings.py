import pytest


def test_get_and_patch(client):
    data = client.get("/api/settings").json()
    assert {k: data[k] for k in ("timezone", "week_start", "trash_retention_days", "confirmed", "version")} == {
        "timezone": "UTC",
        "week_start": 0,
        "trash_retention_days": 30,
        "confirmed": False,
        "version": 1,
    }
    assert len(data["today"]) == 10

    res = client.patch("/api/settings", json={"version": 1, "timezone": "Asia/Ho_Chi_Minh", "trash_retention_days": 14})
    assert res.status_code == 200
    assert res.json()["confirmed"] is True and res.json()["version"] == 2
    assert client.get("/api/settings").json()["timezone"] == "Asia/Ho_Chi_Minh"


@pytest.mark.parametrize(
    "body",
    [
        {"version": 1, "timezone": "Nowhere/City"},
        {"version": 1, "week_start": 3},
        {"version": 1, "week_start": "6"},
        {"version": 1, "trash_retention_days": 100},
        {"version": 1, "timezone": None},
        {"version": 1, "theme": "dark"},
        {"version": 1},
        {"timezone": "UTC"},
    ],
)
def test_bad_bodies_are_422(client, body):
    assert client.patch("/api/settings", json=body).status_code == 422


def test_version_conflict_returns_the_current_settings(client):
    client.patch("/api/settings", json={"version": 1, "week_start": 6})
    res = client.patch("/api/settings", json={"version": 1, "week_start": 0})
    assert res.status_code == 409
    assert res.json()["current"]["week_start"] == 6


def test_working_days(client):
    assert client.get("/api/settings").json()["working_days"] == [0, 1, 2, 3, 4, 5, 6]
    res = client.patch("/api/settings", json={"version": 1, "working_days": [0, 1, 2, 3, 4]})
    assert res.status_code == 200 and res.json()["working_days"] == [0, 1, 2, 3, 4]
    for bad in ([], [0, 0], [7], [True], "0", None):
        assert client.patch("/api/settings", json={"version": 2, "working_days": bad}).status_code == 422


def test_holidays(client):
    assert client.get("/api/settings").json()["holidays"] == []
    body = {
        "version": 1,
        "holidays": [{"date": "2027-02-06", "name": "Tết"}, {"date": "2026-04-30", "name": "30/4", "yearly": True}],
    }
    res = client.put("/api/settings/holidays", json=body)
    assert res.status_code == 200
    assert res.json()["version"] == 2
    assert res.json()["holidays"] == [
        {"date": "2026-04-30", "name": "30/4", "yearly": True},
        {"date": "2027-02-06", "name": "Tết", "yearly": False},
    ]
    assert client.get("/api/settings").json()["holidays"] == res.json()["holidays"]
    # Outdated version: 409 with the current settings and holidays.
    res = client.put("/api/settings/holidays", json={"version": 1, "holidays": []})
    assert res.status_code == 409
    assert res.json()["code"] == "version_conflict" and len(res.json()["current"]["holidays"]) == 2


@pytest.mark.parametrize(
    "holidays",
    [
        [{"date": "2027-02-06", "name": "A"}, {"date": "2027-02-06", "name": "B"}],
        [{"date": "2027-02-06T00:00:00", "name": "A"}],
        [{"date": "2027-02-06", "name": ""}],
        [{"date": "2027-02-06", "name": "A", "yearly": "yes"}],
        [{"date": "2027-02-06", "name": "A", "extra": 1}],
        [{"date": "2027-02-06"}],
        None,
    ],
)
def test_bad_holidays_are_422(client, holidays):
    assert client.put("/api/settings/holidays", json={"version": 1, "holidays": holidays}).status_code == 422
    assert client.put("/api/settings/holidays", json={"holidays": []}).status_code == 422


def test_timeline_lists_holidays(client):
    client.patch("/api/settings", json={"version": 1, "working_days": [0, 1, 2, 3, 4]})
    client.put("/api/settings/holidays", json={"version": 2, "holidays": [{"date": "2027-01-01", "name": "New Year"}]})
    client.post("/api/tasks", json={"title": "T", "start_date": "2026-12-28", "due": "2027-01-08"})
    data = client.get("/api/timeline").json()
    assert data["holidays"] == [{"date": "2027-01-01", "name": "New Year"}]
    assert data["critical_path_days"] == 9


def test_default_statuses(client):
    assert [s["name"] for s in client.get("/api/settings").json()["default_statuses"]] == [
        "To do",
        "In progress",
        "On hold",
        "Done",
    ]
    statuses = [
        {"name": "Backlog", "color": "slate", "category": "open"},
        {"name": "Doing", "color": "blue", "category": "in_progress"},
        {"name": "Waiting", "color": "amber", "category": "pending"},
        {"name": "Shipped", "color": "green", "category": "done"},
    ]
    res = client.put("/api/settings/default-statuses", json={"version": 1, "statuses": statuses})
    assert res.status_code == 200 and res.json()["version"] == 2
    assert [s["name"] for s in res.json()["default_statuses"]] == ["Backlog", "Doing", "Waiting", "Shipped"]
    project = client.post("/api/projects", json={"name": "P"}).json()
    assert [s["name"] for s in project["statuses"]] == ["Backlog", "Doing", "Waiting", "Shipped"]
    # Outdated version: 409; a category without a status or an unknown color: 422.
    assert client.put("/api/settings/default-statuses", json={"version": 1, "statuses": statuses}).status_code == 409
    for bad in (
        statuses[:3],
        [{**statuses[0], "color": "black"}, *statuses[1:]],
        [{**statuses[0], "id": 3}, *statuses[1:]],
    ):
        assert client.put("/api/settings/default-statuses", json={"version": 2, "statuses": bad}).status_code == 422
