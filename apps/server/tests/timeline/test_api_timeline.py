import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from orylunex.core.db import Database
from orylunex.timeline.queries import TimelineQueries


def test_timeline_endpoint(client, add_task):
    p = client.post("/api/projects", json={"name": "P"}).json()
    a = add_task(client, "A", project_id=p["id"], start_date="2030-01-01", due="2030-01-02")
    b = add_task(client, "B", project_id=p["id"], due="2030-01-02")
    client.post(f"/api/tasks/{b['id']}/dependencies", json={"blocked_by_id": a["id"]})

    res = client.get("/api/timeline", params={"project": p["id"]})

    assert res.status_code == 200
    body = res.json()
    assert body["critical_path"] == [a["id"], b["id"]]
    assert body["critical_path_days"] == 3
    assert body["warnings"][0]["type"] == "starts_before_blocker_due"
    deps = client.get(f"/api/tasks/{b['id']}/dependencies").json()
    assert deps["blocked_by"][0]["due"] == "2030-01-02"


@pytest.mark.parametrize("params", [{"project": "0"}, {"project": "x"}, {"q": "a"}, {"project": ""}])
def test_timeline_rejects_bad_query(client, params):
    assert client.get("/api/timeline", params=params).status_code == 422


def test_shift_the_followers_of_a_task(client, add_task):
    assert client.patch("/api/settings", json={"working_days": [0, 1, 2, 3, 4], "version": 1}).status_code == 200
    first = add_task(client, "First", due="2026-12-18")
    after = add_task(client, "After", start_date="2026-12-21", due="2026-12-22")
    client.post(f"/api/tasks/{after['id']}/dependencies", json={"blocked_by_id": first["id"]})
    moved = {"old_date": "2026-12-18", "new_date": "2026-12-21"}

    preview = client.post(f"/api/tasks/{first['id']}/followers/shift", json={**moved, "dry_run": True})
    assert preview.status_code == 200, preview.text
    assert preview.json() == {
        "days": 1,
        "tasks": [
            {
                "id": after["id"],
                "title": "After",
                "project_id": None,
                "start_date": {"from": "2026-12-21", "to": "2026-12-22"},
                "due": {"from": "2026-12-22", "to": "2026-12-23"},
                "version": 1,
            }
        ],
        "last_due": {"from": "2026-12-22", "to": "2026-12-23"},
        "plan": preview.json()["plan"],
    }
    assert client.get(f"/api/tasks/{after['id']}").json()["due"] == "2026-12-22"
    agreed = {**moved, "tasks": [{"id": after["id"], "version": 1}], "plan": preview.json()["plan"]}
    refused = client.post(f"/api/tasks/{first['id']}/followers/shift", json={**agreed, "plan": "another"})
    assert (refused.status_code, refused.json()["code"]) == (409, "followers_changed")
    assert client.post(f"/api/tasks/{first['id']}/followers/shift", json=agreed).json() == preview.json()
    assert client.get(f"/api/tasks/{after['id']}").json()["due"] == "2026-12-23"
    again = client.post(f"/api/tasks/{first['id']}/followers/shift", json=agreed)  # a double click
    assert (again.status_code, again.json()["code"]) == (409, "followers_changed")
    assert client.get(f"/api/tasks/{after['id']}").json()["due"] == "2026-12-23"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"old_date": "2026-12-18"}, 422),
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "extra": 1}, 422),
        ({"old_date": "2026-12-18", "new_date": "tomorrow"}, 422),
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "dry_run": "yes"}, 422),
        ({"old_date": "2026-01-01", "new_date": "2027-12-31", "tasks": []}, 422),
        ({"old_date": "2026-12-18", "new_date": "2026-12-19"}, 422),  # a move names the tasks of its preview
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "dry_run": True, "tasks": []}, 422),
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "tasks": [{"id": 1}]}, 422),
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "tasks": []}, 422),  # and the plan of the preview
        ({"old_date": "2026-12-18", "new_date": "2026-12-19", "dry_run": True, "plan": "p"}, 422),
    ],
)
def test_shift_refuses_wrong_input(client, body, status, add_task):
    task = add_task(client)
    assert client.post(f"/api/tasks/{task['id']}/followers/shift", json=body).status_code == status
    assert (
        client.post(
            "/api/tasks/99/followers/shift",
            json={"old_date": "2026-12-18", "new_date": "2026-12-19", "tasks": [], "plan": "p"},
        ).status_code
        == 404
    )


