"""The routes of the wiki, and those of tasks as far as a page has comments, files, mentions and a history."""

import pytest


@pytest.fixture
def project(client):
    return client.post("/api/projects", json={"name": "Theatre"}).json()["id"]


@pytest.fixture
def page(client, project):
    def make(title="Lights", **fields):
        res = client.post(f"/api/projects/{project}/wiki", json={"title": title, **fields})
        assert res.status_code == 201, res.text
        return res.json()

    return make


@pytest.fixture(autouse=True)
def rules_hold(db):
    """The database of these tests is the app's."""


def test_a_page_is_made_read_and_changed(client, project, page):
    top = page("Stage", text="The **stage**", tags=["Hall"])
    below = page("Lights", parent_id=top["id"])
    assert (top["version"], top["tags"], top["agreed"], top["parent_id"]) == (1, ["hall"], True, None)
    assert client.get(f"/api/projects/{project}/wiki").json() == [
        {"id": top["id"], "title": "Stage", "parent_id": None, "agreed": True, "empty": False},
        {"id": below["id"], "title": "Lights", "parent_id": top["id"], "agreed": True, "empty": True},
    ]
    changed = client.patch(f"/api/wiki/{top['id']}", json={"version": 1, "text": "Another"}).json()
    assert (changed["version"], changed["text"], len(changed["old_texts"])) == (2, "Another", 1)
    assert client.get(f"/api/wiki/{top['id']}/texts/{changed['old_texts'][0]}").json() == {
        "text": "The **stage**",
        "before": "The **stage**",
        "after": "Another",
    }
    found = client.get(f"/api/projects/{project}/wiki/search", params={"q": "anoth"}).json()
    assert [(p["title"], p["excerpt"]) for p in found] == [("Stage", "Another")]
    assert [(p["title"], p["excerpt"]) for p in changed["below"]] == [("Lights", "")]


def test_an_edit_of_an_old_version_is_refused_with_the_page_of_now(client, page):
    made = page()
    client.patch(f"/api/wiki/{made['id']}", json={"version": 1, "title": "Sound"})
    res = client.patch(f"/api/wiki/{made['id']}", json={"version": 1, "title": "Mine"})
    assert res.status_code == 409
    assert (res.json()["current"]["title"], res.json()["current"]["version"]) == ("Sound", 2)


@pytest.mark.parametrize("fields", [{"due": "2027-01-01"}, {"status": "done"}, {"assignee_id": 1}, {"project_id": 1}])
def test_a_page_has_no_field_of_work(client, page, fields):
    assert client.patch(f"/api/wiki/{page()['id']}", json={"version": 1, **fields}).status_code == 422


def test_a_task_is_no_page_and_a_page_is_no_task(client, page, add_task):
    made, task = page(), add_task(client, "Work")
    assert client.get(f"/api/wiki/{task['id']}").status_code == 404
    for call in (
        client.get(f"/api/tasks/{made['id']}"),
        client.patch(f"/api/tasks/{made['id']}", json={"version": 1, "title": "X"}),
        client.delete(f"/api/tasks/{made['id']}", params={"version": 1}),
    ):
        assert (call.status_code, call.json()["code"]) == (404, "is_page")
    linked = client.post(f"/api/tasks/{task['id']}/dependencies", json={"blocked_by_id": made["id"]})
    assert linked.status_code in (404, 422)
    moved = client.post("/api/tasks/bulk", json={"ids": [made["id"]], "changes": {"priority": "high"}})
    assert moved.status_code >= 400
    assert client.get(f"/api/wiki/{made['id']}").json()["version"] == 1


def test_a_page_has_comments_files_and_a_history(client, page):
    made = page()
    at = f"/api/tasks/{made['id']}"
    assert client.post(f"{at}/comments", json={"body": "Is this so?"}).status_code == 201
    sent = client.post(f"{at}/attachments", files={"file": ("plan.txt", b"Plan", "text/plain")})
    assert (sent.status_code, sent.headers["X-Page-Version"]) == (201, "2")
    assert client.get(f"{at}/attachments").json()[0]["added_by"]["kind"] == "human"
    gone = client.delete(f"{at}/attachments/{sent.json()['id']}")
    assert (gone.status_code, gone.headers["X-Page-Version"]) == (204, "3")
    assert [e["type"] for e in client.get(f"{at}/history").json()] == [
        "attachment_deleted",
        "attachment_added",
        "commented",
        "created",
    ]


def test_a_file_of_a_task_gives_no_version(client, add_task):
    task = add_task(client)
    sent = client.post(f"/api/tasks/{task['id']}/attachments", files={"file": ("a.txt", b"A", "text/plain")})
    assert "X-Page-Version" not in sent.headers


def test_mentions_tell_pages_from_tasks(client, page, add_task):
    task = add_task(client, "Work")
    made = page(text=f"See #{task['id']}")
    other = page("Other", text=f"See #{made['id']}")
    of_task, of_page = (client.get(f"/api/tasks/{i}/mentions").json() for i in (task["id"], made["id"]))
    assert (of_task["mentioned_in"], [p["id"] for p in of_task["pages_mentioned_in"]]) == ([], [made["id"]])
    assert [t["id"] for t in of_page["mentions"]] == [task["id"]]
    assert [p["id"] for p in of_page["pages_mentioned_in"]] == [other["id"]]
    both = {"id": [task["id"], made["id"]]}
    assert [t["id"] for t in client.get("/api/mentions", params=both).json()] == [task["id"]]
    assert [p["id"] for p in client.get("/api/mentions/pages", params=both).json()] == [made["id"]]


def test_a_branch_goes_to_the_trash_and_comes_back(client, project, page):
    top = page("Stage")
    below = page("Lights", parent_id=top["id"])
    assert client.delete(f"/api/wiki/{top['id']}", params={"version": 1}).status_code == 200
    listed = client.get("/api/trash/pages")
    assert listed.headers["X-Total-Count"] == "2"
    assert [(p["id"], p["pages"], p["trashed_with"]) for p in listed.json()] == [
        (top["id"], 2, None),
        (below["id"], 1, top["id"]),
    ]
    assert client.get("/api/trash").json() == []
    assert client.get(f"/api/wiki/{below['id']}").status_code == 404
    assert client.post(f"/api/wiki/{top['id']}/restore", json={}).status_code == 200
    assert [p["title"] for p in client.get(f"/api/projects/{project}/wiki").json()] == ["Stage", "Lights"]


def test_a_page_of_a_deleted_project_is_restored_to_another(client, project, page):
    made = page()
    other = client.post("/api/projects", json={"name": "Cinema"}).json()["id"]
    assert client.delete(f"/api/projects/{project}").status_code == 204
    assert client.post(f"/api/wiki/{made['id']}/restore", json={}).status_code == 422
    back = client.post(f"/api/wiki/{made['id']}/restore", json={"project_id": other})
    assert (back.status_code, back.json()["project_id"]) == (200, other)


def test_a_page_is_deleted_for_good_with_its_files(client, page, files_dir):
    made = page()
    client.post(f"/api/tasks/{made['id']}/attachments", files={"file": ("a.txt", b"A", "text/plain")})
    client.delete(f"/api/wiki/{made['id']}", params={"version": 2})
    assert client.delete(f"/api/trash/pages/{made['id']}").status_code == 204
    assert client.get("/api/trash/pages").json() == []
    assert [f for f in files_dir.rglob("*") if f.is_file()] == []
