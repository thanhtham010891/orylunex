import json
import unicodedata

import pytest

from orylunex.tasks.bulk import MAX_BULK


def versions(*tasks):
    return [{"id": t["id"], "version": t["version"]} for t in tasks]


def get(client, task):
    return client.get(f"/api/tasks/{task['id']}").json()


def test_gives_each_task_the_same_changes_with_a_version_and_history_each(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B", priority="low")
    res = client.post(
        "/api/tasks/bulk", json={"tasks": versions(a, b), "changes": {"status": "done", "priority": "high"}}
    )
    assert res.status_code == 200, res.text
    assert [(t["id"], t["status"], t["priority"], t["version"]) for t in res.json()] == [
        (a["id"], "done", "high", 2),
        (b["id"], "done", "high", 2),
    ]
    history = client.get(f"/api/tasks/{b['id']}/history").json()
    assert history[0]["type"] != "created"


def test_a_task_changed_since_refuses_all_of_them(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B")
    client.patch(f"/api/tasks/{b['id']}", json={"priority": "low", "version": 1})
    res = client.post("/api/tasks/bulk", json={"tasks": versions(a, b), "changes": {"priority": "high"}})
    assert res.status_code == 409
    assert res.json()["code"] == "version_conflict"
    assert res.json()["detail"] == f"Task {b['id']} was changed by someone else"
    assert get(client, a)["priority"] == "medium"  # rolled back


def test_a_refusal_names_its_task_and_undoes_the_others(client, add_task):
    project = client.post("/api/projects", json={"name": "P"}).json()
    other = client.post("/api/projects", json={"name": "Q"}).json()
    inbox = add_task(client, "Inbox")
    filed = add_task(client, "Filed", project_id=other["id"])
    res = client.post(
        "/api/tasks/bulk", json={"tasks": versions(inbox, filed), "changes": {"project_id": project["id"]}}
    )
    assert res.status_code == 422
    assert res.json()["detail"].startswith(f"Task {filed['id']}: ")
    assert get(client, inbox)["project_id"] is None


def test_assigns_several_tasks_to_somebody_or_to_nobody(client, add_task):
    tasks = [add_task(client, "A"), add_task(client, "B", assignee_id=1)]
    for who in (1, None):
        res = client.post("/api/tasks/bulk", json={"tasks": versions(*tasks), "changes": {"assignee_id": who}})
        tasks = res.json()
        assert [t["assignee_id"] for t in tasks] == [who, who]
    res = client.post("/api/tasks/bulk", json={"tasks": versions(*tasks), "changes": {"assignee_id": 99}})
    assert res.status_code == 422


def test_files_tasks_of_the_inbox_in_a_project(client, add_task):
    project = client.post("/api/projects", json={"name": "P"}).json()
    a, b = add_task(client, "A"), add_task(client, "B")
    res = client.post("/api/tasks/bulk", json={"tasks": versions(a, b), "changes": {"project_id": project["id"]}})
    assert [t["project"]["id"] for t in res.json()] == [project["id"]] * 2


def test_sets_and_clears_the_due_date(client, add_task):
    a = add_task(client, "A", due="2030-01-01", due_time="09:00")
    b = add_task(client, "B")
    res = client.post("/api/tasks/bulk", json={"tasks": versions(a, b), "changes": {"due": "2030-02-03"}})
    assert [t["due"] for t in res.json()] == ["2030-02-03", "2030-02-03"]
    a, b = res.json()
    res = client.post("/api/tasks/bulk", json={"tasks": versions(a, b), "changes": {"due": None}})
    assert [(t["due"], t["due_time"]) for t in res.json()] == [(None, None), (None, None)]


def test_adds_and_removes_tags_and_leaves_alone_a_task_they_do_not_change(client, add_task):
    a = add_task(client, "A", tags=["old", "keep"])
    b = add_task(client, "B", tags=["new"])
    res = client.post(
        "/api/tasks/bulk",
        json={"tasks": versions(a, b), "changes": {"add_tags": ["NEW"], "remove_tags": ["old"]}},
    )
    assert res.status_code == 200, res.text
    assert [(t["tags"], t["version"]) for t in res.json()] == [(["keep", "new"], 2), (["new"], 1)]


def test_a_finished_blocker_is_needed_for_all(client, add_task):
    blocker, waiting, free = add_task(client, "Blocker"), add_task(client, "Waiting"), add_task(client, "Free")
    client.post(f"/api/tasks/{waiting['id']}/dependencies", json={"blocked_by_id": blocker["id"]})
    waiting = get(client, waiting)
    res = client.post("/api/tasks/bulk", json={"tasks": versions(free, waiting), "changes": {"status": "done"}})
    assert res.status_code == 409
    assert get(client, free)["status"] == "open"


def test_trash_and_restore_several_tasks(client, add_task):
    a, b, kept = add_task(client, "A"), add_task(client, "B"), add_task(client, "Kept")
    res = client.post("/api/tasks/bulk/trash", json={"tasks": versions(a, b)})
    assert res.status_code == 200, res.text
    assert all(t["deleted_at"] for t in res.json())
    assert [t["id"] for t in client.get("/api/tasks").json()] == [kept["id"]]
    res = client.post("/api/tasks/bulk/restore", json={"ids": [a["id"], b["id"]]})
    assert res.status_code == 200, res.text
    assert len(client.get("/api/tasks").json()) == 3


def test_trash_refuses_all_when_one_changed(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B")
    res = client.post("/api/tasks/bulk/trash", json={"tasks": [*versions(a), {"id": b["id"], "version": 9}]})
    assert res.status_code == 409
    assert len(client.get("/api/tasks").json()) == 2


def test_restore_refuses_all_when_one_is_not_in_the_trash(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B")
    client.delete(f"/api/tasks/{a['id']}", params={"version": a["version"]})
    res = client.post("/api/tasks/bulk/restore", json={"ids": [a["id"], b["id"]]})
    assert res.status_code == 404
    assert len(client.get("/api/trash").json()) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"tasks": [], "changes": {"priority": "high"}},
        {"tasks": [{"id": 1, "version": 1}] * 2, "changes": {"priority": "high"}},
        {"tasks": [{"id": n, "version": 1} for n in range(1, MAX_BULK + 2)], "changes": {"priority": "high"}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {"status": None}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {"status": "skipped"}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {"title": "Same for all"}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {"add_tags": ["a"], "remove_tags": ["A"]}},
        {"tasks": [{"id": 1, "version": 1}], "changes": {"add_tags": ["two words"]}},
    ],
)
def test_refuses_a_wrong_request(client, body, add_task):
    add_task(client, "A")
    assert client.post("/api/tasks/bulk", json=body).status_code == 422
    assert get(client, {"id": 1})["version"] == 1


@pytest.mark.parametrize("blocked_first", [True, False])
def test_marks_a_chain_of_blockers_done_whatever_their_order(client, add_task, blocked_first):
    """All or none: a task blocked by another of the selection is done with it, in any order."""
    first, second, third = add_task(client, "First"), add_task(client, "Second"), add_task(client, "Third")
    client.post(f"/api/tasks/{second['id']}/dependencies", json={"blocked_by_id": first["id"]})
    client.post(f"/api/tasks/{third['id']}/dependencies", json={"blocked_by_id": second["id"]})
    chain = [third, second, first] if blocked_first else [first, second, third]
    res = client.post("/api/tasks/bulk", json={"tasks": versions(*chain), "changes": {"status": "done"}})
    assert res.status_code == 200, res.text
    assert {t["status"] for t in res.json()} == {"done"}


def test_a_chain_with_a_blocker_left_out_is_refused(client, add_task):
    first, second, third = add_task(client, "First"), add_task(client, "Second"), add_task(client, "Third")
    client.post(f"/api/tasks/{second['id']}/dependencies", json={"blocked_by_id": first["id"]})
    client.post(f"/api/tasks/{third['id']}/dependencies", json={"blocked_by_id": second["id"]})
    res = client.post("/api/tasks/bulk", json={"tasks": versions(third, second), "changes": {"status": "done"}})
    assert res.status_code == 409
    assert res.json()["blockers"] == [{"id": first["id"], "title": "First"}]
    assert get(client, third)["status"] == "open"


def test_removes_a_tag_stored_with_its_accents_as_separate_characters(client, add_task):
    """A tag saved before tags were made NFC may be stored decomposed (NFD): it is the same tag."""
    task = add_task(client, "A", tags=["café", "keep"])
    decomposed = json.dumps([unicodedata.normalize("NFD", "café"), "keep"])
    with client.app.state.db.transaction() as conn:
        conn.execute(
            "UPDATE contents SET tags = ? WHERE id = (SELECT content_id FROM tasks WHERE id = ?)",
            (decomposed, task["id"]),
        )
    res = client.post("/api/tasks/bulk", json={"tasks": versions(task), "changes": {"remove_tags": ["café"]}})
    assert res.status_code == 200, res.text
    assert res.json()[0]["tags"] == ["keep"]
