"""When each agent was seen: the three states, and notes written
at most once a minute while the state holds, never failing or slowing a call."""

import sqlite3
import time
from datetime import UTC, datetime, timedelta

import pytest

from orylunex.assistant.presence import PresenceNotes
from orylunex.core.db import Database
from orylunex.team.models import Presence
from orylunex.team.queries import presence_state

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def minutes(n):
    return NOW - timedelta(minutes=n)


@pytest.mark.parametrize(
    ("row", "state"),
    [
        (None, "not_seen"),
        (Presence(1, minutes(1)), "not_seen"),
        (Presence(1, minutes(1), asked_at=minutes(15)), "waiting"),
        (Presence(1, minutes(1), asked_at=minutes(16)), "not_seen"),
        # A tool called within 15 minutes, by an agent no runner asked for since.
        (Presence(1, minutes(1), tool_at=minutes(15)), "working"),
        (Presence(1, minutes(1), tool_at=minutes(16)), "not_seen"),
        (Presence(1, minutes(1), asked_at=minutes(20), tool_at=minutes(2)), "working"),
        (Presence(1, minutes(1), asked_at=minutes(5), tool_at=minutes(6)), "waiting"),
    ],
)
def test_the_three_states(row, state):
    assert presence_state(row, NOW) == state


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


class Session:
    """What a note reads of an agent's session."""

    def __init__(self, db, actor_id):
        self.database = db

        class Agent:
            id = actor_id

        class Membership:
            agent = Agent

        self.membership = Membership


@pytest.fixture
def noted(tmp_path):
    """An agent, its session over a database file, and the notes of a process with a fake clock."""
    db = Database(tmp_path / "org.db")
    with db.transaction() as tx:
        tx.execute("INSERT INTO actors (name, kind, created_at) VALUES ('dev', 'agent', '2026-01-01')")
    clock = Clock()
    notes = PresenceNotes(clock)
    yield notes, Session(db, 2), clock, db
    db.close()


def written(db):
    rows = db.query("SELECT called_at, asked_at, tool_at FROM agent_presence")
    return tuple(rows[0]) if rows else None


def test_a_note_is_written_once_a_minute_while_the_state_holds(noted):
    notes, session, clock, db = noted
    notes.note(session, asked=True)
    first = written(db)
    assert first == (NOW.isoformat(), NOW.isoformat(), None)
    clock.now += timedelta(seconds=59)
    notes.note(session, asked=True)
    assert written(db) == first
    clock.now += timedelta(seconds=1)
    notes.note(session)
    assert written(db)[0] == clock.now.isoformat()


def test_a_change_of_state_is_written_at_once(noted):
    notes, session, clock, db = noted
    notes.note(session, asked=True)
    clock.now += timedelta(seconds=5)
    notes.note(session, tool=True)
    assert written(db)[2] == clock.now.isoformat()


def test_a_new_process_keeps_what_an_earlier_one_wrote(noted):
    notes, session, clock, db = noted
    notes.note(session, asked=True)
    clock.now += timedelta(minutes=2)
    PresenceNotes(clock).note(session, tool=True)
    assert written(db)[1] == NOW.isoformat()


def test_a_held_lock_never_fails_nor_slows_a_note_and_is_tried_again_after_30_seconds(noted):
    notes, session, clock, db = noted
    holder = sqlite3.connect(db._path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        notes.safe_note(session, asked=True)
        assert time.monotonic() - started < 1.0
        clock.now += timedelta(seconds=29)
        started = time.monotonic()
        notes.safe_note(session, asked=True)
        assert time.monotonic() - started < 0.1  # quiet: not even tried
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert written(db) is None
    clock.now += timedelta(seconds=1)
    notes.safe_note(session, asked=True)
    assert written(db)[0] == clock.now.isoformat()


def test_a_read_only_database_is_never_written(noted):
    notes, _session, _, db = noted
    read_only = Database.open_existing(db._path, write=False)
    try:
        notes.note(Session(read_only, 2), asked=True)
    finally:
        read_only.close()
    assert written(db) is None


def test_a_note_that_fails_otherwise_is_logged_by_its_type(noted, caplog):
    notes, _, _, _ = noted

    class Broken:
        @property
        def membership(self):
            raise KeyError("secret")

    notes.safe_note(Broken(), asked=True)
    assert "KeyError" in caplog.text and "secret" not in caplog.text
