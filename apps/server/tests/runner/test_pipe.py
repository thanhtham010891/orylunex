"""The two ends of a managed runner: what is hidden on its way out, and who may start a session."""

import io
import json
import os
import signal
import subprocess
import threading

import pytest

from orylunex.runner import gate as gates
from orylunex.runner.gate import Gate
from orylunex.runner.interrupts import whole
from orylunex.runner.pipe import Out, Reports, Stopper, listen
from orylunex.runner.state import State


@pytest.fixture
def out():
    read, write = os.pipe()
    made = Out(write)

    def said():
        threading.Thread(target=lambda: (made.close(), os.close(write)), daemon=True).start()
        with os.fdopen(read, "rb") as lines:
            return [json.loads(line) for line in lines]

    made.said = said
    return made


def test_tokens_and_values_are_hidden_wherever_they_are(out):
    out.hide(["a-private-value", "a-private-value-longer", "yes"])
    out.send("x", text="oryl_abc and a-private-value-longer, yes", about={"files": ["a-private-value"], "key": "yes"})
    (said,) = out.said()
    assert said["text"] == "(8 characters hidden) and (22 characters hidden), yes"
    assert said["about"] == {"files": ["(15 characters hidden)"], "key": "yes"}


def test_a_pipe_that_nobody_reads_holds_nothing_up(out):
    for _ in range(300):
        out.send("said", text="x" * 1000)
    out.close(0.1)


def test_a_question_is_said_once_and_when_it_is_over(out):
    owner = Reports(State(), out, {"known": False})
    assert not owner.agrees("one", "first", "x" * 300_000)
    assert not owner.agrees("one", "first")
    owner.about = 7
    assert not owner.agrees("one", "first")
    owner.sync()
    assert not owner.agrees("known", "second", waits=False)  # refused while it was off
    owner.decide("one", yes=True)
    said = out.said()
    assert [(s["kind"], s["key"], s.get("tasks")) for s in said] == [
        ("asks", "one", []),
        ("asks", "one", [7]),
        ("closed", "one", None),
    ]
    assert not said[0]["whole"] and len(said[0]["shown"]) == 200_000
    assert owner.agrees("one", "first")


def test_a_newer_commit_of_the_base_branch_takes_the_place_of_the_question(out):
    owner = Reports(State(), out, {})
    owner.agrees("base:1", "one", waits=False)
    owner.withdraw("base:", "base:2")
    owner.agrees("base:2", "two", waits=False)
    assert [(s["kind"], s["key"]) for s in out.said()] == [("asks", "base:1"), ("closed", "base:1"), ("asks", "base:2")]


@pytest.fixture
def gate():
    asked, back = [], []
    made = Gate(asked.append, lambda: back.append(1))
    made.asked, made.back = asked, back
    return made


def test_a_place_is_asked_for_once_and_taken_once(gate):
    assert not gate.take() and not gate.take() and gate.asked == [1]
    gate.answered(1, yes=True)
    assert gate.take() and not gate.take() and gate.asked == [1, 2]
    gate.answered(2, yes=False, why="full")
    assert gate.why == "full" and not gate.take() and gate.asked == [1, 2, 3]


def test_a_place_that_comes_too_late_or_is_not_used_goes_back(gate, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(gates.time, "monotonic", lambda: now[0])
    gate.take()
    now[0] = 6
    gate.take()
    gate.answered(1, yes=True)
    assert gate.back == [1] and gate.asked == [1, 2]
    gate.answered(2, yes=True)
    gate.after_a_round()
    assert gate.back == [1]
    gate.after_a_round()
    assert gate.back == [1, 1] and not gate.take()


def test_what_is_shown_is_hidden_before_it_is_cut_and_drives_no_terminal(out):
    out.hide(["a-private-value"])
    owner = Reports(State(), out, {})
    owner.agrees("one", "a\u202eb", "x" * (200_000 - 5) + "a-private-value")
    (said,) = out.said()
    assert said["title"] == "a?b" and said["shown"].endswith("xxx(15 c")


def test_an_answer_says_how_and_one_that_comes_early_is_kept(out):
    owner = Reports(State(), out, {})
    owner.heard("later", yes=False)
    assert not owner.agrees("later", "first", waits=False)
    for key in ("yes", "no", "gone"):
        owner.agrees(key, key, waits=False)
    owner.heard("yes", yes=True)
    owner.heard("no", yes=False)
    owner.withdraw("gone", "")
    owner.sync()
    closed = {s["key"]: s["how"] for s in out.said() if s["kind"] == "closed"}
    assert closed == {"yes": "allowed", "no": "refused", "gone": "withdrawn"}


def test_what_is_whole_is_known_before_it_is_interrupted():
    signal.signal(signal.SIGINT, signal.default_int_handler)
    begun = []
    with pytest.raises(KeyboardInterrupt), whole():
        os.kill(os.getpid(), signal.SIGINT)
        begun.append(subprocess.Popen(["/bin/sleep", "0"]))
    assert begun[0].wait(5) == 0
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_a_stop_that_comes_while_it_ends_by_itself_cuts_nothing():
    stopper = Stopper()
    stopper.stopping()
    stopper.asked.set()
    stopper.look()


def test_a_line_that_is_not_as_it_should_be_ends_nothing():
    heard, stopper, over = [], Stopper(), threading.Event()
    stopper.stopping()
    stopper.ask = over.set

    def take(said):
        heard.append(said["kind"])
        if said["kind"] == "bad":
            raise ValueError

    listen(io.BytesIO(b'{"kind": "bad"}\nnothing\n[1]\n{"kind": "good"}\n'), take, stopper)
    assert over.wait(5) and heard == ["bad", "good"]
