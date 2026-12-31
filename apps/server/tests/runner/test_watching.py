"""A session is watched to its end: a full disk, or an error of the runner's own, leaves none that nobody reads."""

import errno
import json
import os
import sys
import threading
import time

import pytest

from orylunex.runner.session import Outcome, Run, read_line

KEY = '{"type": "system", "subtype": "init", "session_id": "t", "apiKeySource": "ANTHROPIC_API_KEY"}'
OK = '{"type": "result", "subtype": "success", "is_error": false, "result": "done", "usage": {"input_tokens": 7}}'


class FullDisk:
    """A log whose disk is full once it holds `room` lines."""

    def __init__(self, room):
        self.room, self.lines, self.tries = room, [], 0

    def open(self, *_args, **_kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def write(self, raw):
        self.tries += 1
        if len(self.lines) >= self.room:
            raise OSError(errno.ENOSPC, "No space left on device")
        self.lines.append(raw)
        return len(raw)


@pytest.fixture
def start(tmp_path):
    """Starts a session that prints these lines, then sleeps for `sleep` seconds."""
    runs = []

    def start(*lines, log=None, steps=None, sleep=0.0):
        code = f"import time\nfor line in {lines!r}:\n    print(line, flush=True)\ntime.sleep({sleep})"
        args = [sys.executable, "-c", code]
        lock = os.open(tmp_path / "lock", os.O_RDWR | os.O_CREAT)
        try:
            runs.append(Run(args, tmp_path, dict(os.environ), log or tmp_path / "log", lock, steps))
        finally:
            os.close(lock)
        return runs[-1]

    yield start
    for run in runs:
        run.stop("cut")
        run.end()


def wait_for_its_end(run, seconds=15):
    end = time.monotonic() + seconds
    while not run.over:
        assert time.monotonic() < end, "the session goes on, and nobody reads it"
        time.sleep(0.02)
    return run.end()


@pytest.mark.parametrize("room", [0, 1])
def test_a_full_disk_stops_the_log_and_not_the_reading(start, room):
    log = FullDisk(room)
    run = start("one", "two", OK, log=log)
    outcome = wait_for_its_end(run)
    assert (outcome.end, outcome.said, outcome.tokens) == ("ok", "done", 7)
    assert len(log.lines) == room and log.tries == room + 1  # a log with holes would mislead
    assert "No space left" in run.log_lost


def test_the_data_of_an_image_is_left_out_of_the_log(start, tmp_path):
    shown = '{"type":"image","source":{"type":"base64","data":"%s"}}'
    data = "aB3+" * 1_000 + "ab=="  # the lines are one argument of a command: Linux takes 128 KB
    inside = json.dumps(shown)
    run = start(shown % data, inside % data, "x" * 3000, OK)
    assert wait_for_its_end(run).end == "ok"
    kept = (tmp_path / "log").read_text().splitlines()
    assert kept == [shown % "(data left out)", inside % "(data left out)", "x" * 3000, OK]


def test_an_api_key_is_seen_without_a_log(start, tmp_path):
    outcome = wait_for_its_end(start(KEY, log=tmp_path / "no-such-folder" / "log", sleep=60))
    assert outcome.end == "key"


def test_what_a_key_ended_stays_so_and_nothing_a_program_printed_is_told():
    outcome = Outcome()
    assert read_line(KEY, outcome) and read_line(OK, outcome)
    assert (outcome.end, outcome.why) == ("key", "it uses an API key (ANTHROPIC_API_KEY)")
    other = Outcome()
    read_line(KEY.replace("ANTHROPIC_API_KEY", "sk-ant-0123"), other)
    assert (other.end, other.why) == ("key", "it uses an API key")


def test_a_session_that_can_no_longer_be_read_is_ended_as_an_error(start):
    class Broken:
        def read(self, _line):
            raise RuntimeError("what is this")

    run = start("one", steps=Broken(), sleep=60)
    outcome = wait_for_its_end(run)
    assert outcome.end == "error"
    assert outcome.said == "its output could no longer be read: RuntimeError: what is this"
    assert not run.log_lost


def test_it_is_an_error_even_when_its_time_was_up(start):
    """Its limit of time counts as a good end, but not for a session nobody watched."""
    met = threading.Event()

    class Broken:
        def read(self, _line):
            met.set()
            raise RuntimeError("what is this")

    run = start(OK, steps=Broken(), sleep=60)
    assert met.wait(15)  # stopped before it printed anything, it would only have met its limit
    run.stop("ok")
    assert wait_for_its_end(run).end == "error"


def test_a_team_without_room_for_its_logs_works_on_and_says_so(stage):
    s = stage({40: [1]})
    logs = s.store.folder / "logs"
    logs.chmod(0o500)
    try:
        s.until(lambda: not s.world.tasks)
        s.until(lambda: not s.runner.runs.live)
    finally:
        logs.chmod(0o700)
    assert not list(logs.iterdir())
    assert len([line for line in s.said if "dev: the log of this run" in line]) == 1
    assert s.state.tasks[1].log and all(e["end"] == "ok" and e["tokens"] for e in s.state.tasks[1].log)
