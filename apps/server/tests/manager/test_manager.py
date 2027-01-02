"""Start, Stop and Force stop over the socket, with real runners."""

import json
import os
import signal
import sqlite3
import time
from dataclasses import replace
from unittest.mock import Mock

import pytest
from manager_stage import QUICK

from orylunex.orbit.service import NotReadyError
from orylunex.orbit.wire import AwayError, RefusedError, Wire, socket_path
from orylunex.runner.processes import _ps, processes, states


def of_the_team(stage):
    """What still runs of it."""
    mine = [line.split(None, 1) for line in _ps("-axo", "pid=,command=") if str(stage.orbit.fake) in line]
    return [pid for pid, _ in mine if states([int(pid)]).get(int(pid)) not in (None, "Z") and int(pid) != os.getpid()]


def orbit_pid(stage):
    """0 for the moment in which the next one writes the file."""
    return int((stage.folder / "orbit.lock").read_text().partition(" ")[0] or 0)


def events(stage):
    found = [e for e in stage.services.projects.history(stage.project.id)[0] if e.type.startswith("orbit_")]
    return [e.type.removeprefix("orbit_") for e in found][::-1]


def reached(true, seconds=60):
    end = time.monotonic() + seconds
    while not (found := true()):
        assert time.monotonic() < end
        time.sleep(0.02)
    return found


def test_an_admin_starts_and_stops_it(stage):
    stage.manage()
    assert stage.ask("state") == {"doing": "off"}
    stage.ask("start")
    assert stage.wanted().wanted and stage.wanted().changed_by["name"] == "Me"
    reached(lambda: sorted(stage.orbit.world.finished) == [1, 2], 40)
    assert stage.db.query("SELECT COUNT(*) FROM orbit_tokens")[0][0] == 1
    stage.ask("start")  # a second admin gets what the first made
    assert stage.ask("stop")["doing"] in ("running", "waiting", "stopping", "off")
    stage.until("off")
    assert not stage.wanted().wanted and stage.wanted().reason == ""
    assert not of_the_team(stage) and events(stage) == ["configured", "started", "stopped"]
    assert not stage.db.query("SELECT 1 FROM orbit_tokens")


def test_force_stop_ends_one_that_hangs_with_its_sessions(stage):
    stage.orbit.plan(dev=["deaf"])
    stage.manage()
    stage.ask("start")
    reached(lambda: any(c["step"] == "dev" for c in stage.orbit.calls()))
    os.kill(orbit_pid(stage), signal.SIGSTOP)
    began = time.monotonic()
    stage.ask("stop")
    assert stage.until("stopping")["until"] > time.time()
    stage.ask("force-stop")
    stage.until("off")
    assert time.monotonic() - began < 8 and not of_the_team(stage)
    assert events(stage)[-2:] == ["stopped", "force_stopped"]


def test_a_stop_that_takes_too_long_becomes_a_force_stop(stage):
    stage.manage(times=replace(QUICK, stop=0.5))
    stage.ask("start")
    reached(stage.orbit.calls)
    os.kill(orbit_pid(stage), signal.SIGSTOP)
    stage.ask("stop")
    stage.until("off")
    assert not of_the_team(stage)


def test_after_a_crash_nothing_is_left_and_it_starts_again_and_the_fourth_stops_it(stage):
    stage.orbit.plan(dev=["detached", "detached"])
    stage.manage()
    stage.ask("start")
    for _ in range(3):
        stage.until("running", "waiting")
        os.kill(orbit_pid(stage), signal.SIGKILL)
        assert stage.until("restarting")["why"] == "unknown"
        assert not of_the_team(stage) and stage.wanted().wanted
    stage.until("running", "waiting")
    os.kill(orbit_pid(stage), signal.SIGKILL)
    stage.until("off")
    assert not stage.wanted().wanted and stage.wanted().reason == "unknown"


def test_what_is_missing_is_said_at_once_to_who_pressed_and_waited_for_otherwise(stage):
    away = stage.orbit.fake / "logged-out"
    away.write_text("")
    manager = stage.manage()
    stage.ask("start")
    stage.until("off")
    assert stage.wanted().reason == "login" and stage.wanted().changed_by is None
    stage.services.orbit.start(stage.project.id, stage.folders())  # as the last manager left it
    manager.go_on()
    assert stage.until("restarting")["why"] == "login"
    away.unlink()
    stage.until("running", "waiting")


def test_what_stays_missing_stops_it(stage):
    (stage.orbit.fake / "logged-out").write_text("")
    stage.services.orbit.start(stage.project.id, stage.folders())
    stage.manage(times=replace(QUICK, missing_for=10))  # a busy machine takes seconds for the first try
    stage.until("restarting")
    stage.until("off", seconds=40)
    assert stage.wanted().reason == "login"


def test_stop_ends_the_wait_for_the_next_try(stage):
    (stage.orbit.fake / "logged-out").write_text("")
    stage.services.orbit.start(stage.project.id, stage.folders())
    stage.manage()
    stage.until("restarting")
    stage.ask("stop")
    stage.until("off")
    assert not stage.wanted().wanted


def test_a_manager_that_ends_leaves_it_wanted_and_the_next_goes_on(stage):
    first = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    first.close()
    assert stage.wanted().wanted and not of_the_team(stage)
    stage.managers.pop()[1].close()
    stage.manage()
    stage.until("running", "waiting")


