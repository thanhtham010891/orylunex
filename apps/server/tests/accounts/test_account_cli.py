"""`orylunex account`: the admin's setup, and the way back from a lost password or admin."""

import getpass
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient
from signing import KEY_HEADER, SCRIPT_HEADERS, make_app, sign_in

from orylunex.accounts import models
from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.core.migrations import MIGRATIONS, SCHEMA_VERSION
from orylunex.core.sqlfuncs import add_functions
from orylunex.services import build_services

PHRASE = "correct horse battery"
SHORT, NAMESAKE = "short", "Alice-the-Admin"
AT = "'2026-01-01T00:00:00+00:00'"
NEW = "another long phrase"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "org.db"


@pytest.fixture
def account(path, capsys, monkeypatch):
    """Runs `orylunex account ...`, the password given on standard input: its code, output and errors."""

    def run(*options, password=None):
        if password is not None:
            monkeypatch.setattr("sys.stdin", io.StringIO(f"{password}\n"))
            options = (*options, "--password-stdin")
        code = main(["--db", str(path), "account", *options])
        shown = capsys.readouterr()
        return code, shown.out, shown.err

    return run


@pytest.fixture
def server(path, static_dir, tmp_path):
    """The app, running on the database before any setup."""
    app = make_app(path, static_dir=static_dir, files_dir=tmp_path / "files")
    with TestClient(app, headers=SCRIPT_HEADERS) as client:
        yield client


def test_a_running_server_lets_the_admin_in_once_set_up(server, account):
    """No restart."""
    assert server.get("/api/tasks").json()["code"] == "setup_required"
    assert account("setup", "--name", "alice", password=PHRASE) == (
        0,
        "Sign in as alice at http://127.0.0.1:8764, or at the address you chose for orylunex serve\n",
        "",
    )
    assert server.get("/api/tasks").json()["code"] == "signed_out"
    assert sign_in(server, "alice")["person"] == {"id": 1, "name": "alice", "access": "admin", "version": 2}
    code, _, err = account("setup", password=PHRASE)
    assert (code, err) == (
        1,
        "Error: Orylunex has an admin already. To set a new password: orylunex account password NAME\n",
    )


def test_setup_asks_for_the_name_and_twice_for_the_password(server, account, monkeypatch):
    asked = []
    typed = iter([PHRASE, "a slip of the hand", PHRASE, PHRASE])
    monkeypatch.setattr(getpass, "getpass", lambda prompt: asked.append(prompt) or next(typed))
    monkeypatch.setattr("builtins.input", lambda prompt: asked.append(prompt) or "alice")
    code, _, err = account("setup")
    assert (code, err) == (1, "Error: The two passwords are not the same\n")
    assert account("setup")[0] == 0
    assert asked == ["Name [Me]: ", "Password: ", "The same password again: "] * 2
    sign_in(server, "alice")


def test_a_password_that_breaks_a_rule_sets_nothing_up(server, account):
    assert account("setup", password=SHORT)[2] == f"Error: {models.PASSWORD_LENGTH_RULE}\n"
    refused = account("setup", "--name", "alice-the-admin", password=NAMESAKE)
    assert refused[2] == f"Error: {models.SAME_AS_NAME_RULE}\n"
    assert server.get("/api/tasks").json()["code"] == "setup_required"


def test_a_new_password_ends_the_person_s_sessions(server, account, path):
    account("setup", password=PHRASE)
    sign_in(server)
    server.post("/api/agents", json={"name": "dev-bot", "projects": []})
    assert account("password", "dev-bot", password=NEW) == (1, "", "Error: No person is named dev-bot\n")
    assert server.get("/api/session").status_code == 200
    assert account("password", "ME", password=NEW)[:2] == (0, "New password for Me: their sessions have ended.\n")
    assert server.get("/api/session").status_code == 401
    del server.headers[KEY_HEADER]
    sign_in(server, password=NEW)


def test_admin_brings_an_admin_back(server, account, path):
    """A disabled person, or a member."""
    account("setup", password=PHRASE)
    db = sqlite3.connect(path)
    db.execute("UPDATE actors SET access = 'member', disabled_at = '2026-01-01T00:00:00+00:00' WHERE id = 1")
    db.commit()
    db.close()
    assert account("admin", "me") == (0, "Me is an active admin.\n", "")
    assert sign_in(server)["person"]["access"] == "admin"
    assert account("admin", "nobody") == (1, "", "Error: No person is named nobody\n")


def test_a_database_not_served_yet_is_refused_and_left_alone(account, path):
    """Missing, or of the previous schema: only `serve` makes or upgrades one."""
    code, _, err = account("setup", password=PHRASE)
    assert code == 1
    assert "serve" in err
    assert not path.exists()
    old = sqlite3.connect(path)
    add_functions(old)
    for script in MIGRATIONS[:16]:
        old.executescript(script)
    old.execute("PRAGMA user_version = 16")
    old.close()
    before = path.read_bytes()
    code, _, err = account("setup", password=PHRASE)
    assert code == 1
    assert "serve" in err
    assert path.read_bytes() == before


def test_an_upgraded_database_keeps_everything_and_its_person(account, path, tmp_path):
    """Migration 17, then the setup, on a database of version 16 with a task, a question and an event."""
    old = sqlite3.connect(path)
    add_functions(old)
    for script in MIGRATIONS[:16]:
        old.executescript(script)
    old.executescript(
        f"INSERT INTO contents (id, kind, title, created_at) VALUES ('c1', 'task', 'Build', {AT});"
        "INSERT INTO tasks (type, content_id, assignee_id, created_at, updated_at)"
        f" VALUES ('normal', 'c1', 1, {AT}, {AT});"
        f"INSERT INTO events (task_id, type, changes, created_at) VALUES (1, 'created', '{{}}', {AT});"
        f"INSERT INTO questions (task_id, question, asked_at) VALUES (1, 'Which?', {AT});"
        f"INSERT INTO actors (name, kind, created_at, public_id) VALUES ('bot', 'agent', {AT}, 'act_00000001');"
        "PRAGMA user_version = 16;"
    )
    old.close()
    db = Database(path)
    db.migrate()
    db.close()
    assert account("setup", "--name", "alice", password=PHRASE)[0] == 0
    db = Database(path)
    try:
        assert db.version == SCHEMA_VERSION
        services = build_services(db, tmp_path / "files")
        assert services.tasks.get(1).assignee_id == 1
        assert [q.question for q in services.questions.waiting(10)] == ["Which?"]
        events, _ = services.task_queries.history(1)
        assert [(e.type, e.actor["name"]) for e in events] == [("created", "alice")]
        access = [tuple(r) for r in db.query("SELECT id, name, access FROM actors ORDER BY id")]
        assert access == [(1, "alice", "admin"), (2, "bot", None)]
    finally:
        db.close()