def test_save_and_clear_a_project_baseline(client, add_task):
    p = client.post("/api/projects", json={"name": "P"}).json()
    task = add_task(client, "A", project_id=p["id"], due="2030-01-02")

    saved = client.post(f"/api/projects/{p['id']}/baseline")
    assert saved.status_code == 200, saved.text
    assert saved.json()["tasks"] == 1
    assert (
        client.patch(f"/api/tasks/{task['id']}", json={"due": "2030-01-03", "version": task["version"]}).status_code
        == 200
    )
    body = client.get("/api/timeline", params={"project": p["id"]}).json()
    assert body["tasks"][0]["baseline_due"] == "2030-01-02"
    assert body["baseline"]["end"] == "2030-01-02"
    assert body["baseline"]["end_now"] == "2030-01-03"

    assert client.delete(f"/api/projects/{p['id']}/baseline").status_code == 204
    assert client.get("/api/timeline", params={"project": p["id"]}).json()["baseline"] is None
    assert client.delete(f"/api/projects/{p['id']}/baseline").status_code == 404


def test_a_baseline_needs_a_dated_task_and_a_project(client):
    p = client.post("/api/projects", json={"name": "P"}).json()
    assert client.post(f"/api/projects/{p['id']}/baseline").status_code == 422
    assert client.post("/api/projects/999/baseline").status_code == 404


def test_a_window_leaves_out_the_finished_tasks_before_it_and_keeps_every_unfinished_one(client, add_task, tmp_path):
    """The timeline of all tasks shows the finished tasks of the window only; the
    critical path and the date conflicts, which read the unfinished tasks, are the same."""
    assert client.patch("/api/settings", json={"timezone": "Asia/Ho_Chi_Minh", "version": 1}).status_code == 200
    old_done = add_task(client, "Old done", due="2026-09-01")
    recent_done = add_task(client, "Recent done", due="2026-12-01")
    late = add_task(client, "Late", start_date="2026-08-01", due="2026-08-03")  # unfinished, long overdue
    after = add_task(client, "After", start_date="2026-08-02", due="2026-08-04")
    client.post(f"/api/tasks/{after['id']}/dependencies", json={"blocked_by_id": late["id"]})
    undated_before = add_task(client, "Undated, done before")
    undated_in = add_task(client, "Undated, done in it")
    add_task(client, "Undated, open")
    for task in (old_done, recent_done, undated_before, undated_in):
        assert client.patch(f"/api/tasks/{task['id']}", json={"status": "done", "version": 1}).status_code == 200
    # 23:00 and 01:00 in Ho Chi Minh City (UTC+7), either side of 2026-11-01.
    db = Database(tmp_path / "orylunex.db")
    try:
        for task, at in ((undated_before, "2026-10-31T16:00:00+00:00"), (undated_in, "2026-10-31T18:00:00+00:00")):
            db.query("UPDATE tasks SET completed_at = ? WHERE id = ?", (at, task["id"]))
    finally:
        db.close()

    whole = client.get("/api/timeline").json()
    res = client.get("/api/timeline", params={"done_since": "2026-11-01"})
    assert res.status_code == 200, res.text
    window = res.json()
    assert [t["title"] for t in whole["tasks"]] == ["Late", "After", "Old done", "Recent done"]
    assert [t["title"] for t in window["tasks"]] == ["Late", "After", "Recent done"]
    assert [t["title"] for t in window["unscheduled"]] == ["Undated, done in it", "Undated, open"]
    for same in ("critical_path", "critical_path_days", "warnings"):
        assert window[same] == whole[same]
    assert len(window["warnings"]) == 1


@pytest.mark.parametrize("since", ["2026-13-01", "yesterday", ""])
def test_a_window_needs_a_date(client, since):
    assert client.get("/api/timeline", params={"done_since": since}).status_code == 422


def test_the_timeline_of_all_tasks_is_built_for_one_request_at_a_time(client, monkeypatch):
    """It costs much processor time: a few at once would slow every other request down. Others do not wait for it."""
    project = client.post("/api/projects", json={"name": "Web"}).json()["id"]
    real, inside, most = TimelineQueries.build, [], []

    def build(self, scope, since=None):
        inside.append(scope)
        most.append(len(inside))
        time.sleep(0.05)
        try:
            return real(self, scope, since)
        finally:
            inside.pop()

    monkeypatch.setattr(TimelineQueries, "build", build)

    def together(path):
        most.clear()
        with ThreadPoolExecutor(3) as pool:
            assert [r.status_code for r in pool.map(client.get, [path] * 3)] == [200] * 3
        return max(most)

    assert together("/api/timeline") == 1
    assert together(f"/api/timeline?project={project}") > 1
