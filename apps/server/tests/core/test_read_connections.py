"""Reads in parallel: read-only connections for reads outside a
transaction, capped; the writer never waits for them (WAL)."""

import threading
import unicodedata
from typing import Any

import pytest

from orylunex import config
from orylunex.core.db import CACHE_KIB, Database

# Counts to a large number in SQLite: long enough to be stopped in the middle by the progress handler.
SLOW_READ = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 200000) SELECT COUNT(*) FROM c"


class StalledReads:
    """A progress handler that stops every statement run by a thread whose name starts with `reader` until
    `release` is set; `stalled` counts the threads stopped so far."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.stalled = threading.Semaphore(0)
        self._seen: set[int] = set()

    def __call__(self) -> int:
        me = threading.current_thread()
        if me.name.startswith("reader") and me.ident not in self._seen:
            self._seen.add(me.ident or 0)
            self.stalled.release()
            self.release.wait(10)
        return 0


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "o.db", read_connections=2)
    yield database
    database.close()


def start(name: str, call: Any) -> tuple[threading.Thread, dict[str, Any]]:
    result: dict[str, Any] = {}
    thread = threading.Thread(target=lambda: result.update(value=call()), name=name)
    thread.start()
    return thread, result


def add_project(db: Database, name: str) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES (?, 't', 't')", (name,))


def test_a_write_does_not_wait_for_a_slow_read(db):
    stalls = StalledReads()
    db.set_progress_handler(stalls, 1000)
    reader, read = start("reader-1", lambda: db.query(SLOW_READ)[0][0])
    try:
        assert stalls.stalled.acquire(timeout=10), "the read never started"
        writer, _ = start("writer", lambda: add_project(db, "Written meanwhile"))
        writer.join(5)
        assert not writer.is_alive(), "the write waited for the read"
    finally:
        stalls.release.set()
        reader.join(10)
    assert read["value"] == 200000
    assert db.query("SELECT name FROM projects")[0][0] == "Written meanwhile"


def test_reads_past_the_cap_wait_for_a_free_connection(db):
    stalls = StalledReads()
    db.set_progress_handler(stalls, 1000)
    first = [start(f"reader-{i}", lambda: db.query(SLOW_READ)[0][0]) for i in range(2)]
    try:
        for _ in first:
            assert stalls.stalled.acquire(timeout=10)
        third, result = start("third", lambda: db.query("SELECT 1")[0][0])
        third.join(0.3)
        assert third.is_alive(), "a third read ran although both read connections were busy"
    finally:
        stalls.release.set()
        for thread, _ in first:
            thread.join(10)
    third.join(10)
    assert result["value"] == 1
    assert all(r["value"] == 200000 for _, r in first)


def test_a_transaction_reads_its_own_writes_and_others_read_what_is_committed(db):
    seen_by_other: list[int] = []
    with db.transaction() as conn:
        conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('Mine', 't', 't')")
        assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 1  # on the writer's connection
        other = threading.Thread(target=lambda: seen_by_other.append(db.query("SELECT COUNT(*) FROM projects")[0][0]))
        other.start()
        other.join(5)
        assert not other.is_alive(), "a read outside the transaction waited for it"
    assert seen_by_other == [0]
    assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 1


def test_read_connections_are_read_only_and_use_the_app_functions(db):
    with pytest.raises(Exception, match="readonly"):
        db.query("INSERT INTO projects (name, created_at, updated_at) VALUES ('X', 't', 't')")
    decomposed = unicodedata.normalize("NFD", "ĐƯỜNG")
    row = db.query("SELECT search_key(?), name_key(?), casefold('Straße')", (decomposed, decomposed))[0][:]
    assert row == ("đường", "đường", "strasse")


def test_every_connection_has_the_same_cache(db):
    assert db.query("PRAGMA cache_size")[0][0] == -CACHE_KIB  # a read connection
    with db.transaction() as conn:
        assert conn.execute("PRAGMA cache_size").fetchone()[0] == -CACHE_KIB


def test_without_read_connections_reads_go_through_the_writer(tmp_path):
    db = Database(tmp_path / "o.db", read_connections=0)
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('P', 't', 't')")
        assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 1
        assert db._readers.empty()
    finally:
        db.close()


def projects(db: Database) -> int:
    return db.query("SELECT COUNT(*) FROM projects")[0][0]


def test_reads_of_a_snapshot_see_one_state_while_writes_go_on(db):
    add_project(db, "Before")
    with db.snapshot():
        assert projects(db) == 1
        writer, _ = start("writer", lambda: add_project(db, "Written meanwhile"))
        writer.join(10)
        assert not writer.is_alive(), "the write waited for the snapshot"
        assert projects(db) == 1
        with db.snapshot():  # nested: the same state
            assert projects(db) == 1
    assert projects(db) == 2
    assert db._readers.qsize() >= 1  # the connection went back to the pool


def test_without_read_connections_a_snapshot_holds_writes_back(tmp_path):
    db = Database(tmp_path / "o.db", read_connections=0)
    try:
        with db.snapshot():
            writer, _ = start("writer", lambda: add_project(db, "Written meanwhile"))
            writer.join(0.2)
            assert writer.is_alive()
            assert projects(db) == 0
        writer.join(10)
        assert projects(db) == 1
    finally:
        db.close()


@pytest.mark.parametrize("opened", ["served without read connections", "by another process", "by one that only reads"])
def test_a_snapshot_sees_one_state_whatever_another_process_writes(tmp_path, opened):
    """The web server and the agents' process share the file: the lock of one does not hold back the other."""
    path = tmp_path / "o.db"
    server = Database(path)
    add_project(server, "Before")
    if opened == "served without read connections":
        reading = Database(path, read_connections=0)
    else:
        reading = Database.open_existing(path, write=opened == "by another process")
    try:
        for expected in (1, 2):  # the second one starts from what is committed by then
            with reading.snapshot():
                assert projects(reading) == expected
                add_project(server, f"Written meanwhile {expected}")
                with reading.snapshot():
                    assert projects(reading) == expected
        assert projects(reading) == 3
    finally:
        reading.close()
        server.close()


