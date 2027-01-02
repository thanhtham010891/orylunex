def mentions(client, task_id):
    res = client.get(f"/api/tasks/{task_id}/mentions")
    assert res.status_code == 200, res.text
    return res.json()


def ids(items):
    return [t["id"] for t in items]


def test_a_mention_links_both_tasks_across_projects(client, add_task):
    p = client.post("/api/projects", json={"name": "Other"}).json()
    target = add_task(client, "Target", project_id=p["id"])
    source = add_task(client, "Source", description=f"Needs #{target['id']} first, and #999999 later")

    out = mentions(client, source["id"])
    assert out["mentions"] == [
        {
            "id": target["id"],
            "title": "Target",
            "type": "normal",
            "status": "open",
            "project_id": p["id"],
            "in_trash": False,
        }
    ]
    assert ids(mentions(client, target["id"])["mentioned_in"]) == [source["id"]]


def test_editing_the_description_changes_the_mentions(client, add_task):
    a, b = add_task(client, "A"), add_task(client, "B")
    source = add_task(client, "Source", description=f"#{a['id']}")
    client.patch(f"/api/tasks/{source['id']}", json={"description": f"#{b['id']}", "version": 1})

    assert ids(mentions(client, source["id"])["mentions"]) == [b["id"]]
    assert mentions(client, a["id"])["mentioned_in"] == []
    assert ids(mentions(client, b["id"])["mentioned_in"]) == [source["id"]]


def test_a_task_does_not_mention_itself(client, add_task):
    task = add_task(client, "Self")
    client.patch(f"/api/tasks/{task['id']}", json={"description": f"I am #{task['id']}", "version": 1})
    assert mentions(client, task["id"]) == {"mentions": [], "mentioned_in": [], "pages": [], "pages_mentioned_in": []}


def test_a_trashed_task_is_marked_and_does_not_mention(client, add_task):
    target = add_task(client, "Target")
    source = add_task(client, "Source", description=f"#{target['id']}")
    client.delete(f"/api/tasks/{target['id']}", params={"version": target["version"]})
    assert mentions(client, source["id"])["mentions"][0]["in_trash"] is True

    client.post(f"/api/tasks/{target['id']}/restore")
    client.delete(f"/api/tasks/{source['id']}", params={"version": source["version"]})
    assert mentions(client, target["id"])["mentioned_in"] == []


def test_a_mention_written_before_its_task_exists_links_once_it_does(client, add_task):
    source = add_task(client, "Source")
    future = source["id"] + 1
    client.patch(f"/api/tasks/{source['id']}", json={"description": f"Then #{future}", "version": 1})
    assert mentions(client, source["id"])["mentions"] == []
    assert add_task(client, "Later")["id"] == future
    assert ids(mentions(client, source["id"])["mentions"]) == [future]


def test_the_mentions_of_a_missing_or_trashed_task_are_not_found(client, add_task):
    assert client.get("/api/tasks/999/mentions").status_code == 404
    task = add_task(client, "Gone")
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.get(f"/api/tasks/{task['id']}/mentions").status_code == 404


def test_a_tag_of_digits_only_is_refused(client):
    res = client.post("/api/tasks", json={"title": "T", "tags": ["12"]})
    assert res.status_code == 422
    assert "only digits" in res.text


def test_a_tag_of_digits_only_stored_before_can_still_be_removed(client):
    from orylunex.tasks.fields import clean_tags

    assert clean_tags(["12"], removing=True) == ["12"]
    res = client.post("/api/tasks/bulk", json={"tasks": [{"id": 1, "version": 1}], "changes": {"add_tags": ["12"]}})
    assert res.status_code == 422


def test_the_tasks_a_comment_names_are_read_at_once(client, add_task):
    a, b = add_task(client, "Alpha"), add_task(client, "Beta")
    client.delete(f"/api/tasks/{b['id']}", params={"version": b["version"]})
    res = client.get("/api/mentions", params={"id": [b["id"], a["id"], 999999, a["id"]]})
    assert res.status_code == 200
    assert [(t["id"], t["title"], t["in_trash"]) for t in res.json()] == [
        (a["id"], "Alpha", False),
        (b["id"], "Beta", True),
    ]
    assert client.get("/api/mentions").status_code == 422
    assert client.get("/api/mentions", params={"id": 0}).status_code == 422
    assert client.get("/api/mentions", params={"id": list(range(1, 102))}).status_code == 422
