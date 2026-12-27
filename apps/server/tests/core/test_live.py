"""The stream of changes: who is rung and when, whom it serves, and that it does not keep the server from stopping."""

import http.client
import logging
import socket
import sqlite3
import threading
import time

import anyio
import pytest
from signing import KEY_HEADER, make_app, signed_in

from orylunex.agents import proposal_executor
from orylunex.core import live as module
from orylunex.core import serving
from orylunex.core.db import Database
from orylunex.core.live import RING, Live, TooManyStreamsError
from orylunex.proposals.models import Basis
from orylunex.services import build_services


@pytest.fixture
def path(tmp_path):
    return tmp_path / "orylunex.db"


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(module, "EVERY", 0.02)
    monkeypatch.setattr(module, "HEARTBEAT", 0.2)


def write(db):
    with db.transaction() as conn:
        conn.execute("UPDATE projects SET name = name || '.'")
        conn.execute("CREATE TABLE IF NOT EXISTS written (n INTEGER)")
        conn.execute("INSERT INTO written VALUES (1)")


def follow(path, talk):
    """Runs `talk(live)` beside the watcher."""

    async def main():
        live = Live(path)
        with anyio.fail_after(10):
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(live.run)
                await talk(live)
                tasks.cancel_scope.cancel()
        live.close()

    anyio.run(main)


def test_a_stream_rings_at_once_then_after_a_write_and_says_it_is_there_meanwhile(path, fast):
    db = Database(path)

    async def talk(live):
        stream = live.open(lambda: True)
        assert await anext(stream) == RING
        while await anext(stream) == RING:  # the watcher's first look rings too
            pass
        write(db)
        assert await anext(stream) == RING
        assert await anext(stream) == ": still here\n\n"

    follow(path, talk)
    db.close()


def test_a_proposal_that_is_shown_rings_nobody(path):
    """Each page rung asks for it again: they would go round for ever."""
    db = Database(path)
    try:
        files = path.with_name("files")
        app = build_services(db, files, executor=proposal_executor(db, files))
        project = app.projects.add("Work", code="WK")
        pm = app.actors.add_agent("pm", {project.id: "pm"}).actor
        call = {"project": "WK", "tasks": [{"title": "Beta", "type": "milestone", "due": "2026-12-21"}]}
        held, _ = app.proposals.propose(project.id, pm.id, "create_tasks", call, "Agreed", Basis())
        with sqlite3.connect(path) as other:
            before = other.execute("PRAGMA data_version").fetchone()
            shown = app.proposals.show(held.id)[1]
            assert [c["title"] for c in shown.changes] == ["Beta"]
            assert other.execute("PRAGMA data_version").fetchone() == before
    finally:
        db.close()


def test_a_stream_ends_when_its_session_does(path, fast):
    db = Database(path)
    holds = [True]

    async def talk(live):
        stream = live.open(lambda: holds[0])
        assert await anext(stream) == RING
        holds[0] = False
        write(db)
        assert RING not in [line async for line in stream]

    follow(path, talk)
    db.close()


def test_so_many_streams_and_none_once_the_server_stops(path, fast, monkeypatch):
    Database(path).close()
    monkeypatch.setattr(module, "MAX_STREAMS", 1)

    async def talk(live):
        first = live.open(lambda: True)
        await anext(first)
        with pytest.raises(TooManyStreamsError):
            live.open(lambda: True)
        await first.aclose()
        second = live.open(lambda: True)
        await anext(second)
        live.end_all()
        assert [line async for line in second if line != RING] == []
        with pytest.raises(TooManyStreamsError):
            live.open(lambda: True)

    follow(path, talk)


def test_the_route_needs_a_session_and_refuses_when_full(path, static_dir, monkeypatch):
    monkeypatch.setattr(module, "MAX_STREAMS", 0)
    with signed_in(make_app(path, static_dir=static_dir)) as client:
        full = client.get("/api/changes")
        assert (full.status_code, full.headers["retry-after"]) == (503, "60")
        assert client.get("/api/changes?x=1").status_code == 422
        del client.headers[KEY_HEADER]
        assert client.get("/api/changes").status_code == 401


def test_a_page_is_rung_through_the_whole_app_and_the_server_still_stops(path, static_dir, monkeypatch, caplog):
    """Under uvicorn, through every middleware: a write rings, signing out ends the stream, and a server told to stop
    does not wait for a stream that is open. None is logged as a slow request."""
    monkeypatch.setattr(module, "EVERY", 0.05)
    monkeypatch.setenv("ORYLUNEX_SLOW_REQUEST_MS", "0")
    caplog.set_level(logging.WARNING, logger="orylunex.slow")
    app = make_app(path, static_dir=static_dir)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with signed_in(app) as client:
        session = {
            KEY_HEADER: client.headers[KEY_HEADER],
            "Cookie": "; ".join(f"{k}={v}" for k, v in client.cookies.items()),
        }

    server = serving.Server(serving.uvicorn.Config(make_app(path, static_dir=static_dir), port=port, log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()

    def send(method, target, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {**session, "X-Requested-With": "test", "Accept-Encoding": "gzip", "Content-Type": "application/json"}
        connection.request(method, target, body, headers)
        return connection.getresponse()

    def next_ring(stream):
        while (line := stream.readline()) and line != b"event: changed\n":
            pass
        return line

    try:
        until = time.monotonic() + 10
        while not server.started and time.monotonic() < until:
            time.sleep(0.02)
        stream = send("GET", "/api/changes")
        assert (stream.status, stream.headers["content-type"]) == (200, "text/event-stream; charset=utf-8")
        assert stream.headers["content-encoding"] is None
        assert next_ring(stream)
        time.sleep(0.3)  # past the watcher's first look
        assert send("POST", "/api/tasks", '{"title": "New"}').status == 201
        assert next_ring(stream)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    assert not thread.is_alive()
    assert not [r for r in caplog.records if "/api/changes" in r.getMessage()]


def test_a_write_tells_the_newest_event_and_a_read_or_a_refusal_does_not(client):
    task = client.post("/api/tasks", json={"title": "One"})
    newest = client.get("/api/activity/latest")
    assert task.headers["x-orylunex-event"] == str(newest.json()["id"])
    refused = client.post("/api/tasks", json={"title": ""})
    assert refused.status_code == 422
    assert not any("x-orylunex-event" in r.headers for r in (newest, refused))
