"""What runs the teams as the third part of `orylunex service`, over stand-ins for launchd and systemd."""

import plistlib
import re
from contextlib import closing

import pytest
from fake_system import service, service_file

from orylunex import service_orbit
from orylunex.background.system import MCP, ORBIT
from orylunex.core.db import Database
from orylunex.core.files import private_folder, take
from orylunex.orbit.wire import mark_of, socket_path
from orylunex.runner.state import locks_folder
from orylunex.service_cli import MCP_FAILED
from orylunex.services import build_services


def steps(fake, count=0):
    said = []
    for line in fake.changes[count:]:
        if step := re.search(r"bootstrap|bootout|--user (?:start|stop)", line):
            of = re.search(r"orylunex[-.](mcp|orbit)", line)
            what = "start" if step[0].endswith(("start", "bootstrap")) else "stop"
            said.append(f"{what} {of[1] if of else 'web'}")
    return said


@pytest.fixture(autouse=True)
def room(monkeypatch):
    """The folder of a test is longer than a socket can have."""
    monkeypatch.setattr("orylunex.manager.server.LONGEST_PATH", 1000)


@pytest.fixture
def three(fake, org):
    assert service("install", "--orbit") == 0
    return fake


def test_it_brings_the_mcp_server_and_a_mark(three, tmp_path):
    assert three.process and three.mcp.process and three.orbit.process
    assert service_file(tmp_path, MCP) and mark_of(socket_path()).exists()
    said = service_file(tmp_path, ORBIT).read_text()
    if said.startswith("<?xml"):
        made = plistlib.loads(said.encode())
        assert (made["ExitTimeOut"], made["ProcessType"], made["ProgramArguments"][-1]) == (90, "Interactive", "orbits")
        assert "ProcessType" not in plistlib.loads(service_file(tmp_path).read_bytes())
    else:
        assert "TimeoutStopSec=90\nKillMode=mixed\nOOMPolicy=continue\n" in said and '"orbits"' in said
        assert "KillMode" not in service_file(tmp_path).read_text()


@pytest.mark.parametrize("command", [["install"], ["restart"]])
def test_it_stops_first_and_starts_last(three, capsys, command):
    count = len(three.changes)
    capsys.readouterr()
    assert service(*command) == 0
    assert "Its sessions have 30 seconds to commit" in capsys.readouterr().out
    did = steps(three, count)
    assert did[0] == "stop orbit" and did[-1] == "start orbit" and did.index("stop mcp") < did.index("stop web")


def test_start_brings_up_only_what_does_not_run(three):
    three.orbit.process, three.orbit.loaded, count = None, False, len(three.changes)
    assert service("start") == 0
    assert "start orbit" in steps(three, count) and "start web" not in steps(three, count) and three.orbit.process


def test_status_names_it_once_it_is_there(three, capsys):
    capsys.readouterr()
    assert service("status") == 0
    assert f"Orbit       running, process {three.orbit.process}" in capsys.readouterr().out
    three.orbit.process = None
    assert service("status") == 1


def test_one_that_fails_is_said_and_the_others_go_on(fake, org, capsys):
    fake.orbit.crashes = True
    assert service("install", "--orbit") == service_orbit.ORBIT_FAILED
    assert "Its last lines" in capsys.readouterr().err and fake.process and fake.mcp.process


def test_a_web_app_that_does_not_come_up_leaves_the_teams_running(three):
    three.crashes = True
    assert service("restart") == 1
    assert three.orbit.process


def test_uninstall_turns_every_project_off(three, org, capsys):
    with closing(Database(org / "orylunex.db")) as db:
        s = build_services(db, org / "files")
        project = s.projects.add("Shop", code="SHP")
        s.actors.add_agent("lead-1", {project.id: "pm"})
        s.orbit.configure(project.id, 'repository = "/work/shop"\nbase_branch = "main"\n', 0, [])
        s.orbit.start(project.id, [])
    capsys.readouterr()
    assert service("uninstall") == 0
    assert "Orylunex, the MCP server and Orbit" in capsys.readouterr().out
    assert not mark_of(socket_path()).exists()
    with closing(Database(org / "orylunex.db")) as db:
        assert not build_services(db, org / "files").orbit.orbit(project.id).wanted


def test_a_folder_that_is_open_to_others_is_refused_before_anything(fake, org, capsys):
    org.chmod(0o755)
    assert service("install", "--orbit") == 1
    assert "is open to other users: chmod 700" in capsys.readouterr().err and fake.changes == []


def test_a_team_at_work_is_named(org, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert service_orbit.teams_at_work() == ""
    private_folder(locks_folder())
    (locks_folder() / "OLD_12345678.lock").touch()
    with take(locks_folder() / "SHP_12345678.lock"):
        assert service_orbit.teams_at_work().startswith("Orbit runs for SHP. Stop it in its project on the web")


def test_orbit_starts_also_when_the_mcp_server_does_not(three):
    service("stop")
    three.mcp.crashes = True
    assert service("start") == MCP_FAILED
    assert three.orbit.process is not None
