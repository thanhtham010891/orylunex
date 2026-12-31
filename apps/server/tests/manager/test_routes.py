"""Start and stop over HTTP: the web app and the manager as two programs that share a database."""

import json
from importlib.metadata import version

import pytest
from signing import SCRIPT_HEADERS, join, make_app, signed_in
from test_manager import reached

from orylunex.orbit.wire import mark_of, socket_path

COMMANDS = ("start", "restart", "stop", "force-stop", "fetch")


@pytest.fixture
def web(stage, static_dir):
    app = make_app(stage.path, static_dir=static_dir)
    with signed_in(app, headers=SCRIPT_HEADERS) as client:
        stage.app = app
        yield client


@pytest.fixture
def at(stage):
    return f"/api/projects/{stage.project.id}/orbit"


@pytest.fixture
def managed(stage):
    stage.manage(version=version("orylunex"))
    mark_of(socket_path()).touch()
    return stage


def press(client, at, command, body=None):
    return client.post(f"{at}/{command}", json={} if command == "start" and body is None else body)


def test_without_the_service_the_page_says_so_and_nothing_starts(web, at, stage):
    said = web.get(at).json()
    assert (said["installed"], said["doing"], said["missing"]) == (False, "off", "")
    refused = press(web, at, "start")
    assert (refused.status_code, refused.json()["code"], refused.json()["why"]) == (503, "orbit_away", "away")
    assert stage.wanted() is None


def test_an_admin_starts_and_stops_it(web, at, managed):
    started = press(web, at, "start")
    assert started.status_code == 200, started.text
    assert started.json()["wanted"] and started.json()["by"]["name"] == "Me"
    reached(lambda: web.get(at).json()["doing"] in ("running", "waiting"))
    managed.configure(managed.orbit.text("check = 'true'"))
    assert web.get(at).json()["changed"]
    press(web, at, "restart")
    assert not web.get(at).json()["changed"]
    press(web, at, "stop")
    reached(lambda: web.get(at).json()["doing"] == "off")
    assert not web.get(at).json()["wanted"]


def test_a_member_sees_the_state_without_paths_and_presses_nothing(web, at, managed):
    managed.configure(managed.orbit.text().replace(str(managed.orbit.shop), "/no/such/shop"))
    press(web, at, "start")
    reached(lambda: web.get(at).json()["reason"])
    lan = join(managed.app, web, "lan")
    admin, seen = web.get(at).json(), lan.get(at).json()
    assert "/no/such/shop" in json.dumps(admin) and "/no/such/shop" not in json.dumps(seen)
    assert seen["reason"] == admin["reason"] != "" and seen["about"] == {}
    for command in COMMANDS:
        assert press(lan, at, command).status_code == 403


def test_what_the_manager_refuses_is_answered_as_it_says_it(web, at, managed):
    managed.services.actors.set_access(managed.pm.actor.public_id, projects={})
    refused = press(web, at, "start")
    assert (refused.status_code, refused.json()["code"], refused.json()["missing"]) == (409, "orbit_not_ready", "pm")
    assert press(web, "/api/projects/999/orbit", "stop").status_code == 404
    assert press(web, at, "start", {"folder": "elsewhere"}).status_code == 422


@pytest.mark.parametrize("text", ["{}", '{"milestones": 1}', "[]", "{"])
def test_a_broken_file_about_the_code_breaks_no_page(web, at, managed, text):
    managed.folder.mkdir(parents=True, exist_ok=True)
    (managed.folder / "code.json").write_text(text)
    assert web.get(at).json()["code"] is None


def test_where_the_code_is_goes_to_admins_only(web, at, managed):
    press(web, at, "start")
    reached(lambda: (web.get(at).json()["code"] or {}).get("milestones"), 40)
    press(web, at, "stop")
    reached(lambda: web.get(at).json()["doing"] == "off")
    lan = join(managed.app, web, "lan")
    admin, seen = web.get(at).json()["code"], lan.get(at).json()["code"]
    assert admin["copy_path"] == str(managed.orbit.workspace / "repository")
    assert seen["copy_path"] == "" and seen["branch"] == admin["branch"] == "main"
    assert [m["task"] for m in seen["milestones"]] == [m["task"] for m in admin["milestones"]] == [40]
    assert admin["milestones"][0]["commit"] and not seen["milestones"][0]["commit"]