def test_a_snapshot_inside_a_transaction_sees_its_writes(db):
    with db.transaction() as conn:
        conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('P', 't', 't')")
        with db.snapshot():
            assert projects(db) == 1


def test_a_snapshot_ends_its_read_transaction_when_it_raises(db):
    with pytest.raises(RuntimeError), db.snapshot():
        projects(db)
        raise RuntimeError
    add_project(db, "After")
    assert projects(db) == 1
    assert not any(conn.in_transaction for conn in list(db._readers.queue))


@pytest.mark.parametrize(("value", "expected"), [("", 2), ("0", 0), ("8", 8)])
def test_read_connections_setting(monkeypatch, value, expected):
    monkeypatch.setenv("ORYLUNEX_READ_CONNECTIONS", value)
    assert config.read_connections() == expected


@pytest.mark.parametrize("value", ["-1", "two", "33"])
def test_read_connections_setting_rejects_bad_values(monkeypatch, value):
    monkeypatch.setenv("ORYLUNEX_READ_CONNECTIONS", value)
    with pytest.raises(ValueError, match="ORYLUNEX_READ_CONNECTIONS"):
        config.read_connections()


def _held_by_another_thread(enter):
    """Runs `enter` (a context manager) in a thread, which holds it until `done` is set."""
    inside, done = threading.Event(), threading.Event()

    def hold() -> None:
        with enter():
            inside.set()
            done.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    assert inside.wait(10)
    return done, thread


@pytest.mark.parametrize("what", ["write", "read"])
def test_a_wait_for_the_writer_or_a_read_connection_ends_as_busy(tmp_path, what):
    """A slow write never leaves the other requests waiting without end: past `lock_wait` they fail as SQLite does
    when its lock stays held, so callers answer busy."""
    import sqlite3

    database = Database(tmp_path / "o.db", read_connections=1)
    database.lock_wait = 0.05
    done, thread = _held_by_another_thread(database.transaction if what == "write" else database.snapshot)
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            if what == "write":
                with database.transaction() as tx:
                    tx.execute("SELECT 1")
            else:
                database.query("SELECT 1")
        if what == "write":
            with database.try_write(wait_ms=50) as conn:  # bookkeeping gives up quietly
                assert conn is None
    finally:
        done.set()
        thread.join()
    with database.transaction() as tx:  # free again
        tx.execute("SELECT 1")
    database.close()
