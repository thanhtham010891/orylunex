import pytest


@pytest.fixture
def tasks(client):
    """Tasks A, B, C of the Inbox, A on top."""
    return {title: client.post("/api/tasks", json={"title": title}).json() for title in "CBA"}


def titles(client, query="project=none&sort=manual"):
    return [t["title"] for t in client.get(f"/api/tasks?{query}").json()]


def test_move(client, tasks):
    res = client.post(f"/api/tasks/{tasks['C']['id']}/move", json={"before": tasks["B"]["id"]})
    assert res.status_code == 200
    assert res.json() == tasks["C"]
    assert titles(client) == ["A", "C", "B"]
    assert titles(client, "project=none&sort=manual&order=desc") == ["B", "C", "A"]


def test_move_with_a_status(client, tasks):
    url = f"/api/tasks/{tasks['C']['id']}/move"
    res = client.post(url, json={"after": tasks["A"]["id"], "status": "in_progress", "version": 1})
    assert (res.json()["status"], res.json()["version"]) == ("in_progress", 2)
    assert titles(client) == ["A", "C", "B"]
    stale = client.post(url, json={"after": tasks["B"]["id"], "status": "open", "version": 1})
    assert (stale.status_code, stale.json()["code"]) == (409, "version_conflict")
    assert titles(client) == ["A", "C", "B"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"before": 1, "after": 2},
        {"before": "1"},
        {"before": 0},
        {"before": None},
        {"before": 999},
        {"before": 2, "status": "open"},  # without the version it is based on
        {"before": 2, "version": 1},
        {"before": 2, "status": "missed", "version": 1},
        {"before": 2, "status_id": 1, "version": 1},  # the Inbox has no statuses of its own
        {"before": 2, "title": "x"},
    ],
)
def test_invalid_moves_are_refused(client, tasks, body):
    assert client.post("/api/tasks/1/move", json=body).status_code == 422
    assert titles(client) == ["A", "B", "C"]


def test_unknown_task_is_404(client, tasks):
    assert client.post("/api/tasks/999/move", json={"before": 1}).status_code == 404


def test_the_manual_order_needs_a_project(client, tasks):
    assert client.get("/api/tasks?sort=manual").status_code == 422
