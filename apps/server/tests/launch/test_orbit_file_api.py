"""Start orbit through the API: the orbit file, which the runner's own reader takes as it is."""

import hashlib
import socket
import sqlite3
import sys

import pytest

from orylunex.core.db import Database
from orylunex.core.errors import InvalidError
from orylunex.core.machine import on_this_machine
from orylunex.runner import orbitfile

MACHINE = {
    "repository": "/work/shop/",
    "base_branch": "main",
    "check_command": "npm test",
    "setup": "npm ci --ignore-scripts",
    "mcp_url": "http://127.0.0.1:8765",
}


@pytest.fixture
def shop(client):
    made = client.post("/api/projects", json={"name": "Shop", "code": "SHP"}).json()
    kept = [{k: s[k] for k in ("id", "name", "category", "color")} for s in made["statuses"]]
    at = next(i for i, s in enumerate(kept) if s["category"] == "in_progress")
    kept.insert(at + 1, kept[at] | {"id": None, "name": "Ready to merge"})
    res = client.put(f"/api/projects/{made['id']}/statuses", json={"version": made["version"], "statuses": kept})
    assert res.status_code == 200, res.text
    return made


def add(client, name, *memberships):
    projects = [{"project_id": p["id"], "role": role} for p, role in memberships]
    res = client.post("/api/agents", json={"name": name, "projects": projects})
    assert res.status_code == 201, res.text
    return res.json()["agent"]


def choice(agent, does, **changes):
    return {"id": agent["id"], "version": agent["version"], "does": does, "model": "sonnet"} | changes


def write(client, project, chosen, **fields):
    return client.post(f"/api/projects/{project['id']}/orbit-file", json=MACHINE | {"agents": chosen} | fields)


def hashes(tmp_path):
    db = Database(tmp_path / "orylunex.db")
    try:
        return {r["public_id"]: r["token_hash"] for r in db.query("SELECT public_id, token_hash FROM actors")}
    finally:
        db.close()


def test_the_runner_reads_the_file_as_it_was_written(client, shop, tmp_path, caplog):
    caplog.set_level("DEBUG")
    other = client.post("/api/projects", json={"name": "Admin", "code": "ADM"}).json()
    pm = add(client, "pm-bot", (shop, "pm"))
    dev = add(client, "dev-bot", (shop, "developer"), (other, "tester"))
    res = write(client, shop, [choice(pm, "plan", model="opus"), choice(dev, "develop")])
    assert res.status_code == 200, res.text
    assert res.headers["cache-control"] == "no-store"
    body = res.json()
    assert body["filename"] == "orbit.toml" and body["other_projects"] == ["ADM"]

    path = tmp_path / "orbit.toml"
    path.write_text(body["text"], encoding="utf-8")
    path.chmod(0o600)
    team = orbitfile.load(path)
    assert (team.project, str(team.repository), team.base_branch) == ("SHP", "/work/shop", "main")
    assert team.setup == ("npm", "ci", "--ignore-scripts") and team.check == "npm test"
    assert team.merge_status == "Ready to merge"
    assert [(a.id, a.name, a.does, a.model) for a in team.agents] == [
        (pm["id"], "pm-bot", "plan", "opus"),
        (dev["id"], "dev-bot", "develop", "sonnet"),
    ]
    stored = hashes(tmp_path)
    for agent in team.agents:
        assert stored[agent.id] == hashlib.sha256(agent.token.encode()).hexdigest()
        assert agent.token not in caplog.text
    # On this machine, no session may read the folder of the database.
    assert str(tmp_path.resolve()) in team.private_paths


@pytest.mark.parametrize("host", ["[::1]", "LOCALHOST"])
def test_this_machine_by_another_address_names_the_folder(client, shop, tmp_path, host):
    chosen = [
        choice(add(client, "pm", (shop, "pm")), "plan"),
        choice(add(client, "dev", (shop, "developer")), "develop"),
    ]
    text = write(client, shop, chosen, mcp_url=f"http://{host}:8765").json()["text"]
    assert str(tmp_path.resolve()) in text


