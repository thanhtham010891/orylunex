from datetime import timedelta

import pytest
from signing import make_app, signed_in


def add(client, title, **fields):
    res = client.post("/api/tasks", json={"title": title, **fields})
    assert res.status_code == 201
    return res.json()


@pytest.mark.parametrize("path", ["/", "/trash", "/settings", "/tasks/new", "/tasks/1", "/tasks/1/edit"])
def test_ui_routes_serve_html_shell(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert "<title>Orylunex</title>" in res.text


def test_built_assets_served(client):
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/assets/missing.js").status_code == 404


def test_ui_returns_503_when_frontend_not_built(tmp_path):
    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=tmp_path / "empty")) as client:
        res = client.get("/")
    assert res.status_code == 503
    assert "not built" in res.json()["detail"]


def test_create_and_list_task(client):
    created = add(client, "Buy milk", priority="high", tags=["Home"])
    assert created["id"] == 1
    assert created["tags"] == ["home"]

    tasks = client.get("/api/tasks").json()
    assert [t["title"] for t in tasks] == ["Buy milk"]


def test_create_rejects_empty_title(client):
    res = client.post("/api/tasks", json={"title": "   "})
    assert res.status_code == 422
    assert res.json()["detail"] == "Title must not be empty"


def test_create_rejects_unknown_priority(client):
    res = client.post("/api/tasks", json={"title": "x", "priority": "urgent"})
    assert res.status_code == 422


def test_complete_and_reopen(client):
    task = add(client, "Pay bills")

    done = client.patch(f"/api/tasks/{task['id']}", json={"status": "done", "version": 1}).json()
    assert done["status"] == "done"
    assert done["completed_at"] is not None
    reopened = client.patch(f"/api/tasks/{task['id']}", json={"status": "open", "version": done["version"]}).json()
    assert reopened["status"] == "open"
    assert reopened["completed_at"] is None


def test_update_unknown_task_returns_404(client):
    res = client.patch("/api/tasks/99", json={"status": "done", "version": 1})
    assert res.status_code == 404


def test_delete_task_moves_it_to_trash(client):
    task = add(client, "Temp")
    res = client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert res.status_code == 200
    assert res.json()["deleted_at"] is not None
    assert client.get("/api/tasks").json() == []
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    assert client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]}).status_code == 404


def test_delete_task_needs_the_version_it_is_based_on(client):
    """Every edit carries a version: a client holding an old copy does not trash what someone just changed."""
    task = add(client, "Temp")
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 422
    changed = client.patch(f"/api/tasks/{task['id']}", json={"title": "Changed", "version": task["version"]}).json()
    res = client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert (res.status_code, res.json()["code"]) == (409, "version_conflict")
    assert res.json()["current"]["title"] == "Changed"
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200
    assert client.delete(f"/api/tasks/{task['id']}", params={"version": changed["version"]}).status_code == 200


def test_filter_by_status_and_query(client):
    add(client, "Write report")
    done = add(client, "Read report")
    add(client, "Cook dinner")
    client.patch(f"/api/tasks/{done['id']}", json={"status": "done", "version": done["version"]})

    def titles(**params):
        return [t["title"] for t in client.get("/api/tasks", params=params).json()]

    assert titles(status="open") == ["Write report", "Cook dinner"]
    assert titles(status="done") == ["Read report"]
    assert titles(status="unfinished") == ["Write report", "Cook dinner"]
    # Counted too, for a page that shows how many of a list are done.
    assert client.get("/api/tasks", params={"status": "unfinished", "limit": 1}).headers["X-Total-Count"] == "2"
    assert titles(q="REPORT") == ["Write report", "Read report"]


def test_overdue_flag(client, clock):
    # The org's date (UTC by default), not the machine's: they differ for part of the day.
    yesterday = (clock().date() - timedelta(days=1)).isoformat()
    task = add(client, "Late", due=yesterday)
    assert task["overdue"] is True


def test_overdue_filter_lists_what_the_statistics_count(client, clock):
    today = clock().date()
    yesterday = (today - timedelta(days=1)).isoformat()
    add(client, "Late", due=yesterday)
    add(client, "Due today", due=today.isoformat())
    add(client, "No date")
    done = add(client, "Late but done", due=yesterday)
    client.patch(f"/api/tasks/{done['id']}", json={"status": "done", "version": done["version"]})

    res = client.get("/api/tasks", params={"overdue": "true"})
    assert [t["title"] for t in res.json()] == ["Late"]
    assert res.headers["X-Total-Count"] == str(client.get("/api/stats").json()["overdue"]) == "1"
    assert client.get("/api/tasks", params={"overdue": "false"}).headers["X-Total-Count"] == "4"


def test_tasks_with_every_tag_asked_for(client):
    add(client, "Both", tags=["bug", "mobile"])
    add(client, "Bug only", tags=["bug"])
    add(client, "Mobile only", tags=["mobile"])

    res = client.get("/api/tasks", params=[("tag", "bug"), ("tag", "Mobile")])
    assert [t["title"] for t in res.json()] == ["Both"]
    assert res.headers["X-Total-Count"] == "1"
    assert sorted(t["title"] for t in client.get("/api/tasks?tag=bug").json()) == ["Both", "Bug only"]
    assert client.get("/api/tasks", params=[("tag", "a b")]).status_code == 422
    assert client.get("/api/tasks", params=[("tag", f"t{i}") for i in range(11)]).status_code == 422


