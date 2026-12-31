"""The configuration of a project's orbit through the API: for admins alone, one version after another."""

import pytest
from fastapi.testclient import TestClient
from signing import SCRIPT_HEADERS, join, make_app, signed_in

from orylunex.core.db import Database

GOOD = '# the shop\r\nrepository = "/work/shop"\nbase_branch = "main"\n\n'
SECRET = "hunter2-Zq9"


@pytest.fixture
def app(tmp_path, static_dir):
    return make_app(tmp_path / "orylunex.db", static_dir=static_dir)


@pytest.fixture
def client(app):
    with signed_in(app, headers=SCRIPT_HEADERS) as made:
        yield made


@pytest.fixture
def at(client):
    project = client.post("/api/projects", json={"name": "Shop", "code": "SHP"}).json()["id"]
    return f"/api/projects/{project}/orbit/configuration"


def save(client, at, text=GOOD, version=0):
    return client.put(at, json={"text": text, "version": version})


def test_a_text_is_kept_word_for_word_with_who_wrote_it(client, at, clock):
    empty = client.get(at).json()
    assert (empty["text"], empty["version"], empty["updated_by"], empty["problems"]) == ("", 0, None, [])
    saved = save(client, at)
    assert saved.status_code == 200, saved.text
    body = client.get(at).json()
    assert body == saved.json()
    assert (body["text"], body["version"], body["updated_at"]) == (GOOD, 1, clock.now.isoformat())
    assert body["updated_by"]["name"] == "Me" and [s["key"] for s in body["suggestions"]] == ["check", "setup"]
    assert save(client, at, GOOD + 'check = "npm test"\n', 1).json()["version"] == 2


def test_the_project_remembers_who_changed_it_and_not_what(client, at):
    save(client, at)
    save(client, at, version=1)  # the same text: no change
    history = client.get(at.replace("orbit/configuration", "history")).json()
    assert [(e["type"], e["changes"], e["actor"]["name"]) for e in history] == [("orbit_configured", {}, "Me")]


def test_what_is_wrong_is_not_saved_and_not_repeated(client, at, tmp_path, caplog):
    caplog.set_level("DEBUG")
    for text in (f'{GOOD}[lead]\ntoken = "oryl_{SECRET}"\n', f'repository = "https://me:{SECRET}@host/x"\n'):
        refused = save(client, at, text)
        assert (refused.status_code, refused.json()["code"]) == (422, "orbit_configuration")
        assert refused.json()["problems"] and SECRET not in refused.text
    assert client.get(at).json()["version"] == 0
    assert SECRET not in caplog.text
    kept = b"".join(path.read_bytes() for path in tmp_path.glob("orylunex.db*") if path.is_file())
    assert kept and SECRET.encode() not in kept


def test_the_second_of_two_admins_is_told_and_gets_what_the_first_wrote(client, at):
    first, theirs = save(client, at), GOOD + "# mine\n"
    refused = save(client, at, theirs)
    assert (refused.status_code, refused.json()["code"]) == (409, "version_conflict")
    assert refused.json()["current"] == first.json()
    assert save(client, at, theirs, 1).json()["text"] == theirs


def test_a_member_gets_nothing_of_it(app, client, at):
    save(client, at)
    member = join(app, client, "bob")
    for answer in (member.get(at), save(member, at, version=1)):
        assert (answer.status_code, answer.json()["code"]) == (403, "admin_only")
        assert "/work/shop" not in answer.text
    assert client.get(at).json()["version"] == 1


def test_the_token_of_an_agent_opens_nothing_of_it(app, client, at):
    save(client, at)
    works = [{"project_id": int(at.split("/")[3]), "role": "pm"}]
    token = client.post("/api/agents", json={"name": "Dev", "projects": works}).json()["token"]
    agent = TestClient(app, headers={**SCRIPT_HEADERS, "Authorization": f"Bearer {token}"})
    assert [agent.get(at).status_code, save(agent, at, version=1).status_code] == [401, 401]


def test_orylunex_own_data_is_never_opened(client, at, tmp_path):
    refused = save(client, at, f'{GOOD}allow_read = ["{tmp_path.resolve()}"]\n')
    assert [p["key"] for p in refused.json()["problems"]] == ["allow_read"]


def test_a_project_that_is_gone_takes_it_along(client, at, tmp_path):
    save(client, at)
    assert client.get("/api/projects/99/orbit/configuration").status_code == 404
    assert save(client, "/api/projects/99/orbit/configuration").status_code == 404
    assert save(client, "/api/projects/99/orbit/configuration", "wrong").status_code == 404
    client.delete(at.removesuffix("/orbit/configuration"))
    db = Database(tmp_path / "orylunex.db")
    try:
        assert db.query("SELECT 1 FROM orbit_configurations") == []
    finally:
        db.close()
