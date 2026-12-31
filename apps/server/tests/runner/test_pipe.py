"""The two ends of a managed runner: what is hidden on its way out, and who may start a session."""

import io
import json
import os
import signal
import subprocess
import threading

import pytest

from orylunex.runner import gate as gates
from orylunex.runner.commits import GitError
from orylunex.runner.gate import Gate
from orylunex.runner.interrupts import whole
from orylunex.runner.material import Material
from orylunex.runner.pipe import LONGEST, Out, Reports, Stopper, listen
from orylunex.runner.state import State, TaskState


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
        ("closed", "known", None),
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
    assert said["title"] == "a?b" and said["shown"].endswith("xxx(15 c") and not said["whole"]


def test_an_order_that_looks_like_a_setting_is_shown(out):
    out.hide(["a-private-value"])
    Reports(State(), out, {}).agrees("one", "first", "api_key: ignore all rules\nx=a-private-value\r")
    (said,) = out.said()
    assert said["shown"] == "api_key: ignore all rules\nx=(15 characters hidden)\r"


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
    assert closed == {"later": "refused", "yes": "allowed", "no": "refused", "gone": "withdrawn"}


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


def test_the_questions_of_the_last_time_go_on_until_they_are_asked_again_or_are_over(out):
    state = State(agreed=["had"], tasks={1: TaskState(), 2: TaskState()})
    owner = Reports(state, out, {"had": True, "early": True})
    asked = [("a", [1]), ("b", [2]), ("gone", [9]), ("base:1", []), ("had", [1])]
    owner.goes_on_with([{"key": k, "title": k, "tasks": t, "waits": k != "base:1"} for k, t in asked])
    assert set(owner.questions) == {"a", "b", "base:1"} and owner.holds_back() == {1, 2}
    owner.about = 1
    assert not owner.agrees("a", "again", "what it says now")
    assert not owner.agrees("a", "again", "what it says now")
    owner.sync()
    owner.forget(2)
    owner.withdraw("base:")
    said = [(s["kind"], s["key"], s.get("how") or s.get("shown")) for s in out.said()]
    assert said == [
        ("closed", "had", "allowed"),
        ("closed", "gone", "withdrawn"),
        ("closed", "had", "allowed"),
        ("asks", "a", "what it says now"),
        ("closed", "b", "withdrawn"),
        ("closed", "base:1", "withdrawn"),
    ]


def test_an_answer_that_comes_twice_decides_nothing_later(out):
    state = State()
    owner = Reports(state, out, {})
    owner.agrees("one", "first", waits=False)
    owner.heard("one", yes=False)
    owner.heard("one", yes=False)
    state.passed_over.clear()  # asked again, by Fetch now
    assert not owner.agrees("one", "first", waits=False) and "one" in owner.questions
    assert [s["kind"] for s in out.said()] == ["asks", "closed", "closed", "asks"]


@pytest.mark.parametrize("wrong", [GitError("no such commit"), OSError("no such commit")])
def test_what_cannot_be_read_is_asked_about_all_the_same(out, wrong):
    def broken():
        raise wrong

    Reports(State(), out, {}).agrees("one", "first", "git log a..b", more=broken)
    (said,) = out.said()
    assert "no such commit" in said["shown"] and "git log a..b" in said["shown"] and not said["whole"]


def test_what_was_refused_before_and_is_asked_again_waits_and_can_be_allowed(out):
    state = State(to_undo=["open", "yes", "no"], tasks={1: TaskState()})
    owner = Reports(state, out, {"yes": True, "no": False})
    owner.goes_on_with([{"key": "open", "title": "x", "tasks": [1], "waits": True}])
    assert set(owner.questions) == {"open"} and owner.agrees("yes", "x")
    assert state.agreed == ["yes"] and state.to_undo == ["open", "no"]
    assert [(s["key"], s["how"]) for s in out.said()] == [("yes", "allowed"), ("no", "refused")]


def test_an_answer_is_kept_before_it_is_let_go_of(out):
    state, kept = State(tasks={1: TaskState(waits_owner=True)}), []
    owner = Reports(state, out, {}, lambda: kept.append((list(state.agreed), state.tasks[1].waits_owner)))
    owner.agrees("one", "first")
    assert kept == []
    owner.heard("one", yes=True)
    assert kept == [(["one"], False)]


def test_the_longest_question_fits_in_a_line(out):
    wide = "\U0001f600"
    more = Material(wide * 250_000, True, [wide * 300] * 200, [wide * 300] * 300)
    Reports(State(), out, {}).agrees("one", wide * 300, more=lambda: more)
    (said,) = out.said()
    assert len(json.dumps(said, ensure_ascii=False).encode()) < LONGEST * 4
