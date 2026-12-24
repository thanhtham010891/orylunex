import pytest

# ---------------- optimistic locking ----------------


def test_task_has_version(client, add_task):
    assert add_task(client)["version"] == 1


def test_patch_requires_version(client, add_task):
    task = add_task(client)
    res = client.patch(f"/api/tasks/{task['id']}", json={"title": "B"})
    assert res.status_code == 422


@pytest.mark.parametrize("version", [0, -1, "1", 1.5, None, True])
def test_patch_rejects_invalid_version(client, version, add_task):
    task = add_task(client)
    assert client.patch(f"/api/tasks/{task['id']}", json={"title": "B", "version": version}).status_code == 422


def test_stale_patch_returns_409_with_current_task(client, add_task):
    task = add_task(client, "Original")
    url = f"/api/tasks/{task['id']}"
    assert client.patch(url, json={"title": "Theirs", "version": 1}).status_code == 200

    res = client.patch(url, json={"title": "Mine", "version": 1})

    assert res.status_code == 409
    body = res.json()
    assert body["code"] == "version_conflict"
    assert body["current"]["title"] == "Theirs"
    assert body["current"]["version"] == 2
    assert "blocked_by" in body["current"]  # same shape as GET /api/tasks/{id}
    assert client.get(url).json()["title"] == "Theirs"


def test_retry_with_current_version_succeeds(client, add_task):
    task = add_task(client)
    url = f"/api/tasks/{task['id']}"
    client.patch(url, json={"title": "Theirs", "version": 1})
    current = client.patch(url, json={"title": "Mine", "version": 1}).json()["current"]

    res = client.patch(url, json={"title": "Mine", "version": current["version"]})

    assert res.status_code == 200
    assert res.json()["version"] == 3


def test_noop_patch_keeps_version(client, add_task):
    task = add_task(client, "Same")
    res = client.patch(f"/api/tasks/{task['id']}", json={"title": "Same", "version": 1})
    assert res.status_code == 200
    assert res.json()["version"] == 1


def test_project_stale_patch_returns_409(client):
    project = client.post("/api/projects", json={"name": "P"}).json()
    url = f"/api/projects/{project['id']}"
    client.patch(url, json={"name": "Q", "version": 1})

    res = client.patch(url, json={"color": "red", "version": 1})

    assert res.status_code == 409
    assert res.json()["code"] == "version_conflict"
    assert res.json()["current"]["name"] == "Q"
    assert "task_count" in res.json()["current"]


def test_duplicate_project_name_has_its_own_code(client):
    client.post("/api/projects", json={"name": "A"})
    res = client.post("/api/projects", json={"name": "a"})
    assert res.status_code == 409
    assert res.json()["code"] == "duplicate_name"
    assert "current" not in res.json()


# ---------------- history ----------------


def test_history_lists_events_newest_first(client, add_task):
    task = add_task(client, "A")
    client.patch(f"/api/tasks/{task['id']}", json={"priority": "high", "version": 1})
    client.patch(f"/api/tasks/{task['id']}", json={"description": "- [ ] Step", "version": 2})

    res = client.get(f"/api/tasks/{task['id']}/history")

    assert res.status_code == 200
    assert res.headers["X-Total-Count"] == "3"
    events = res.json()
    assert [e["type"] for e in events] == ["updated", "updated", "created"]
    assert events[1]["changes"] == {"priority": {"from": "medium", "to": "high"}}
    assert set(events[0]) == {"id", "task_id", "type", "changes", "created_at", "via", "actor"}


def test_history_pagination(client, add_task):
    task = add_task(client, "v0")
    for i in range(1, 4):
        client.patch(f"/api/tasks/{task['id']}", json={"title": f"v{i}", "version": i})

    res = client.get(f"/api/tasks/{task['id']}/history", params={"limit": 2, "offset": 1})

    assert res.headers["X-Total-Count"] == "4"
    assert [e["changes"]["title"]["to"] for e in res.json()] == ["v2", "v1"]


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"limit": "x"},
        {"offset": -1},
        {"offset": 100001},
        {"sort": "id"},
    ],
)
def test_history_rejects_bad_query(client, params, add_task):
    task = add_task(client)
    assert client.get(f"/api/tasks/{task['id']}/history", params=params).status_code == 422


def test_history_of_missing_or_trashed_task_is_404(client, add_task):
    assert client.get("/api/tasks/99/history").status_code == 404
    task = add_task(client)
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.get(f"/api/tasks/{task['id']}/history").status_code == 404
