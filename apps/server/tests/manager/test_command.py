"""`orylunex orbits` as the system runs it: told to end, and killed."""

import os
import signal
import subprocess
import sys
import time
from importlib.metadata import version

import pytest
from test_manager import of_the_team, orbit_pid, reached

from orylunex.orbit.wire import AwayError, Wire, socket_path


@pytest.fixture
def command(stage):
    made = []

    def start():
        env = {"PATH": "/usr/bin:/bin", "HOME": str(stage.home), "SHELL": "/bin/sh"}
        env["ORYLUNEX_MCP_PORT"] = str(stage.orbit.server.server_port)
        log = (stage.home / "log").open("ab")
        words = [sys.executable, "-m", "orylunex.cli", "--db", str(stage.path), "orbits"]
        made.append(subprocess.Popen(words, env=env, cwd="/", stdin=subprocess.DEVNULL, stdout=log, stderr=log))
        reached(lambda: made[-1].poll() is not None or answers(stage))
        return made[-1]

    stage.web = Wire(socket_path(), version("orylunex"), stage.path)
    yield start
    for each in made:
        if each.poll() is None:
            each.terminate()
            each.wait(30)


def answers(stage):
    try:
        return stage.ask("state")
    except AwayError:
        return None


def test_told_to_end_it_stops_its_teams_and_keeps_them_wanted(stage, command):
    stage.orbit.plan(dev=["slow"])
    manager = command()
    stage.ask("start")
    reached(lambda: any(c["step"] == "dev" for c in stage.orbit.calls()))
    manager.terminate()
    assert manager.wait(30) == 0
    assert not of_the_team(stage) and not socket_path().exists() and stage.wanted().wanted
    log = (stage.home / "log").read_text()
    assert "oryl_" not in log and "Traceback" not in log


def test_after_it_was_killed_the_next_one_goes_on(stage, command):
    manager = command()
    stage.ask("start")
    stage.until("running", "waiting")
    old = orbit_pid(stage)
    manager.kill()
    manager.wait()
    assert socket_path().exists()  # left over
    command()
    stage.until("running", "waiting", seconds=30)
    assert orbit_pid(stage) != old


def test_killed_in_the_middle_of_a_stop_it_starts_nothing_again(stage, command):
    manager = command()
    stage.ask("start")
    stage.until("running", "waiting")
    os.kill(orbit_pid(stage), signal.SIGSTOP)
    stage.ask("stop")
    manager.kill()
    manager.wait()
    command()
    stage.until("stopping")
    stage.ask("force-stop")
    stage.until("off")
    time.sleep(0.5)
    assert not of_the_team(stage) and answers(stage)["doing"] == "off"


def test_there_is_one_for_a_user(command, stage):
    command()
    assert command().wait(10) == 1
    assert "another one runs already" in (stage.home / "log").read_text()
