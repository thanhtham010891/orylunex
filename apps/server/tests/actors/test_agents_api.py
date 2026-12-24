"""Settings → Agents through the API: the person adds the agents, chooses their projects and the role in each, gives
them tokens, disables or removes them."""

import hashlib

import pytest
from signing import make_app, signed_in

from orylunex.core.db import Database

SCRIPT_HEADERS = {"X-Requested-With": "test"}


@pytest.fixture
def projects(client):
    return [client.post("/api/projects", json={"name": name}).json()["id"] for name in ("Web", "API")]


def add(client, name="dev-bot", projects=()):
    res = client.post("/api/agents", json={"name": name, "projects": list(projects)})
    assert res.status_code == 201, res.text
    return res.json()


def test_an_agent_is_added_with_its_token_shown_once_and_the_settings_to_connect(client, projects, tmp_path):
    made = add(client, projects=[{"project_id": projects[1], "role": "pm"}])
    agent, token = made["agent"], made["token"]
    assert agent["id"].startswith("act_")
    assert {k: agent[k] for k in ("name", "projects", "disabled")} == {
        "name": "dev-bot",
        "projects": [{"project_id": projects[1], "role": "pm", "specialty": None}],
        "disabled": False,
    }
    assert "role" not in agent
    assert token.startswith("oryl_")
    assert made["settings"]["stdio"]["args"] == [
        "--db",
        str((tmp_path / "orylunex.db").resolve()),
        "mcp",
        "--as",
        agent["id"],
    ]
    assert made["settings"]["stdio"]["env"] == {"ORYLUNEX_TOKEN": token}
    listed = client.get("/api/agents")
    assert listed.json() == [agent]
    assert token not in listed.text
    assert listed.headers["cache-control"] == "no-store"
    db = Database(tmp_path / "orylunex.db")
    try:
        [row] = db.query("SELECT token_hash FROM actors WHERE public_id = ?", (agent["id"],))
    finally:
        db.close()
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()


def test_an_agent_in_many_projects_connects_without_naming_one(client, projects):
    made = add(client, projects=[{"project_id": p, "role": "tester"} for p in reversed(projects)])
    assert made["settings"]["stdio"]["args"][-2:] == ["--as", made["agent"]["id"]]
    assert "--project" not in made["settings"]["stdio"]["args"]


def test_an_agent_may_be_added_in_no_project_yet(client):
    assert add(client)["agent"]["projects"] == []


def test_there_is_no_role_in_the_organization(client, projects):
    res = client.post("/api/agents", json={"name": "bot", "role": "pm", "projects": []})
    assert res.status_code == 422
    agent = add(client)["agent"]
    res = client.put(f"/api/agents/{agent['id']}/access", json={"role": "pm", "projects": [], "version": 1})
    assert res.status_code == 422


def test_the_memberships_are_replaced_and_the_agent_disabled_enabled_or_given_a_new_token(client, projects):
    first = add(client)
    agent_id = first["agent"]["id"]
    assert first["agent"]["version"] == 1
    res = client.put(
        f"/api/agents/{agent_id}/access",
        json={"projects": [{"project_id": projects[0], "role": "pm"}], "version": 1},
    )
    assert res.status_code == 200, res.text
    assert (res.json()["projects"], res.json()["version"]) == (
        [{"project_id": projects[0], "role": "pm", "specialty": None}],
        2,
    )
    disabled = client.post(f"/api/agents/{agent_id}/disable", json={"version": 2}).json()
    assert (disabled["disabled"], disabled["version"]) == (True, 3)
    enabled = client.post(f"/api/agents/{agent_id}/enable", json={"version": 3}).json()
    assert (enabled["disabled"], enabled["version"]) == (False, 4)
    again = client.post(f"/api/agents/{agent_id}/token", json={"version": 4})
    assert again.status_code == 200
    assert again.json()["token"] not in (first["token"], "")
    assert (again.json()["agent"]["id"], again.json()["agent"]["version"]) == (agent_id, 5)


def test_a_membership_has_a_specialty_or_none(client, projects):
    made = add(client, projects=[{"project_id": projects[0], "role": "developer", "specialty": " frontend "}])
    assert made["agent"]["projects"] == [{"project_id": projects[0], "role": "developer", "specialty": "frontend"}]
    res = client.put(
        f"/api/agents/{made['agent']['id']}/access",
        json={"projects": [{"project_id": projects[0], "role": "developer", "specialty": None}], "version": 1},
    )
    assert res.json()["projects"] == [{"project_id": projects[0], "role": "developer", "specialty": None}]
    too_long = [{"project_id": projects[1], "role": "tester", "specialty": "x" * 21}]
    assert client.post("/api/agents", json={"name": "qa-bot", "projects": too_long}).status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "access", {"projects": []}),
        ("POST", "disable", {}),
        ("POST", "token", {}),
    ],
)
def test_a_change_made_on_a_stale_agent_is_refused_with_the_agent_as_it_is_now(client, projects, method, path, body):
    """Two people edit the same agent: the second, who saw the first version, is refused and changes nothing."""
    agent = add(client)["agent"]
    tester = {"projects": [{"project_id": projects[0], "role": "tester"}], "version": 1}
    first = client.put(f"/api/agents/{agent['id']}/access", json=tester)
    assert first.status_code == 200, first.text
    res = client.request(method, f"/api/agents/{agent['id']}/{path}", json={**body, "version": 1})
    assert (res.status_code, res.json()["code"]) == (409, "version_conflict"), res.text
    assert res.json()["current"] == first.json()
    assert client.get("/api/agents").json() == [first.json()]


