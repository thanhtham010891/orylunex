import os
import sqlite3
import time

from signing import make_app, signed_in


def test_trash_restore_flow(client, add_task):
    task = add_task(client, "Undo me")
    deleted = client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]}).json()
    assert deleted["deleted_at"] is not None

    trash = client.get("/api/trash").json()
    assert [t["id"] for t in trash] == [task["id"]]
    assert trash[0]["purge_at"] > trash[0]["deleted_at"]

    restored = client.post(f"/api/tasks/{task['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["deleted_at"] is None
    assert client.get("/api/trash").json() == []
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200


def test_the_trash_comes_in_pages_with_its_total(client, add_task):
    ids = [add_task(client, f"Task {n}")["id"] for n in range(3)]
    for task_id in ids:
        client.delete(f"/api/tasks/{task_id}", params={"version": 1})

    first = client.get("/api/trash?limit=2")
    assert [t["id"] for t in first.json()] == [ids[2], ids[1]]  # most recently deleted first
    assert first.headers["X-Total-Count"] == "3"
    rest = client.get("/api/trash?limit=2&offset=2")
    assert [t["id"] for t in rest.json()] == [ids[0]]
    assert rest.headers["X-Total-Count"] == "3"
    assert client.get("/api/trash?limit=0").status_code == 422


def test_restore_active_task_returns_404(client, add_task):
    task = add_task(client)
    assert client.post(f"/api/tasks/{task['id']}/restore").status_code == 404


def test_trashed_task_is_hidden_everywhere(client, add_task):
    task = add_task(client)
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.get("/api/tasks").json() == []
    assert client.get("/api/stats").json()["total"] == 0
    assert client.patch(f"/api/tasks/{task['id']}", json={"status": "done", "version": 2}).status_code == 404
    assert client.put(f"/api/tasks/{task['id']}/checks/abcdef").status_code == 404


def test_purge_single_task(client, add_task):
    task = add_task(client)
    assert client.delete(f"/api/trash/{task['id']}").status_code == 404  # not in trash yet
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.delete(f"/api/trash/{task['id']}").status_code == 204
    assert client.post(f"/api/tasks/{task['id']}/restore").status_code == 404


def test_empty_trash(client, add_task):
    for title in ["A", "B"]:
        client.delete(f"/api/tasks/{add_task(client, title)['id']}", params={"version": 1})
    add_task(client, "Keep")
    assert client.delete("/api/trash").json() == {"deleted": 2}
    assert client.get("/api/trash").json() == []
    assert [t["title"] for t in client.get("/api/tasks").json()] == ["Keep"]


def test_project_delete_policy_moves_tasks_to_trash(client, add_task):
    project = client.post("/api/projects", json={"name": "Temp"}).json()
    task = add_task(client, "In project", project_id=project["id"])
    client.delete(f"/api/projects/{project['id']}")
    assert [t["id"] for t in client.get("/api/trash").json()] == [task["id"]]


def age_trash(db, days: int) -> None:
    """Move every trashed task and schedule (and the runs with them) `days` back in time."""
    with db.transaction() as conn:
        for table in ("tasks", "schedules"):
            conn.execute(
                f"UPDATE {table} SET deleted_at = datetime(deleted_at, '-{days} days') || '+00:00'"
                " WHERE deleted_at IS NOT NULL"
            )


def test_trash_lists_hide_expired_items_without_deleting_them(client, add_task):
    """A GET never writes. Expired items are left out of both
    trash lists before the scheduler purges them, and are still stored until it does."""
    old = add_task(client, "Old")
    client.delete(f"/api/tasks/{old['id']}", params={"version": old["version"]})
    rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-01"}
    schedule = client.post("/api/schedules", json={"title": "Old schedule", "rule": rule}).json()
    client.delete(f"/api/schedules/{schedule['id']}")
    db = client.app.state.db
    age_trash(db, 31)  # retention is 30 days by default
    recent = add_task(client, "Recent")
    client.delete(f"/api/tasks/{recent['id']}", params={"version": recent["version"]})

    assert [t["id"] for t in client.get("/api/trash").json()] == [recent["id"]]
    assert client.get("/api/trash/schedules").json() == []
    assert db.query("SELECT COUNT(*) FROM tasks WHERE id = ?", (old["id"],))[0][0] == 1
    assert db.query("SELECT COUNT(*) FROM schedules WHERE id = ?", (schedule["id"],))[0][0] == 1


def test_an_expired_task_cannot_be_restored_or_purged_by_its_id(client, add_task):
    old = add_task(client, "Old")
    trashed = client.post("/api/tasks/bulk/trash", json={"tasks": [{"id": old["id"], "version": old["version"]}]})
    assert trashed.status_code == 200
    age_trash(client.app.state.db, 31)
    assert client.post(f"/api/tasks/{old['id']}/restore").status_code == 404
    assert client.post("/api/tasks/bulk/restore", json={"ids": [old["id"]]}).status_code == 404
    assert client.delete(f"/api/trash/{old['id']}").status_code == 404


def test_an_expired_schedule_cannot_be_restored_or_purged_by_its_id(client):
    rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-01"}
    old = client.post("/api/schedules", json={"title": "Old", "rule": rule}).json()
    client.delete(f"/api/schedules/{old['id']}")
    age_trash(client.app.state.db, 31)
    assert client.post(f"/api/schedules/{old['id']}/restore").status_code == 404
    assert client.delete(f"/api/trash/schedules/{old['id']}").status_code == 404


def test_the_scheduler_purges_expired_items_and_their_files(tmp_path, static_dir, add_task):
    path = tmp_path / "orylunex.db"
    with signed_in(make_app(path, static_dir=static_dir), headers={"X-Requested-With": "test"}) as client:
        old = add_task(client, "Old")
        upload = client.post(f"/api/tasks/{old['id']}/attachments", files={"file": ("a.txt", b"hello", "text/plain")})
        assert upload.status_code == 201
        client.delete(f"/api/tasks/{old['id']}", params={"version": old["version"]})
        age_trash(client.app.state.db, 31)
        kept = add_task(client, "Kept")
        client.delete(f"/api/tasks/{kept['id']}", params={"version": kept["version"]})
    files = tmp_path / "attachments"
    stored = [p for p in files.rglob("*") if p.is_file()]
    assert len(stored) == 1
    then = time.time() - 31 * 86400  # the file is as old as its trashed task
    os.utime(stored[0], (then, then))
    with signed_in(make_app(path, static_dir=static_dir)) as client:  # the scheduler runs at start-up
        db = client.app.state.db
        assert db.query("SELECT id FROM tasks WHERE deleted_at IS NOT NULL")[0][0] == kept["id"]
        assert db.query("SELECT COUNT(*) FROM tasks")[0][0] == 1
        assert db.query("SELECT COUNT(*) FROM contents")[0][0] == 1
    assert [p for p in files.rglob("*") if p.is_file()] == []


def test_the_files_of_purged_tasks_go_though_the_purge_of_schedules_fails(tmp_path, static_dir, add_task, monkeypatch):
    """The tasks' batches are committed before the schedules' purge fails: their files are deleted all the same ."""
    from orylunex.schedules.service import ScheduleService

    path = tmp_path / "orylunex.db"
    with signed_in(make_app(path, static_dir=static_dir), headers={"X-Requested-With": "test"}) as client:
        old = add_task(client, "Old")
        client.post(f"/api/tasks/{old['id']}/attachments", files={"file": ("a.txt", b"hello", "text/plain")})
        client.delete(f"/api/tasks/{old['id']}", params={"version": old["version"]})
        age_trash(client.app.state.db, 31)

    def busy(self):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ScheduleService, "purge_expired", busy)
    with signed_in(make_app(path, static_dir=static_dir)) as client:  # the scheduler runs at start-up
        assert client.app.state.db.query("SELECT COUNT(*) FROM tasks")[0][0] == 0
    assert [p for p in (tmp_path / "attachments").rglob("*") if p.is_file()] == []