def test_an_orbit_in_a_terminal_is_not_ended(stage):
    terminal = stage.orbit
    terminal.start(number=stage.project.id, copy="another")
    lock = stage.folder / "orbit.lock"
    reached(lambda: lock.exists() and "managed" in lock.read_text())
    lock.write_text(lock.read_text().split("\n")[0])  # as one of 0.2.4 in a terminal writes it
    stage.manage()
    stage.ask("start")
    stage.until("off")
    assert stage.wanted().reason == "locked" and terminal.process.poll() is None


@pytest.mark.parametrize("force", [False, True])
def test_one_that_a_killed_manager_left_is_waited_for(stage, force):
    old = stage.orbit
    old.start(number=stage.project.id, copy="another")
    lock = stage.folder / "orbit.lock"
    reached(lambda: lock.exists() and "managed" in lock.read_text())
    stage.services.orbit.start(stage.project.id, stage.folders())
    stage.services.orbit.stop(stage.project.id)
    stage.manage()
    assert stage.until("stopping")
    if force:
        stage.ask("force-stop")
    else:
        old.process.stdin.close()
    old.process.wait(10)
    stage.until("off")


def test_a_start_is_refused_with_its_reason(stage):
    stage.manage()
    stage.services.actors.set_access(stage.pm.actor.public_id, projects={})
    with pytest.raises(RefusedError) as said:
        stage.ask("start")
    assert (said.value.status, said.value.code) == (409, NotReadyError.code) and said.value.data == {"missing": "pm"}
    with pytest.raises(RefusedError):
        stage.ask("start", decided={"folder": "elsewhere"})
    with pytest.raises(RefusedError):
        stage.ask("dance")


def test_another_folder_waits_for_a_decision(stage, tmp_path):
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    stage.ask("stop")
    stage.until("off")
    moved = stage.orbit.shop.rename(tmp_path / "moved")
    stage.configure(stage.orbit.text().replace(str(stage.orbit.shop), str(moved)))
    stage.ask("start")
    stage.until("off")
    assert stage.wanted().reason == "folder" and stage.wanted().about["now"] == str(moved)
    stage.ask("start", decided={"folder": "same"})
    stage.until("running", "waiting")
    assert json.loads(stage.orbit.state.read_text())["repository"] == str(moved)


def test_restart_takes_the_new_configuration_or_changes_nothing(stage):
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    first = orbit_pid(stage)
    stage.configure(stage.orbit.text("check = 'true'"))
    stage.ask("restart")
    reached(lambda: orbit_pid(stage) not in (0, first))
    stage.until("running", "waiting")
    assert stage.wanted().text_version == 2 and first not in processes()


def test_the_socket_tells_another_version_and_another_database(stage, tmp_path):
    with pytest.raises(AwayError) as said:
        stage.ask("state")
    assert said.value.code == "away"
    stage.manage()
    for version, db, code in (("1.0.0", stage.path, "version"), ("9.9.9", tmp_path / "other.db", "database")):
        with pytest.raises(AwayError) as said:
            Wire(socket_path(), version, db).ask("state", project=stage.project.id)
        assert said.value.code == code
    assert socket_path().stat().st_mode & 0o777 == 0o600


def test_what_fails_in_a_command_is_in_the_log_of_the_service(stage, caplog):
    manager = stage.manage()
    for command in ("state", "follow"):
        caplog.clear()
        manager.state = Mock(side_effect=OSError("the disk hangs"))
        with pytest.raises(AwayError):
            stage.ask("state") if command == "state" else next(stage.web.follow(stage.project.id))
        reached(lambda: "the disk hangs" in caplog.text)


def test_start_tries_claude_at_once_and_a_restart_of_the_service_waits(stage):
    """After Claude did not answer, which the state keeps."""
    first = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    stage.ask("stop")
    stage.until("off")
    first.close()
    stage.managers.pop()[1].close()
    kept = stage.state_file()
    kept["service"] = {"tries": 2, "after": time.time() + 9999, "at": time.time()}
    stage.orbit.state.write_text(json.dumps(kept))
    stage.services.orbit.start(stage.project.id, stage.folders())
    manager = stage.manage()
    assert "Claude does not answer, tried again at" in stage.until("waiting")["waits"]
    assert manager.running() and stage.state_file()["service"]["after"] > time.time()
    stage.ask("restart")
    reached(lambda: stage.state_file()["service"].get("after", 0) < time.time())


def test_an_end_that_fails_is_in_the_log_of_the_service(stage, caplog):
    manager = stage.manage()
    stage.ask("state")
    keeper = manager._keeper(stage.project.id)
    keeper._end_child = Mock(side_effect=OSError("ps hangs"))
    keeper._told.put(Mock(side_effect=RuntimeError("something")))
    reached(lambda: "what it started may not have ended" in caplog.text and "ps hangs" in caplog.text)


def test_its_reason_waits_for_a_database_on_the_same_full_disk(stage):
    manager = stage.manage()
    service, fails = manager._of.orbit, [True]
    write = service.stopped_by_itself

    def stopped(*args):
        if fails[0]:
            raise sqlite3.OperationalError("database or disk is full")
        write(*args)

    service.stopped_by_itself = stopped
    service.switch_on(stage.project.id, service.ready(stage.project.id, stage.folders()))
    keeper = manager._keeper(stage.project.id)
    keeper._told.put(lambda: keeper._finish("disk", {}))
    assert stage.until("restarting")["why"] == "disk"
    fails[0] = False
    stage.until("off")
    assert (stage.wanted().wanted, stage.wanted().reason) == (False, "disk")
