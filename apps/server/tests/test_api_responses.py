"""Response models: every JSON route declares one, and keys that
only some objects have stay absent from the others."""

import pytest
from signing import make_app, signed_in

# Routes that answer with a file, not JSON.
NOT_JSON = {
    ("get", "/api/tasks/{task_id}/attachments/{attachment_id}/content"),
    ("get", "/api/speech/files/{name}"),
}


@pytest.fixture
def app(tmp_path, static_dir):
    return make_app(tmp_path / "orylunex.db", static_dir=static_dir, files_dir=tmp_path / "files")


@pytest.fixture
def client(app):
    with signed_in(app, headers={"X-Requested-With": "test"}) as test_client:
        yield test_client


def test_every_json_route_declares_a_response_model(app):
    """The OpenAPI document describes the body of each success response (the web UI's types are made from it)."""
    checked, missing = 0, []
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            for code, response in operation["responses"].items():
                if code.startswith("2") and code != "204" and (method, path) not in NOT_JSON:
                    checked += 1
                    if not response.get("content", {}).get("application/json", {}).get("schema"):
                        missing.append((method, path))
    assert checked > 30
    assert missing == []


def test_purge_at_only_in_the_trash(client):
    kept = client.post("/api/tasks", json={"title": "Kept"}).json()
    trashed = client.post("/api/tasks", json={"title": "Trashed"}).json()
    assert "purge_at" not in kept
    assert "purge_at" not in client.get(f"/api/tasks/{kept['id']}").json()
    assert all("purge_at" not in t for t in client.get("/api/tasks").json())

    assert "purge_at" in client.delete(f"/api/tasks/{trashed['id']}", params={"version": trashed["version"]}).json()
    assert "purge_at" in client.get("/api/trash").json()[0]
    assert "purge_at" not in client.post(f"/api/tasks/{trashed['id']}/restore").json()


def test_schedule_keys_of_the_trash_and_of_other_triggers(client):
    rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-01"}
    schedule = client.post("/api/schedules", json={"title": "Daily", "rule": rule}).json()
    assert "purge_at" not in schedule
    assert schedule["open_runs"][0]["type"] == "schedule"
    assert "purge_at" not in schedule["open_runs"][0]
    assert not {"time", "timezone", "missed"} & set(schedule["rule"])

    trashed = client.delete(f"/api/schedules/{schedule['id']}").json()
    assert "purge_at" in trashed
    assert "open_runs" not in trashed


def test_stats_by_status_only_for_a_project(client):
    project = client.post("/api/projects", json={"name": "P"}).json()
    assert "by_status" not in client.get("/api/stats").json()
    assert "by_status" in client.get(f"/api/stats?project={project['id']}").json()
