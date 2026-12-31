"""Everything an orbit started is ended, whatever it did to be missed."""

import os
import subprocess
import sys
import time

import pytest

from orylunex.manager import watch as watching
from orylunex.manager.watch import Watch, end_all
from orylunex.runner.processes import _ps, processes, started_at, states

TREE = """
import os, subprocess, sys, time
kind, note = sys.argv[1:]
def write(pid):
    with open(note, "a") as f: f.write(f"{pid}\\n")
if kind == "orphan":  # leaves its group, and loses its parent
    code = "import subprocess as s; print(s.Popen(['sleep', '60'], start_new_session=True, stdout=-3, stderr=-3).pid)"
    write(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip())
elif kind == "group":
    write(subprocess.Popen(["sleep", "60"], start_new_session=True).pid)
elif kind == "busy":  # a session that starts a command every 20 ms
    code = "import subprocess, time\\nwhile True: subprocess.Popen(['sleep', '61.25']); time.sleep(.02)"
    write(subprocess.Popen([sys.executable, "-c", code], start_new_session=True).pid)
time.sleep(60)
"""


@pytest.fixture
def orbit(tmp_path):
    made, program = [], tmp_path / "tree.py"
    program.write_text(TREE)

    def start(kind):
        note = tmp_path / "note"
        made.append(subprocess.Popen([sys.executable, str(program), kind, str(note)], start_new_session=True))
        until(lambda: note.exists() and note.read_text().strip())
        return made[-1], int(note.read_text())

    yield start
    for each in made:
        each.kill()
        each.wait()


def until(true, seconds=10):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end
        time.sleep(0.02)


def lives(pid):
    return pid in processes() and states([pid]).get(pid) != "Z"


@pytest.mark.parametrize("kind", ["orphan", "group", "busy"])
def test_nothing_is_left(orbit, tmp_path, kind):
    process, child = orbit(kind)
    if kind == "orphan":  # as it was seen while its parent lived
        known = {child: started_at(child)}
    else:
        watch = Watch()
        watch.add(process.pid)
        until(lambda: child in watch._known[process.pid])
        known = watch.remove(process.pid)
    left = end_all(process.pid, "", known, tmp_path)
    assert left.sure and left.pids == ()
    process.wait()
    assert not lives(child)
    if kind == "busy":
        assert "sleep 61.25" not in _ps("-axo", "command=")


def test_a_session_younger_than_the_last_look_is_known_by_its_lock(orbit, tmp_path):
    process, child = orbit("orphan")
    locks = tmp_path / "locks"
    locks.mkdir()
    (locks / "task-1.lock").write_text(f"{child} {started_at(child)}\n")
    (locks / "task-2.lock").write_text(f"{os.getpid()} Thu Jan  1 00:00:00 1970")  # an id that is another's now
    (locks / "task-3.lock").write_text("")
    assert end_all(process.pid, "", {}, locks).pids == ()
    assert not lives(child)


def test_one_that_is_no_child_is_ended_by_when_it_began(orbit, tmp_path):
    process, child = orbit("group")
    end_all(process.pid, "Thu Jan  1 00:00:00 1970", {}, tmp_path)
    assert lives(process.pid)
    end_all(process.pid, started_at(process.pid), {}, tmp_path)
    assert process.wait(5) == -9
    assert not lives(child)


def test_without_ps_what_is_known_is_ended_and_nobody_says_it_is_all(orbit, tmp_path, monkeypatch):
    process, _ = orbit("group")
    monkeypatch.setattr(watching, "processes", dict)
    left = end_all(process.pid, "", {}, tmp_path)
    assert not left.sure and process.wait(5) == -9


def test_a_look_that_fails_forgets_nothing(orbit):
    seen = []

    def look():
        seen.append(1)
        return processes() if len(seen) == 1 else {}

    process, child = orbit("group")
    watch = Watch(look)
    watch.add(process.pid)
    until(lambda: len(seen) > 2)
    assert child in watch.remove(process.pid) and watch.remove(process.pid) == {}
    os.kill(child, 9)
