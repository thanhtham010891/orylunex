import pytest


def test_dependency_flow(client, add_task):
    a, b = add_task(client, "Design"), add_task(client, "Build")

    res = client.post(f"/api/tasks/{b['id']}/dependencies", json={"blocked_by_id": a["id"]})
    assert res.status_code == 201
    assert res.json() == {
        "id": a["id"],
        "title": "Design",
        "status": "open",
        "project_id": None,
        "start_date": None,
        "start_time": None,
        "due": None,
        "due_time": None,
    }

    deps = client.get(f"/api/tasks/{b['id']}/dependencies").json()
    assert [t["id"] for t in deps["blocked_by"]] == [a["id"]]
    assert client.get(f"/api/tasks/{a['id']}/dependencies").json()["blocking"][0]["id"] == b["id"]
    assert client.get(f"/api/tasks/{b['id']}").json()["blocked_by"] == {"total": 1, "open": 1}

    assert client.delete(f"/api/tasks/{b['id']}/dependencies/{a['id']}").status_code == 204
    assert client.delete(f"/api/tasks/{b['id']}/dependencies/{a['id']}").status_code == 404


def test_completing_blocked_task_returns_409_with_blockers(client, add_task):
    a, b = add_task(client, "Design"), add_task(client, "Build")
    client.post(f"/api/tasks/{b['id']}/dependencies", json={"blocked_by_id": a["id"]})

    res = client.patch(f"/api/tasks/{b['id']}", json={"status": "done", "version": b["version"]})

    assert res.status_code == 409
    assert res.json()["code"] == "blocked"
    assert res.json()["blockers"] == [{"id": a["id"], "title": "Design"}]


def test_cycle_and_duplicate_have_codes(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B")
    url = f"/api/tasks/{b['id']}/dependencies"
    client.post(url, json={"blocked_by_id": a["id"]})

    dup = client.post(url, json={"blocked_by_id": a["id"]})
    cycle = client.post(f"/api/tasks/{a['id']}/dependencies", json={"blocked_by_id": b["id"]})

    assert (dup.status_code, dup.json()["code"]) == (409, "dependency_exists")
    assert (cycle.status_code, cycle.json()["code"]) == (409, "dependency_cycle")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"blocked_by_id": "1"},
        {"blocked_by_id": 0},
        {"blocked_by_id": True},
        {"blocked_by_id": 1.0},
        {"blocked_by_id": 2, "extra": 1},
    ],
)
def test_dependency_body_validation(client, body, add_task):
    task = add_task(client)
    add_task(client)
    assert client.post(f"/api/tasks/{task['id']}/dependencies", json=body).status_code == 422


def test_dependency_on_self_or_missing_task_is_422(client, add_task):
    task = add_task(client)
    url = f"/api/tasks/{task['id']}/dependencies"
    assert client.post(url, json={"blocked_by_id": task["id"]}).status_code == 422
    assert client.post(url, json={"blocked_by_id": 999}).status_code == 422