@pytest.mark.parametrize("path", ["access", "disable", "enable", "token"])
def test_a_change_of_an_agent_needs_its_version(client, path):
    agent = add(client)["agent"]
    res = client.request("PUT" if path == "access" else "POST", f"/api/agents/{agent['id']}/{path}", json={})
    assert res.status_code == 422
    assert client.get("/api/agents").json() == [agent]


def test_only_an_agent_that_did_nothing_is_removed(client, add_task):
    idle, busy = add(client, "idle")["agent"], add(client, "busy")["agent"]
    add_task(client, assignee_id=busy["actor_id"])
    assert client.delete(f"/api/agents/{idle['id']}").status_code == 204
    res = client.delete(f"/api/agents/{busy['id']}")
    assert (res.status_code, res.json()["code"]) == (409, "agent_has_work")
    assert "disable it instead" in res.json()["detail"]
    assert [a["name"] for a in client.get("/api/agents").json()] == ["busy"]


@pytest.mark.parametrize(
    ("body", "status", "detail"),
    [
        ({"name": "me"}, 409, "already the name of an actor"),  # code actor_name_taken
        ({"name": "two words"}, 422, "An actor's name is"),
        ({"name": "bot", "projects": [{"project_id": 9, "role": "pm"}]}, 404, "Project 9 not found"),
        (
            {"name": "bot", "projects": [{"project_id": 1, "role": "pm"}, {"project_id": 1, "role": "x"}]},
            422,
            None,
        ),
        ({"name": "bot", "projects": [{"project_id": 1, "role": "boss"}]}, 422, None),
        ({"name": "bot", "token": "mine"}, 422, None),
    ],
)
def test_a_refusal_says_why(client, projects, body, status, detail):
    res = client.post("/api/agents", json=body)
    assert res.status_code == status, res.text
    if detail:
        assert detail in res.json()["detail"]
    assert client.get("/api/agents").json() == []


def test_a_project_given_twice_is_refused(client, projects):
    res = client.post(
        "/api/agents",
        json={"name": "bot", "projects": [{"project_id": projects[0], "role": r} for r in ("pm", "tester")]},
    )
    assert (res.status_code, res.json()["detail"]) == (422, "A project is given twice")


@pytest.mark.parametrize("path", ["/api/agents/act_00000000/token", "/api/agents/act_00000000/disable"])
def test_an_unknown_or_malformed_agent_is_not_found(client, path):
    assert client.post(path, json={"version": 1}).status_code == 404
    assert client.post("/api/agents/1/token", json={"version": 1}).status_code == 422
    assert client.delete("/api/agents/act_00000000").status_code == 404


def test_a_page_of_another_site_cannot_add_an_agent(client):
    res = client.post("/api/agents", json={"name": "bot"}, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    assert client.get("/api/agents").json() == []


def test_the_settings_over_http_are_given_when_the_server_s_url_is_known(
    client, monkeypatch, tmp_path, static_dir, files_dir, clock
):
    made = add(client)
    assert made["settings"]["http"] is None
    monkeypatch.setenv("ORYLUNEX_MCP_URL", "http://10.8.0.1:8765/")
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir, files_dir=files_dir, clock=clock)
    with signed_in(app, headers=SCRIPT_HEADERS) as other:
        again = other.post(f"/api/agents/{made['agent']['id']}/token", json={"version": 1})
    assert again.status_code == 200, again.text
    assert again.json()["settings"]["http"] == {
        "type": "http",
        "url": "http://10.8.0.1:8765/mcp",
        "headers": {"X-Orylunex-Agent": made["agent"]["id"], "Authorization": f"Bearer {again.json()['token']}"},
    }


def test_a_project_has_at_most_one_pm(client, projects):
    """Refused with 409 `one_pm`, naming the project's code and its PM."""
    add(client, "lead-bot", [{"project_id": projects[0], "role": "pm"}])
    res = client.post("/api/agents", json={"name": "two", "projects": [{"project_id": projects[0], "role": "pm"}]})
    assert res.status_code == 409
    code = client.get(f"/api/projects/{projects[0]}").json()["code"]
    assert res.json()["code"] == "one_pm"
    assert res.json()["detail"] == f"Project {code} already has a PM: lead-bot. Make that agent something else first."
    # The web UI writes its own sentence from these.
    assert (res.json()["project"], res.json()["pm"]) == (code, "lead-bot")
    other = add(client, "other-bot", [{"project_id": projects[0], "role": "developer"}])["agent"]
    res = client.put(
        f"/api/agents/{other['id']}/access",
        json={"version": other["version"], "projects": [{"project_id": projects[0], "role": "pm"}]},
    )
    assert (res.status_code, res.json()["code"]) == (409, "one_pm")
