"""What comes at a bad moment: each was wrong once."""

import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time

import pytest
from test_manager import orbit_pid, reached

from orylunex.core.errors import ConflictError
from orylunex.manager.child import Child
from orylunex.manager.watch import Watch, end_all
from orylunex.runner.processes import processes, started_at


@pytest.fixture
def held_open(monkeypatch):
    """The end of an orbit takes as long as the test wants. `ending` is true once it began."""

    class Held:
        ending = go = False

    real = Child.end

    def end(self, locks):
        Held.ending = True
        reached(lambda: Held.go)
        return real(self, locks)

    monkeypatch.setattr(Child, "end", end)
    return Held


def tokens(stage):
    return stage.db.query("SELECT COUNT(*) FROM orbit_tokens")[0][0]


def test_the_sessions_of_an_orbit_in_a_terminal_go_on(stage):
    terminal = stage.orbit
    terminal.start(number=stage.project.id, copy="another")
    lock = stage.folder / "orbit.lock"
    reached(lambda: lock.exists() and "managed" in lock.read_text())
    lock.write_text(lock.read_text().split("\n")[0])
    session = subprocess.Popen(["/bin/sleep", "60"], start_new_session=True)
    (stage.folder / "locks").mkdir(exist_ok=True)
    (stage.folder / "locks" / "task-9.lock").write_text(f"{session.pid} {started_at(session.pid)}")
    stage.manage()
    stage.ask("start")
    stage.until("off")
    assert stage.wanted().reason == "locked" and session.poll() is None
    session.kill()
    session.wait()


def test_a_start_while_the_last_one_ends_by_itself_is_kept(stage, held_open):
    away = stage.orbit.fake / "logged-out"
    away.write_text("")
    stage.manage()
    stage.ask("start")
    reached(lambda: held_open.ending)
    away.unlink()
    stage.ask("stop")
    stage.ask("start")
    held_open.go = True
    stage.until("running", "waiting")
    assert stage.wanted().wanted and stage.wanted().reason == ""


def test_a_decision_given_while_it_stops_is_not_lost(stage, held_open, tmp_path):
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    moved = stage.orbit.shop.rename(tmp_path / "moved")
    stage.configure(stage.orbit.text().replace(str(stage.orbit.shop), str(moved)))
    stage.ask("stop")
    reached(lambda: held_open.ending)
    stage.ask("start", decided={"folder": "same"})
    held_open.go = True
    stage.until("running", "waiting")


def test_the_socket_goes_on_after_an_error(stage, monkeypatch):
    stage.manage()
    server = stage.managers[0][1]
    real, failed = server._socket, []

    class Failing:
        def accept(self):
            if len(failed) < 2:
                failed.append(1)
                raise OSError(24, "Too many open files")
            return real.accept()

        def __getattr__(self, name):
            return getattr(real, name)

    monkeypatch.setattr("orylunex.manager.server.time.sleep", lambda _: None)
    server._socket = Failing()
    for _ in range(3):
        assert stage.ask("state") == {"doing": "off"}
    assert len(failed) == 2


def test_a_token_ends_also_when_the_database_was_busy(stage, monkeypatch):
    manager = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    real, tried = stage.services.callers.end_orbit, []

    def busy(project):
        tried.append(project)
        if len(tried) == 1:
            raise sqlite3.OperationalError("database is locked")
        real(project)

    monkeypatch.setattr(stage.services.callers, "end_orbit", busy)
    stage.ask("stop")
    reached(lambda: len(tried) > 1 and not tokens(stage) and manager.state(stage.project.id)["doing"] == "off")


def test_nothing_begins_once_the_manager_ends(stage):
    manager = stage.manage()
    manager.close()
    with pytest.raises(ConflictError):
        manager.answer({"command": "start", "project": stage.project.id, "by": stage.admin})
    assert not stage.wanted()


def test_a_project_deleted_while_its_orbit_stops_is_not_started_again(stage, held_open):
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    stage.ask("stop")
    reached(lambda: held_open.ending)
    stage.services.projects.delete(stage.project.id)
    held_open.go = True
    states = []
    for state in stage.web.follow(stage.project.id):
        states.append(state["doing"] if state else None)
        if states[-1] == "off":
            break
    assert "restarting" not in states


def test_who_stopped_it_is_nobody_when_it_stopped_by_itself(stage):
    (stage.orbit.fake / "logged-out").write_text("")
    stage.manage()
    stage.ask("start")
    stage.until("off")
    last = stage.services.projects.history(stage.project.id)[0][0]
    assert (last.type, last.actor) == ("orbit_stopped", None)


def test_a_disk_that_hangs_holds_up_nobody_else(stage, monkeypatch):
    stage.manage()
    hang, real = [True], stage.services.orbit.ready

    def ready(*args, **more):
        reached(lambda: not hang[0])
        return real(*args, **more)

    monkeypatch.setattr(stage.services.orbit, "ready", ready)
    asked = threading.Thread(target=stage.ask, args=("start",))
    asked.start()
    time.sleep(0.2)
    began = time.monotonic()
    stage.ask("stop")
    stage.ask("state")
    assert time.monotonic() - began < 2
    hang[0] = False
    asked.join()


def test_a_file_in_the_home_folder_is_no_module(stage):
    (stage.home / "queue.py").write_text("raise SystemExit('not this one')\n")
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")


def test_what_it_started_just_before_a_crash_is_found_by_its_group(tmp_path):
    note = tmp_path / "note"
    code = (
        "import subprocess, sys; p = subprocess.Popen(['/bin/sleep', '60'], stdout=-3, stderr=-3);"
        f" open({str(note)!r}, 'w').write(str(p.pid))"
    )
    crashed = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
    reached(lambda: note.exists() and note.read_text())
    os.waitid(os.P_PID, crashed.pid, os.WEXITED | os.WNOWAIT) if hasattr(os, "waitid") else time.sleep(1)
    end_all(crashed.pid, "", {}, tmp_path)
    crashed.wait()
    reached(lambda: int(note.read_text()) not in processes())


def test_the_id_of_an_orbit_that_ended_is_its_own_until_all_is_cleaned(stage, monkeypatch, tmp_path):
    heard, seen = [], []
    child = Child({}, stage.orbit.env, Watch(), lambda _, said: heard.append(said))
    reached(lambda: None in heard)
    time.sleep(0.3)
    monkeypatch.setattr(
        "orylunex.manager.child.end_all", lambda *a: seen.append(child.process.returncode) or end_all(*a)
    )
    child.end(tmp_path)
    assert seen == [None] and child.process.returncode is not None


def test_the_place_of_a_crashed_orbit_is_free(stage):
    manager = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    os.kill(orbit_pid(stage), signal.SIGKILL)
    stage.until("restarting")
    assert manager._sharing._places == {}


def test_a_start_of_one_that_runs_changes_nothing(stage):
    manager = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    stage.ask("start", decided={"folder": "new"})
    keeper = manager._keepers[stage.project.id]
    reached(lambda: keeper._asked is None)
    assert (keeper._decided, stage.ask("state")["doing"] in ("running", "waiting")) == ({}, True)
