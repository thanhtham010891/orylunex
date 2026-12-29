import pytest


def add_project(client, name, **fields):
    res = client.post("/api/projects", json={"name": name, **fields})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.parametrize("path", ["/", "/tasks", "/projects/new", "/projects/1", "/projects/1/edit"])
def test_project_ui_routes_serve_html_shell(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert "<title>Orylunex</title>" in res.text


@pytest.mark.parametrize(("path", "home"), [("/inbox", "/"), ("/inbox?q=report&tag=a", "/?q=report&tag=a")])
def test_the_old_inbox_links_open_home_with_their_filters(client, path, home):
    res = client.get(path, follow_redirects=False)
    assert (res.status_code, res.headers["location"]) == (308, home)


def test_the_old_team_links_open_activity_for_the_same_project(client):
    res = client.get("/team?project=3", follow_redirects=False)
    assert (res.status_code, res.headers["location"]) == (308, "/activity?project=3")


def test_create_get_and_list_projects(client):
    created = add_project(client, "Website", description="Redesign", color="teal")
    assert created["id"] == 1
    assert created["task_count"] == 0

    assert client.get("/api/projects/1").json()["name"] == "Website"
    assert [p["name"] for p in client.get("/api/projects").json()] == ["Website"]


def test_create_project_validation(client):
    assert client.post("/api/projects", json={"name": "  "}).status_code == 422
    assert client.post("/api/projects", json={"name": "P", "color": "black"}).status_code == 422


def test_duplicate_project_name_returns_409(client):
    add_project(client, "Home")
    res = client.post("/api/projects", json={"name": "HOME"})
    assert res.status_code == 409
    assert "already exists" in res.json()["detail"]


def test_update_project(client):
    project = add_project(client, "Old")
    res = client.patch(f"/api/projects/{project['id']}", json={"name": "New", "color": "red", "version": 1})
    assert res.status_code == 200
    assert (res.json()["name"], res.json()["color"]) == ("New", "red")


def test_update_project_rejects_null_name(client):
    project = add_project(client, "Keep")
    assert client.patch(f"/api/projects/{project['id']}", json={"name": None, "version": 1}).status_code == 422


def test_unknown_project_returns_404(client):
    assert client.get("/api/projects/9").status_code == 404
    assert client.patch("/api/projects/9", json={"name": "x", "version": 1}).status_code == 404
    assert client.delete("/api/projects/9").status_code == 404


def test_task_includes_project_summary(client, add_task):
    project = add_project(client, "Work", color="blue")
    task = add_task(client, "Ship", project_id=project["id"])
    assert task["project"] == {"id": project["id"], "name": "Work", "color": "blue"}
    assert add_task(client, "Loose")["project"] is None


def test_task_with_unknown_project_returns_422(client):
    res = client.post("/api/tasks", json={"title": "T", "project_id": 7})
    assert res.status_code == 422
    assert res.json()["detail"] == "Project 7 not found"


def test_filter_tasks_and_stats_by_project(client, add_task):
    work = add_project(client, "Work")
    add_task(client, "W1", project_id=work["id"])
    add_task(client, "Inbox 1")

    def titles(project):
        return [t["title"] for t in client.get("/api/tasks", params={"project": project}).json()]

    assert titles(str(work["id"])) == ["W1"]
    assert titles("none") == ["Inbox 1"]
    assert [t["title"] for t in client.get("/api/tasks").json()] == ["W1", "Inbox 1"]
    assert client.get("/api/tasks", params={"project": ""}).status_code == 422
    assert client.get("/api/stats", params={"project": "none"}).json()["total"] == 1
    assert client.get("/api/tasks", params={"project": "abc"}).status_code == 422


def test_project_counts(client, add_task):
    work = add_project(client, "Work")
    add_task(client, "A", project_id=work["id"])
    b = add_task(client, "B", project_id=work["id"])
    client.patch(f"/api/tasks/{b['id']}", json={"status": "done", "version": b["version"]})

    project = client.get(f"/api/projects/{work['id']}").json()
    assert (project["task_count"], project["unfinished_count"]) == (2, 1)


def test_delete_project_trashes_its_tasks_and_restore_puts_them_in_the_inbox(client, add_task):
    project = add_project(client, "Temp")
    task = add_task(client, "Survivor", project_id=project["id"])

    assert client.delete(f"/api/projects/{project['id']}").status_code == 204

    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    restored = client.post(f"/api/tasks/{task['id']}/restore").json()
    assert restored["project_id"] is None
    assert restored["project"] is None


def test_delete_project_has_no_tasks_option(client, add_task):
    project = add_project(client, "Temp")
    task = add_task(client, "Stays", project_id=project["id"])

    for policy in ("keep", "delete"):
        assert client.delete(f"/api/projects/{project['id']}", params={"tasks": policy}).status_code == 422
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200


def test_delete_project_rejects_unknown_policy(client):
    project = add_project(client, "Temp")
    assert client.delete(f"/api/projects/{project['id']}", params={"tasks": "archive"}).status_code == 422


def test_the_owner_pauses_and_resumes_a_project_s_agents(client, clock):
    """The switch, its date and the project's version; a stale version is refused."""
    project = add_project(client, "Web")
    assert (project["agents_paused_at"], project["description_updated_at"]) == (None, clock.now.isoformat())
    paused = client.post(f"/api/projects/{project['id']}/pause", json={"version": project["version"]})
    assert paused.status_code == 200
    assert (paused.json()["agents_paused_at"], paused.json()["version"]) == (clock.now.isoformat(), 2)
    again = client.post(f"/api/projects/{project['id']}/pause", json={"version": 2})
    assert again.json()["version"] == 2  # already paused: nothing changes
    stale = client.post(f"/api/projects/{project['id']}/resume", json={"version": 1})
    assert stale.status_code == 409
    resumed = client.post(f"/api/projects/{project['id']}/resume", json={"version": 2})
    assert (resumed.json()["agents_paused_at"], resumed.json()["version"]) == (None, 3)


def test_the_brief_s_date_moves_only_when_the_description_changes(client, clock):
    from datetime import timedelta

    project = add_project(client, "Web")
    clock.now += timedelta(hours=1)
    renamed = client.patch(f"/api/projects/{project['id']}", json={"version": 1, "name": "Web 2"}).json()
    assert renamed["description_updated_at"] == project["description_updated_at"]
    clock.now += timedelta(hours=1)
    briefed = client.patch(f"/api/projects/{project['id']}", json={"version": 2, "description": "The Brief"}).json()
    assert briefed["description_updated_at"] == clock.now.isoformat()


def test_the_history_of_a_project_says_who_changed_the_description(client):
    project = add_project(client, "Website", description="Redesign")
    res = client.patch(f"/api/projects/{project['id']}", json={"description": "Redesign it", "version": 1})
    assert res.status_code == 200, res.text
    res = client.get(f"/api/projects/{project['id']}/history", params={"limit": 1})
    assert (res.status_code, res.headers["X-Total-Count"]) == (200, "2")
    (event,) = res.json()
    assert (event["type"], event["changes"], event["via"]) == (
        "brief_changed",
        {"description": {"from": 8, "to": 11}},
        None,
    )
    assert event["actor"]["kind"] == "human"
    assert client.get("/api/projects/99/history").status_code == 404
    assert client.get(f"/api/projects/{project['id']}/history", params={"limit": 101}).status_code == 422


def test_the_old_description_is_read_by_the_change_that_replaced_it(client):
    project = add_project(client, "Website", description="Redesign")
    client.patch(f"/api/projects/{project['id']}", json={"description": "Redesign it", "version": 1})
    history = f"/api/projects/{project['id']}/history"
    changed, wrote = client.get(history).json()
    assert (changed["text_kept"], wrote["text_kept"]) == (True, False)
    res = client.get(f"{history}/{changed['id']}")
    assert (res.status_code, res.json()) == (200, {"before": "Redesign", "after": "Redesign it"})
    other = add_project(client, "Shop")
    assert client.get(f"/api/projects/{other['id']}/history/{changed['id']}").status_code == 404
    assert client.get(f"{history}/999").status_code == 404