def test_tags_lists_each_tag_once_with_its_tasks_most_used_first(client):
    add(client, "A", tags=["work", "urgent"])
    add(client, "B", tags=["urgent"])
    add(client, "C", tags=["home"])
    gone = add(client, "D", tags=["old", "urgent"])
    client.delete(f"/api/tasks/{gone['id']}", params={"version": gone["version"]})

    # Tasks in the trash do not count; ties are in name order.
    assert client.get("/api/tags").json() == [
        {"name": "urgent", "tasks": 2},
        {"name": "home", "tasks": 1},
        {"name": "work", "tasks": 1},
    ]


def test_tags_are_at_most_200(client, monkeypatch):
    from orylunex.tasks import queries

    monkeypatch.setattr(queries, "MAX_TAG_SUGGESTIONS", 2)
    add(client, "A", tags=["a", "b", "c"])
    assert [t["name"] for t in client.get("/api/tags").json()] == ["a", "b"]


def test_stats(client):
    add(client, "A")
    b = add(client, "B")
    client.patch(f"/api/tasks/{b['id']}", json={"status": "done", "version": b["version"]})

    assert client.get("/api/stats").json() == {
        "total": 2,
        "open": 1,
        "in_progress": 0,
        "pending": 0,
        "done": 1,
        "missed": 0,
        "skipped": 0,
        "percent_done": 50,
        "overdue": 0,
    }


def test_data_persists_across_app_instances(tmp_path):
    db = tmp_path / "orylunex.db"
    with signed_in(make_app(db)) as first:
        add(first, "Persisted")
    with signed_in(make_app(db)) as second:
        tasks = second.get("/api/tasks").json()
    assert [t["title"] for t in tasks] == ["Persisted"]


def test_create_with_description_and_get_detail(client):
    created = add(client, "Plan trip", description="Book flights\nReserve hotel", due="2026-12-31")

    res = client.get(f"/api/tasks/{created['id']}")
    assert res.status_code == 200
    task = res.json()
    assert task["description"] == "Book flights\nReserve hotel"
    assert task["due"] == "2026-12-31"
    assert task["created_at"] is not None
    assert task["updated_at"] == task["created_at"]


def test_get_unknown_task_returns_404(client):
    assert client.get("/api/tasks/123").status_code == 404


def test_patch_updates_only_sent_fields(client):
    task = add(client, "Draft", description="v1", priority="low", tags=["a"])

    res = client.patch(f"/api/tasks/{task['id']}", json={"title": "Final", "priority": "high", "version": 1})

    assert res.status_code == 200
    body = res.json()
    assert (body["title"], body["priority"]) == ("Final", "high")
    assert (body["description"], body["tags"]) == ("v1", ["a"])


def test_patch_null_due_clears_it(client):
    task = add(client, "Has due", due="2030-01-01")
    res = client.patch(f"/api/tasks/{task['id']}", json={"due": None, "version": 1})
    assert res.json()["due"] is None


@pytest.mark.parametrize("body", [{"title": "  "}, {"title": None}, {"priority": "urgent"}, {"due": "not-a-date"}])
def test_patch_rejects_invalid_values(client, body):
    task = add(client, "Keep me")
    res = client.patch(f"/api/tasks/{task['id']}", json={**body, "version": task["version"]})
    assert res.status_code == 422
    assert client.get(f"/api/tasks/{task['id']}").json()["title"] == "Keep me"


def test_search_matches_description(client):
    add(client, "Groceries", description="milk and eggs")
    add(client, "Gym")
    assert [t["title"] for t in client.get("/api/tasks", params={"q": "EGGS"}).json()] == ["Groceries"]


def test_times_of_day(client):
    task = add(client, "Call", start_date="2026-12-15", start_time="09:00", due="2026-12-15", due_time="10:30")
    assert (task["start_time"], task["due_time"]) == ("09:00", "10:30")
    res = client.patch(f"/api/tasks/{task['id']}", json={"due_time": None, "version": task["version"]})
    assert res.status_code == 200 and res.json()["due_time"] is None


@pytest.mark.parametrize("value", ["9:00", "24:00", "09:00:00", "09:60", "0900", 900, "09:00Z"])
def test_time_of_day_must_be_hh_mm(client, value):
    res = client.post("/api/tasks", json={"title": "T", "due": "2026-12-15", "due_time": value})
    assert res.status_code == 422


def test_time_needs_its_date(client):
    res = client.post("/api/tasks", json={"title": "T", "due_time": "09:00"})
    assert res.status_code == 422 and "due_time needs a due date" in res.json()["detail"]


def test_in_progress_status_and_filter(client):
    task = add(client, "Started")
    add(client, "Waiting")
    res = client.patch(f"/api/tasks/{task['id']}", json={"status": "in_progress", "version": task["version"]})
    assert res.status_code == 200 and res.json()["status"] == "in_progress"
    listed = client.get("/api/tasks", params={"status": "in_progress"}).json()
    assert [t["title"] for t in listed] == ["Started"]
    assert client.get("/api/stats").json()["in_progress"] == 1