def test_an_address_is_this_machines_when_it_can_be_bound(monkeypatch):
    names = {"my-mac.local": "127.0.0.2" if sys.platform == "linux" else "127.0.0.1", "far.example": "192.0.2.7"}

    def look(host, port, **_):
        return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", (names[host], port))]

    monkeypatch.setattr(socket, "getaddrinfo", look)
    assert on_this_machine("http://my-mac.local:8765")
    assert not on_this_machine("http://far.example:8765")


def test_a_server_elsewhere_names_no_folder_of_its_own(client, shop, tmp_path, monkeypatch):
    monkeypatch.setattr("orylunex.launch.service.on_this_machine", lambda _url: False)
    chosen = [
        choice(add(client, "pm", (shop, "pm")), "plan"),
        choice(add(client, "dev", (shop, "developer")), "develop"),
    ]
    text = write(client, shop, chosen, mcp_url="https://orylunex.example").json()["text"]
    assert str(tmp_path.resolve()) not in text
    # Not surely elsewhere: the runner looks for itself, and asks for the folder when Orylunex is on its machine.
    assert "\nprivate_paths = []\n" in text and "name its folder here" in text
    path = tmp_path / "orbit.toml"
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
    assert orbitfile.load(path).private_paths == ()
    path.write_text(text.replace("https://orylunex.example", "http://127.0.0.1:8765"), encoding="utf-8")
    with pytest.raises(InvalidError, match="private_paths"):
        orbitfile.load(path)


def test_the_address_is_looked_up_before_any_write_waits(client, shop, tmp_path, monkeypatch):
    chosen = [
        choice(add(client, "pm", (shop, "pm")), "plan"),
        choice(add(client, "dev", (shop, "developer")), "develop"),
    ]
    written = []

    def slow_name(_url):
        db = sqlite3.connect(tmp_path / "orylunex.db", timeout=0.1)
        try:
            db.execute("BEGIN IMMEDIATE")  # refused while the request holds the lock
            written.append(True)
        finally:
            db.close()
        return False

    monkeypatch.setattr("orylunex.launch.service.on_this_machine", slow_name)
    assert write(client, shop, chosen).status_code == 200 and written


def test_the_hint_about_scripts_is_for_a_setup_that_runs_them(client, shop):
    chosen = [
        choice(add(client, "pm", (shop, "pm")), "plan"),
        choice(add(client, "dev", (shop, "developer")), "develop"),
    ]
    assert "setup_runs_scripts = true" in write(client, shop, chosen, setup="uv sync").text
    said = write(client, shop, chosen, setup="npm ci --ignore-scripts && rm x")
    assert said.status_code == 422 and "one command" in said.text and "setup_runs_scripts" not in said.text


@pytest.mark.parametrize(
    ("does", "fields", "said"),
    [
        (("plan", "test"), {}, "at least one that develops"),
        (("develop", "develop"), {}, "plans, and nobody else"),
        (("plan", "plan"), {}, "plans, and nobody else"),
        (("plan", "develop"), {"merge_status": "Nowhere"}, "no status"),
        (("plan", "develop"), {"merge_status": "Done"}, "in progress"),
        (("plan", "develop"), {"setup": "uv sync"}, "setup_runs_scripts = true"),
        (("plan", "develop"), {"setup": "npm ci"}, "--ignore-scripts"),
        (("plan", "develop"), {"check_command": "npm test; rm x"}, "one command"),
        (("plan", "develop"), {"repository": "work"}, ""),
    ],
)
def test_a_refusal_issues_no_token(client, shop, tmp_path, does, fields, said):
    pm, dev = add(client, "pm-bot", (shop, "pm")), add(client, "dev-bot", (shop, "developer"))
    before = hashes(tmp_path)
    res = write(client, shop, [choice(pm, does[0]), choice(dev, does[1])], **fields)
    assert res.status_code == 422 and said in res.text
    assert hashes(tmp_path) == before


