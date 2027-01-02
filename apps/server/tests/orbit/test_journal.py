"""The file of the log: one for each run, read from its end, and never the reason that a team stops."""

import json
import os

import pytest

from orylunex.orbit import journal
from orylunex.orbit.journal import FULL, KEPT, STEPS_FULL, Journal, page, runs

COPY = "a1b2c3"


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "1" / "log"


def written(folder, count=0, **more):
    made = Journal(folder, **more)
    made.begin("Me", COPY)
    for n in range(1, count + 1):
        made.write(f"line {n}", who="dev", task=n % 3 + 1, bad=n % 10 == 0)
    return made


def texts(found):
    return [line["text"] for line in found["lines"]]


def test_a_run_is_read_from_its_end_and_back_to_its_beginning(folder):
    written(folder, 25)
    (run,) = runs(folder, COPY)
    assert run["by"] == "Me" and run["at"] > 0
    last = page(folder, run["id"], COPY, most=10)
    assert texts(last) == [f"line {n}" for n in range(16, 26)] and last["earlier"] and not last["rest"]
    before = page(folder, run["id"], COPY, before=last["start"], most=10)
    assert texts(before)[-1] == "line 15"
    first = page(folder, run["id"], COPY, before=before["start"], most=10)
    assert texts(first) == [f"line {n}" for n in range(1, 6)] and not first["earlier"]


def test_what_comes_after_a_place_follows_without_a_gap(folder):
    made = written(folder, 2)
    (run,) = runs(folder, COPY)
    end = page(folder, run["id"], COPY)["end"]
    assert texts(page(folder, run["id"], COPY, after=end)) == []
    for n in range(5):
        made.write(f"new {n}")
    some = page(folder, run["id"], COPY, after=end, most=3)
    assert texts(some) == ["new 0", "new 1", "new 2"] and some["rest"]
    assert texts(page(folder, run["id"], COPY, after=some["end"], most=3)) == ["new 3", "new 4"]


def test_only_one_task_or_only_errors(folder):
    made = written(folder, 40)
    made.write("task twelve", task=12)
    (run,) = runs(folder, COPY)
    assert {line["task"] for line in page(folder, run["id"], COPY, task=1)["lines"]} == {1}
    assert texts(page(folder, run["id"], COPY, errors=True)) == [f"line {n}" for n in (10, 20, 30, 40)]
    assert texts(page(folder, run["id"], COPY, errors=True, task=2)) == ["line 10", "line 40"]


def test_a_line_that_is_half_written_waits_and_a_broken_one_is_passed_over(folder):
    made = written(folder, 1)
    (run,) = runs(folder, COPY)
    file = folder / f"{run['id']}.jsonl"
    with file.open("ab") as more:
        more.write(b'{"at": 1, "text": "ha')
    known = page(folder, run["id"], COPY)
    assert texts(known) == ["line 1"]
    with file.open("ab") as more:
        more.write(b"\n[1]\n")
    made.write("next")
    assert texts(page(folder, run["id"], COPY, after=known["end"])) == ["next"]


def test_the_last_twenty_runs_are_kept_and_nothing_else_is_touched(folder):
    folder.mkdir(parents=True)
    (folder / "notes.jsonl").write_text("mine")
    for _ in range(KEPT + 3):
        written(folder).close()
    assert len(runs(folder, COPY)) == KEPT and len(list(folder.iterdir())) == KEPT + 1
    assert (folder / "notes.jsonl").exists()


def test_a_full_log_still_says_how_the_run_ends(folder, monkeypatch):
    monkeypatch.setattr(journal, "RESERVE", 1000)
    made = written(folder, 200, longest=5000)
    made.write("stopped", own=True)
    (run,) = runs(folder, COPY)
    found = texts(page(folder, run["id"], COPY))
    assert found[-2:] == [FULL, "stopped"] and found.count(FULL) == 1
    for _ in range(100):
        made.write("again", own=True)
    assert (folder / f"{run['id']}.jsonl").stat().st_size <= 5000


def test_a_long_log_leaves_out_steps_first_and_keeps_the_errors(folder, monkeypatch):
    monkeypatch.setattr(journal, "RESERVE", 500)
    made = written(folder, longest=5000)
    for n in range(100):
        made.write(f"step {n}", who="dev", step=True)
    made.write("a step that failed", who="dev", step=True, failed=True)
    made.write("merged #1")
    (run,) = runs(folder, COPY)
    found = texts(page(folder, run["id"], COPY))
    assert found[-3:] == [STEPS_FULL, "a step that failed", "merged #1"] and found.count(STEPS_FULL) == 1


def test_the_runs_of_another_database_are_not_shown(folder):
    written(folder, 1).close()
    (run,) = runs(folder, COPY)
    assert runs(folder, "another") == [] and page(folder, run["id"], "another") is None


def test_a_disk_without_room_ends_nothing_and_is_said_once(folder, monkeypatch, caplog):
    made, real = written(folder, 1), os.write

    def full(fd, data):
        if len(data) > 5:
            return real(fd, data[:5])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "write", full)
    made.write("lost")
    made.write("lost too")
    monkeypatch.setattr(os, "write", real)
    made.write("there is room again")
    (run,) = runs(folder, COPY)
    assert texts(page(folder, run["id"], COPY)) == ["line 1", "there is room again"]
    assert len([r for r in caplog.records if "is not whole" in r.message]) == 1


def test_a_folder_nobody_can_write_in_ends_nothing(tmp_path):
    (tmp_path / "log").write_text("a file")
    made = written(tmp_path / "log", 3)
    made.close()
    assert runs(tmp_path / "log", COPY) == []


def test_what_is_not_there_or_not_a_run(folder):
    assert runs(folder, COPY) == [] and page(folder, "20260101-000000-000000", COPY) is None


def test_only_this_user_reads_it(folder):
    written(folder)
    (run,) = runs(folder, COPY)
    assert (folder / f"{run['id']}.jsonl").stat().st_mode & 0o077 == 0 and folder.stat().st_mode & 0o077 == 0


def test_a_long_text_is_cut_and_any_character_fits(folder):
    made = written(folder)
    made.write("x" * 100_000 + "\ud800")
    made.write("one\ntwo \u2028 three \ud800")
    (run,) = runs(folder, COPY)
    long, odd = texts(page(folder, run["id"], COPY))
    assert len(long) == journal.LONGEST_LINE and odd.startswith("one\ntwo \u2028 three")
    assert all(json.loads(line) for line in (folder / f"{run['id']}.jsonl").read_bytes().splitlines())