def test_an_agent_changed_since_leaves_every_token_as_it_was(client, shop, tmp_path):
    pm, dev = add(client, "pm-bot", (shop, "pm")), add(client, "dev-bot", (shop, "developer"))
    before = hashes(tmp_path)
    res = write(client, shop, [choice(pm, "plan"), choice(dev, "develop", version=dev["version"] + 1)])
    assert res.status_code == 409
    assert hashes(tmp_path) == before


@pytest.mark.parametrize("case", ["viewer", "other project", "disabled", "unknown"])
def test_an_agent_outside_the_team_refuses_the_file(client, shop, case):
    other = client.post("/api/projects", json={"name": "Admin", "code": "ADM"}).json()
    place = {"viewer": (shop, "viewer"), "other project": (other, "developer")}.get(case, (shop, "developer"))
    pm, odd = add(client, "pm-bot", (shop, "pm")), add(client, "odd-bot", place)
    if case == "disabled":
        client.post(f"/api/agents/{odd['id']}/disable", json={"version": odd["version"]})
    if case == "unknown":
        odd = odd | {"id": "act_00000000"}
    res = write(client, shop, [choice(pm, "plan"), choice(odd, "develop")])
    name = "act_00000000" if case == "unknown" else "odd-bot"
    assert (res.status_code, res.json()) == (422, {"detail": f"{name} is not in this project's team"})


def test_a_missing_project_is_404(client):
    chosen = [choice({"id": "act_00000000", "version": 1}, "plan")]
    assert write(client, {"id": 999}, chosen).status_code == 404


@pytest.mark.parametrize(
    "fields",
    [
        {"repository": "/"},
        {"repository": "/work\nrm"},
        {"base_branch": "a..b"},
        {"base_branch": "-x"},
        {"base_branch": "main.lock"},
        {"base_branch": "a b"},
        {"check_command": "npm test)"},
        {"check_command": "a,b"},
        {"check_command": "x" * 191},
        {"mcp_url": "ftp://h"},
        {"mcp_url": "http://h/mcp"},
        {"mcp_url": "http://u@h"},
        {"mcp_url": "http://h:99999"},
        {"mcp_url": "http://h?x=1"},
        {"mcp_url": "http://h?"},
        {"mcp_url": "http://h#"},
        {"agents": []},
        {"extra": 1},
    ],
)
def test_a_wrong_field_is_refused(client, shop, fields):
    pm, dev = add(client, "pm-bot", (shop, "pm")), add(client, "dev-bot", (shop, "developer"))
    assert write(client, shop, [choice(pm, "plan"), choice(dev, "develop")], **fields).status_code == 422


@pytest.mark.parametrize("changes", [{"model": "haiku"}, {"id": "dev-bot"}, {"does": "merge"}])
def test_a_wrong_agent_choice_is_refused(client, shop, changes):
    pm, dev = add(client, "pm-bot", (shop, "pm")), add(client, "dev-bot", (shop, "developer"))
    assert write(client, shop, [choice(pm, "plan"), choice(dev, "develop") | changes]).status_code == 422


def test_an_agent_given_twice_is_refused(client, shop):
    pm = choice(add(client, "pm-bot", (shop, "pm")), "plan")
    assert "An agent is given twice" in write(client, shop, [pm, pm]).text


def test_the_settings_of_agents_give_the_mcp_address(client, monkeypatch, tmp_path, static_dir):
    from signing import make_app, signed_in

    assert client.get("/api/agents/settings").json() == {"mcp_url": None}
    monkeypatch.setenv("ORYLUNEX_MCP_URL", "http://10.8.0.1:8765")
    other = make_app(tmp_path / "other.db", static_dir=static_dir)
    with signed_in(other, headers=dict(client.headers)) as second:
        assert second.get("/api/agents/settings").json() == {"mcp_url": "http://10.8.0.1:8765"}
