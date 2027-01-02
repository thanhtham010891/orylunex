import json
import os
import re
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from orylunex.assistant.errors import ToolError
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.assistant.policy import SharedPolicy
from orylunex.cli import agent_features
from orylunex.core.db import Database, IncompatibleDatabaseError
from orylunex.core.migrations import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION
from orylunex.core.sqlfuncs import add_functions
from orylunex.services import build_services


def test_new_database_is_at_latest_version(db):
    assert db.version == SCHEMA_VERSION


def test_migrate_is_idempotent(db):
    db.migrate()
    assert db.version == SCHEMA_VERSION


def _file_with(path, script: str) -> bytes:
    conn = sqlite3.connect(path)
    conn.executescript(script)
    conn.commit()
    conn.close()
    return path.read_bytes()


@pytest.mark.parametrize(
    "script",
    [
        # A file of an earlier development version: tables and a schema version, no application id.
        "CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT); INSERT INTO tasks VALUES (1, 'Old');"
        " PRAGMA user_version = 6;",
        # Another program's database.
        "CREATE TABLE notes (id INTEGER PRIMARY KEY);",
        # A file of the schema line before the checklist became task lists (schema versions 1 to 13).
        "PRAGMA application_id = 1330796876; CREATE TABLE tasks (id INTEGER PRIMARY KEY); PRAGMA user_version = 13;",
        # A newer schema of this application.
        f"PRAGMA application_id = {APPLICATION_ID}; PRAGMA user_version = {SCHEMA_VERSION + 1};",
    ],
)
def test_incompatible_file_is_refused_and_left_unchanged(tmp_path, script):
    path = tmp_path / "data.db"
    before = _file_with(path, script)

    with pytest.raises(IncompatibleDatabaseError):
        Database(path)

    assert path.read_bytes() == before


def test_empty_file_gets_the_schema(tmp_path):
    path = tmp_path / "empty.db"
    path.touch()
    db = Database(path)
    try:
        assert db.version == SCHEMA_VERSION
    finally:
        db.close()


def test_reopening_a_database_keeps_its_data(tmp_path):
    path = tmp_path / "data.db"
    db = Database(path)
    db.query("INSERT INTO projects (name, created_at, updated_at) VALUES ('Kept', '2026-01-01', '2026-01-01')")
    db.close()

    db = Database(path)
    try:
        assert [r[0] for r in db.query("SELECT name FROM projects")] == ["Kept"]
    finally:
        db.close()


def test_foreign_keys_are_enforced(db):
    rows = db.query("PRAGMA foreign_keys")
    assert rows[0][0] == 1


def test_transaction_rolls_back_on_error(db):
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('X', '2026-01-01', '2026-01-01')")
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 0


def test_nested_transaction_rolls_back_only_inner_block(db):
    insert = "INSERT INTO projects (name, created_at, updated_at) VALUES (?, '2026-01-01', '2026-01-01')"
    with db.transaction() as conn:
        conn.execute(insert, ("Outer",))
        try:
            with db.transaction() as inner:
                inner.execute(insert, ("Inner",))
                raise RuntimeError("boom")
        except RuntimeError:
            pass
    assert [r[0] for r in db.query("SELECT name FROM projects")] == ["Outer"]


def test_inner_transaction_is_undone_when_outer_fails(db):
    insert = "INSERT INTO projects (name, created_at, updated_at) VALUES (?, '2026-01-01', '2026-01-01')"
    try:
        with db.transaction() as conn:
            with db.transaction() as inner:
                inner.execute(insert, ("Inner",))
            conn.execute(insert, ("Outer",))
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 0
    with db.transaction() as conn:  # the connection is usable again
        conn.execute(insert, ("After",))
    assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 1


def _tasks(db, *rows: str) -> None:
    """A project with the four default statuses, a content row, and the given task rows (SQL values)."""
    with db.transaction() as tx:
        tx.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (1, 'Work', 't', 't')")
        tx.execute(
            "INSERT INTO project_statuses (id, project_id, name, color, category, position) VALUES"
            " (1, 1, 'To do', 'slate', 'open', 0), (2, 1, 'Doing', 'blue', 'in_progress', 0),"
            " (3, 1, 'On hold', 'amber', 'pending', 0), (4, 1, 'Done', 'green', 'done', 0)"
        )
        tx.execute("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', 't')")
        tx.execute(
            "INSERT INTO tasks (id, type, project_id, status_id, content_id, status, completed_at, due, created_at,"
            " updated_at) VALUES " + ", ".join(rows)
        )


def test_task_ids_are_never_given_out_again_and_references_cascade(db):
    _tasks(
        db,
        "(1, 'normal', NULL, NULL, 'c', 'open', NULL, NULL, 't', 't')",
        "(2, 'normal', NULL, NULL, 'c', 'done', 't', NULL, 't', 't')",
        "(3, 'normal', NULL, NULL, 'c', 'open', NULL, NULL, 't', 't')",
    )
    with db.transaction() as tx:
        tx.execute("INSERT INTO task_dependencies VALUES (1, 2, 't')")
        tx.execute("DELETE FROM tasks WHERE id = 3")
        new_id = tx.execute(
            "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', 't', 't')"
        ).lastrowid
    assert new_id == 4
    with db.transaction() as tx:
        tx.execute("DELETE FROM tasks WHERE id = 1")
    assert db.query("SELECT COUNT(*) FROM task_dependencies")[0][0] == 0


@pytest.mark.parametrize(
    "values",
    [
        "status = 'in_progress', completed_at = 't'",  # in progress is not closed
        "start_time = '09:00'",  # a time needs its date
        "start_date = '2026-12-03', start_time = '25:00'",  # not a time of day
        "start_date = '2026-12-03', start_time = '10:00', due_time = '10:00'",  # ends when it starts
        "project_id = NULL",  # a status needs a project: an Inbox task cannot point to one
        "resume_on = '2027-01-05'",  # only a pending task waits for a day
        "resume_status = 'open'",
        "resume_status_id = 1",
        "type = 'milestone', start_date = '2026-12-01'",  # a milestone is a point in time
    ],
)
def test_the_task_table_refuses_inconsistent_rows(db, values):
    _tasks(db, "(1, 'normal', 1, 1, 'c', 'open', NULL, '2026-12-03', 't', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query(f"UPDATE tasks SET {values} WHERE id = 1")


def test_a_pending_task_keeps_where_it_returns_until_that_status_is_deleted(db):
    """Deleting a project status finds the tasks that return to it through an index, not by reading every task."""
    _tasks(db, "(1, 'normal', 1, 3, 'c', 'pending', NULL, NULL, 't', 't')")
    db.query(
        "UPDATE tasks SET resume_on = '2027-01-05', resume_status = 'in_progress', resume_status_id = 2 WHERE id = 1"
    )
    for values in ("resume_on = '5 Jan'", "resume_status = 'done'"):
        with pytest.raises(sqlite3.IntegrityError):
            db.query(f"UPDATE tasks SET {values} WHERE id = 1")
    lookup = db.query("EXPLAIN QUERY PLAN SELECT id FROM tasks WHERE resume_status_id = ?", (2,))
    assert [row[3] for row in lookup] == [
        "SEARCH tasks USING COVERING INDEX idx_tasks_resume_status (resume_status_id=?)"
    ]
    with db.transaction() as tx:
        tx.execute("DELETE FROM project_statuses WHERE id = 2")
    assert tuple(db.query("SELECT status, resume_status, resume_status_id FROM tasks")[0]) == (
        "pending",
        "in_progress",
        None,
    )


def test_a_released_content_is_looked_up_among_the_schedules_through_an_index(db):
    """Deleting a content, and checking that no schedule still uses it, never reads every schedule."""
    for sql in (
        "SELECT 1 FROM schedules WHERE content_id = ?",
        "DELETE FROM contents WHERE id = ? AND NOT EXISTS (SELECT 1 FROM schedules WHERE content_id = contents.id)",
    ):
        lines = [row[3] for row in db.query("EXPLAIN QUERY PLAN " + sql, ("x",))]
        assert not any(line.startswith("SCAN schedules") for line in lines), lines


def test_a_new_database_has_unconfirmed_settings_and_checks_them(db):
    row = db.query(
        "SELECT timezone, week_start, working_days, trash_retention_days, confirmed_at, version FROM org_settings"
    )
    assert [tuple(r) for r in row] == [("UTC", 0, 127, 30, None, 1)]
    for mask in (0, 128):
        with pytest.raises(sqlite3.IntegrityError):
            db.query(f"UPDATE org_settings SET working_days = {mask}")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO org_settings (id, updated_at) VALUES (2, 't')")


def test_an_org_event_belongs_to_no_task_and_other_events_to_one(db):
    db.query("INSERT INTO events (type, created_at) VALUES ('settings_changed', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO events (type, created_at) VALUES ('updated', 't')")
    assert [tuple(r) for r in db.query("SELECT type, changes, via FROM events")] == [("settings_changed", "{}", None)]


def test_a_new_database_has_no_holidays_and_checks_them(db):
    assert db.query("SELECT COUNT(*) FROM org_holidays")[0][0] == 0
    db.query("INSERT INTO org_holidays (date, name, yearly) VALUES ('2027-01-01', 'New Year', 1)")
    for values in ("'2027-1-1', 'X', 0", "'2027-01-01', '', 0", "'2027-01-01', 'X', 2"):
        with pytest.raises(sqlite3.IntegrityError):
            db.query(f"INSERT INTO org_holidays (date, name, yearly) VALUES ({values})")


def test_a_new_database_has_the_default_statuses(db):
    rows = db.query("SELECT name, color, category, position FROM org_default_statuses ORDER BY id")
    assert [tuple(r) for r in rows] == [
        ("To do", "slate", "open", 0),
        ("In progress", "blue", "in_progress", 0),
        ("On hold", "amber", "pending", 0),
        ("Done", "green", "done", 0),
    ]
    for values in ("'', 'red', 'open'", "'X', 'red', 'missed'"):
        with pytest.raises(sqlite3.IntegrityError):
            db.query(f"INSERT INTO org_default_statuses (name, color, category) VALUES ({values})")


def test_a_baseline_goes_with_its_project(db):
    with db.transaction() as tx:
        tx.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES (7, 'P', 't', 't')")
        tx.execute("""INSERT INTO baselines VALUES (7, 't', '{"1": [null, "2026-12-15"]}')""")
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
        tx.execute("INSERT INTO baselines VALUES (7, 't', '[]')")
    with db.transaction() as tx:
        tx.execute("DELETE FROM projects WHERE id = 7")
    assert db.query("SELECT count(*) FROM baselines")[0][0] == 0


def test_a_transaction_takes_the_write_lock_when_it_begins(tmp_path):
    """BEGIN IMMEDIATE: a unit of work that reads and checks before it writes holds the file's write lock from
    the start, so another connection cannot write in between and make it fail half way."""
    db = Database(tmp_path / "o.db")
    other = sqlite3.connect(tmp_path / "o.db", timeout=0, isolation_level=None)
    try:
        with db.transaction(), pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("BEGIN IMMEDIATE")
        other.execute("BEGIN IMMEDIATE")
        other.execute("ROLLBACK")
    finally:
        other.close()
        db.close()


def test_a_failed_commit_undoes_the_transaction_and_the_next_one_works(tmp_path):
    """COMMIT itself can fail (a full disk, an I/O error; here a deferred foreign key): the writer connection must not
    stay inside the transaction, or every later write of the server would fail until it restarts."""
    db = Database(tmp_path / "o.db")
    ran = []
    try:
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute("PRAGMA defer_foreign_keys = ON")
            tx.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('Lost', 't', 't')")
            tx.execute(
                "INSERT INTO project_statuses (project_id, name, color, category, position)"
                " VALUES (99, 'X', 'red', 'open', 0)"  # no project 99: refused when the transaction commits
            )
            db.on_commit(lambda: ran.append("callback"))
        assert ran == []
        assert db.query("SELECT COUNT(*) FROM projects")[0][0] == 0
        with db.transaction() as tx:
            tx.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('Next', 't', 't')")
            db.on_commit(lambda: ran.append("next"))
        assert ran == ["next"]
        assert [r[0] for r in db.query("SELECT name FROM projects")] == ["Next"]
    finally:
        db.close()


def _interrupt_next_statement(tx: sqlite3.Connection) -> None:
    """Interrupt the next statement that runs on the connection: SQLite then rolls the whole transaction back by itself,
    as it does on a full disk or an I/O error during a write."""
    armed = [True]

    def handler() -> int:
        if armed[0]:
            armed[0] = False
            return 1
        return 0

    tx.set_progress_handler(handler, 1)


def test_a_transaction_sqlite_rolled_back_keeps_its_error_and_drops_its_callbacks(db):
    """When SQLite has already rolled the transaction back, rolling it back again fails ("no transaction is active"):
    that error must not hide the real one, and the work's on-commit callbacks must not run with the next commit."""
    ran: list[str] = []
    with db.transaction() as tx:
        tx.executemany(
            "INSERT INTO projects (name, created_at, updated_at) VALUES (?, 't', 't')", [(f"P{i}",) for i in range(50)]
        )
    with pytest.raises(sqlite3.OperationalError, match="interrupted"), db.transaction() as tx:
        db.on_commit(lambda: ran.append("lost"))
        _interrupt_next_statement(tx)
        tx.execute("UPDATE projects SET name = name || 'x'")
    db._conn.set_progress_handler(None, 1)
    with db.transaction() as tx:
        tx.execute("INSERT INTO projects (name, created_at, updated_at) VALUES ('Next', 't', 't')")
        db.on_commit(lambda: ran.append("next"))
    assert ran == ["next"]
    assert db.query("SELECT COUNT(*) FROM projects WHERE name LIKE '%x'")[0][0] == 0


def test_on_commit_waits_for_the_outermost_commit(db):
    done: list[str] = []
    db.on_commit(lambda: done.append("outside"))
    assert done == ["outside"]  # no transaction: at once

    with db.transaction():
        db.on_commit(lambda: done.append("outer"))
        with pytest.raises(RuntimeError), db.transaction():
            db.on_commit(lambda: done.append("rolled back savepoint"))
            raise RuntimeError
        with db.transaction():
            db.on_commit(lambda: done.append("inner"))
        assert done == ["outside"]
    assert done == ["outside", "outer", "inner"]

    with pytest.raises(RuntimeError), db.transaction():
        db.on_commit(lambda: done.append("rolled back"))
        raise RuntimeError
    with db.transaction():
        pass
    assert done == ["outside", "outer", "inner"]


def _add_project(db, name: str) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO projects (name, created_at, updated_at) VALUES (?, 't', 't')", (name,))


def test_a_database_file_uses_the_write_ahead_log_and_full_sync(tmp_path, db):
    on_file = Database(tmp_path / "o.db")
    try:
        assert on_file.query("PRAGMA journal_mode")[0][0] == "wal"
        assert on_file.query("PRAGMA synchronous")[0][0] == 2  # FULL
    finally:
        on_file.close()
    assert db.query("PRAGMA journal_mode")[0][0] == "memory"  # :memory: cannot use WAL


def test_a_file_of_another_app_keeps_its_journal(tmp_path):
    path = tmp_path / "other.db"
    _file_with(path, "CREATE TABLE things (id INTEGER PRIMARY KEY);")
    with pytest.raises(IncompatibleDatabaseError):
        Database(path)
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        conn.close()


def test_the_backup_holds_writes_still_in_the_write_ahead_log(tmp_path):
    db = Database(tmp_path / "o.db")
    try:
        _add_project(db, "In the log")
        assert (tmp_path / "o.db-wal").stat().st_size > 0  # not yet moved into the .db file
        (tmp_path / "backup").mkdir()
        db.backup(tmp_path / "backup" / "copy.db")
        with pytest.raises(FileExistsError):
            db.backup(tmp_path / "backup" / "copy.db")
    finally:
        db.close()
    copy = sqlite3.connect(tmp_path / "backup" / "copy.db")
    try:
        assert copy.execute("SELECT name FROM projects").fetchall() == [("In the log",)]
        assert copy.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        copy.close()


def test_the_backup_is_as_private_as_the_database(tmp_path):
    """The copy holds the same data: it must not be readable by more users than the file it copies."""
    db = Database(tmp_path / "o.db")
    try:
        os.chmod(tmp_path / "o.db", 0o600)
        db.backup(tmp_path / "copy.db")
    finally:
        db.close()
    assert stat.S_IMODE((tmp_path / "copy.db").stat().st_mode) == 0o600


def test_a_process_that_only_opened_an_existing_file_leaves_its_log_alone(tmp_path):
    """`backup` and `mcp` open a file a server may be using: closing must not checkpoint it under the server."""
    server = Database(tmp_path / "o.db")
    try:
        _add_project(server, "In the log")
        wal = tmp_path / "o.db-wal"
        size = wal.stat().st_size
        assert size > 0
        Database.open_existing(tmp_path / "o.db", write=False).close()
        assert wal.stat().st_size == size
        assert [r[0] for r in server.query("SELECT name FROM projects")] == ["In the log"]
    finally:
        server.close()


def test_closing_moves_the_write_ahead_log_into_the_file(tmp_path):
    db = Database(tmp_path / "o.db")
    _add_project(db, "P")
    db.close()
    wal = tmp_path / "o.db-wal"
    assert not wal.exists() or wal.stat().st_size == 0
    reopened = sqlite3.connect(f"file:{tmp_path / 'o.db'}?mode=ro", uri=True)
    try:
        assert reopened.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 1
    finally:
        reopened.close()


def test_a_database_of_schema_1_with_data_upgrades(tmp_path):
    """Migrations 2 to 5 on a file that already holds tasks: the folded search text is filled in, a purge then
    leaves the keys of its attachments behind, the tasks each text mentions are read from it, and the person is there
    to assign tasks to, the old tasks to nobody and the old events by nobody."""
    path = tmp_path / "org.db"
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[0])
    conn.execute(
        "INSERT INTO contents (id, kind, title, description, created_at)"
        " VALUES ('c', 'task', 'Đi CHỢ', 'Mua RAU, see #7 and #3', 't')"
    )
    conn.execute("INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', 't', 't')")
    conn.execute(
        "INSERT INTO attachments (task_id, filename, content_type, size, sha256, storage_key, created_at)"
        " VALUES (1, 'a.txt', 'text/plain', 1, 'h', 'k', 't')"
    )
    conn.execute("INSERT INTO events (task_id, type, created_at) VALUES (1, 'created', 't')")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    database = Database(path)
    database.migrate()
    assert database.version == SCHEMA_VERSION
    assert database.query("SELECT search_text FROM contents")[0][0] == "đi chợ\nmua rau, see #7 and #3"
    assert [r[0] for r in database.query("SELECT task_id FROM content_mentions ORDER BY task_id")] == [3, 7]
    assert [tuple(r) for r in database.query("SELECT id, name, kind FROM actors")] == [(1, "Me", "human")]
    assert tuple(database.query("SELECT assignee_id FROM tasks")[0]) == (None,)
    assert tuple(database.query("SELECT actor_id FROM events")[0]) == (None,)
    database.query("DELETE FROM tasks")
    assert [r[0] for r in database.query("SELECT storage_key FROM deleted_files")] == ["k"]
    database.close()


def _schema_1(path):
    conn = sqlite3.connect(path)
    conn.executescript(f"{MIGRATIONS[0]}; PRAGMA user_version = 1;")
    conn.close()


def _version_of(path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def test_a_file_is_copied_before_its_upgrade_and_no_copy_is_replaced(tmp_path, monkeypatch):
    """Also on a drive without hard links. A new file, and one with nothing to upgrade, are not copied."""

    def refuse(*args):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr("orylunex.core.files.os.link", refuse)
    path = tmp_path / "org.db"
    _schema_1(path)
    path.chmod(0o600)
    (tmp_path / "org.schema-1.db").write_text("of an earlier upgrade")
    Database(path).close()
    Database(path).close()
    Database(tmp_path / "new.db").close()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new.db", "org.db", "org.schema-1-2.db", "org.schema-1.db"]
    assert (tmp_path / "org.schema-1.db").read_text() == "of an earlier upgrade"
    assert _version_of(tmp_path / "org.schema-1-2.db") == 1
    assert stat.S_IMODE((tmp_path / "org.schema-1-2.db").stat().st_mode) == 0o600


@pytest.mark.parametrize(("fails", "left_at", "copies"), [(2, 1, []), (3, 2, ["org.schema-1.db"])])
def test_the_copy_of_a_failed_upgrade_stays_only_when_the_file_changed(tmp_path, monkeypatch, fails, left_at, copies):
    path = tmp_path / "org.db"
    _schema_1(path)
    broken = [*MIGRATIONS]
    broken[fails - 1] = "SELECT * FROM no_such_table;"
    monkeypatch.setattr("orylunex.core.db.MIGRATIONS", broken)
    with pytest.raises(sqlite3.OperationalError, match="no_such_table"):
        Database(path)
    assert _version_of(path) == left_at
    assert sorted(p.name for p in tmp_path.glob("*.schema-*")) == copies


def test_actors_have_one_name_each_and_are_referred_to(db):
    """Migration 5: a name is unique in any case; a task and an event name an actor that exists."""
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO actors (name, kind, created_at) VALUES ('ME', 'agent', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO actors (name, kind, created_at) VALUES ('bot', 'robot', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO events (type, created_at, actor_id) VALUES ('settings_changed', 't', 99)")


def test_a_question_is_answered_with_its_time_and_goes_with_its_task(db):
    """Migration 6."""
    db.query("INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', 't')")
    db.query("INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', 't', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO questions (task_id, question, answer, asked_at) VALUES (1, 'q', 'a', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        db.query("INSERT INTO questions (task_id, question, asked_at) VALUES (1, '', 't')")
    db.query("INSERT INTO questions (task_id, question, asked_at) VALUES (1, 'q', 't')")
    db.query("DELETE FROM tasks")
    assert db.query("SELECT COUNT(*) FROM questions")[0][0] == 0


def test_the_events_of_an_actor_are_found_by_an_index(db):
    """Migration 8: the newest events of one agent, or of the person (no actor), newest first."""
    for actor in ("actor_id = 1", "actor_id IS NULL"):
        plan = [r[3] for r in db.query(f"EXPLAIN QUERY PLAN SELECT id FROM events WHERE {actor} ORDER BY id DESC")]
        assert any("idx_events_actor" in line for line in plan), plan


def test_migration_21_finds_the_events_of_an_actor_by_the_index_alone(tmp_path):
    """On a database that has the index without the task: it is made again, and the events stay."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:20]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', '');"
        "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', '', '');"
        "INSERT INTO events (task_id, type, changes, created_at, actor_id) VALUES (1, 'created', '{}', '', 1);"
        " PRAGMA user_version = 20;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [tuple(r) for r in db.query("SELECT task_id, actor_id FROM events")] == [(1, 1)]
        assert [r["name"] for r in db.query("PRAGMA index_info(idx_events_actor)")] == ["actor_id", "id", "task_id"]
    finally:
        db.close()


def test_an_agent_kept_to_one_project_keeps_its_role_there_only(tmp_path):
    """Migration 11, on a database of version 10 with agents kept to a project or not."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:10]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at) VALUES ('Web', 'blue', 't', 't');"
        "INSERT INTO actors (name, kind, role, created_at, public_id, project_id) VALUES"
        " ('kept', 'agent', 'tester', '2026-01-01', 'act_00000001', 1),"
        " ('all', 'agent', 'pm', '2026-01-01', 'act_00000002', NULL),"
        " ('gone', 'agent', 'viewer', '2026-01-01', 'act_00000003', 7);"
        " PRAGMA user_version = 10;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        actors = build_services(db, tmp_path / "files").actors
        found = [(a.name, a.projects) for a in actors.list()]
        columns = [r["name"] for r in db.query("PRAGMA table_info(actors)")]
    finally:
        db.close()
    # Migration 13 then drops the role in the organization ("all" had pm): only memberships are left; 33 makes a tester
    # a teammate.
    assert found == [("Me", {}), ("all", {}), ("gone", {}), ("kept", {1: "teammate"})]
    assert "project_id" not in columns


def test_the_agents_made_before_versions_start_at_version_1(tmp_path):
    """Migration 12, on a database of version 11 with an agent."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:11]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO actors (name, kind, role, created_at, public_id) VALUES"
        " ('bot', 'agent', 'pm', '2026-01-01', 'act_00000001'); PRAGMA user_version = 11;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        found = [(a.name, a.version) for a in build_services(db, tmp_path / "files").actors.list()]
    finally:
        db.close()
    assert found == [("Me", 1), ("bot", 1)]


@pytest.mark.parametrize(
    ("sql", "index"),
    [
        # Whether an actor is named on a task, in the trash too: before an agent is removed (ActorRepository).
        ("SELECT EXISTS (SELECT 1 FROM tasks WHERE assignee_id = ?)", "idx_tasks_assignee"),
        # The active tasks of each actor (the Activity page, team.repository).
        (
            "SELECT assignee_id, COUNT(*) FROM tasks WHERE assignee_id IS NOT NULL AND deleted_at IS NULL"
            " AND ? IS NOT NULL GROUP BY assignee_id",
            "idx_tasks_assignee",
        ),
        # The schedules of a project being deleted (its ON DELETE SET NULL).
        ("UPDATE schedules SET project_id = NULL WHERE project_id = ?", "idx_schedules_project"),
    ],
)
def test_the_tasks_of_an_actor_and_the_schedules_of_a_project_are_found_by_an_index(db, sql, index):
    """Migration 12: neither reads every task or every schedule."""
    plan = [row[3] for row in db.query("EXPLAIN QUERY PLAN " + sql, (1,))]
    assert any(index in line for line in plan), plan


def test_agents_lose_their_role_in_the_organization_and_projects_get_a_code(tmp_path):
    """Migration 13, on a database of version 12: an agent with a role in the organization and two memberships keeps
    the two memberships only; every project gets the code P<id>, unique in any case."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:12]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at) VALUES ('Web', 'blue', '2026-01-01', '2026-01-01'),"
        " ('Api', 'red', '2026-01-01', '2026-01-01'), ('Ops', 'red', '2026-01-01', '2026-01-01');"
        "INSERT INTO actors (name, kind, role, created_at, public_id) VALUES"
        " ('bot', 'agent', 'pm', '2026-01-01', 'act_00000001');"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (2, 1, 'pm'), (2, 2, 'pm');"
        " PRAGMA user_version = 12;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        services = build_services(db, tmp_path / "files")
        bot = services.actors.agent("act_00000001")
        codes = [(p.id, p.code) for p in services.projects.list()]
        columns = [r["name"] for r in db.query("PRAGMA table_info(actors)")]
        nulls = db.query("SELECT COUNT(*) FROM projects WHERE code IS NULL")[0][0]
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute("UPDATE projects SET code = 'p1' WHERE id = 2")
        # Through the assistant, the agent reaches its two projects and nothing of Ops.
        services.tasks.add("Ops task", project_id=3)
        services.tasks.add("Web task", project_id=1, assignee_id=bot.id)
        token = services.actors.new_token("act_00000001")
        gateway = AgentGateway(SharedPolicy(path), 200, agent_features(tmp_path / "files"))
        session = gateway.session(Credentials("act_00000001", token))
        reached = json.loads(session.call("overview", {}))
        found = json.loads(session.call("find_tasks", {"status": "all"}))
        with pytest.raises(ToolError, match=r"^Project P3 not found$"):
            session.call("get_plan", {"project": "P3"})
        gateway.close()
    finally:
        db.close()
    assert sorted(p["code"] for p in reached["projects"]) == ["P1", "P2"]
    assert [t["title"] for t in found["tasks"]] == ["Web task"]
    assert bot.projects == {1: "pm", 2: "pm"}
    assert "role" not in columns
    assert sorted(codes) == [(1, "P1"), (2, "P2"), (3, "P3")]
    assert nulls == 0


def test_a_project_keeps_one_pm_and_questions_wait_for_the_person(tmp_path):
    """Migration 14, on a database of version 13: in each project the PM of the lowest actor id stays, the others
    become developers (teammates since 33), and a second PM is refused by the index; the questions asked before wait for
    the person; each project's Brief has its date; the count of changes starts at nothing."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:13]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at, code) VALUES"
        " ('Web', 'blue', '2026-01-01', '2026-01-02', 'WEB'), ('Api', 'red', '2026-01-01', '2026-01-03', 'API');"
        "INSERT INTO actors (name, kind, created_at, public_id) VALUES ('one', 'agent', '2026-01-01', 'act_00000001'),"
        " ('two', 'agent', '2026-01-01', 'act_00000002'), ('three', 'agent', '2026-01-01', 'act_00000003');"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (3, 1, 'pm'), (2, 1, 'pm'), (4, 1, 'pm'),"
        " (3, 2, 'pm'), (4, 2, 'tester');"
        "INSERT INTO contents (id, kind, title, created_at) VALUES ('c1', 'task', 'Build', '2026-01-01');"
        "INSERT INTO tasks (type, content_id, project_id, created_at, updated_at)"
        " VALUES ('normal', 'c1', 1, '2026-01-01', '2026-01-01');"
        "INSERT INTO questions (task_id, asked_by, question, asked_at)"
        " VALUES (1, 3, 'Which?', '2026-01-01T00:00:00+00:00');"
        " PRAGMA user_version = 13;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        roles = [tuple(r) for r in db.query("SELECT actor_id, project_id, role FROM actor_projects ORDER BY 2, 1")]
        services = build_services(db, tmp_path / "files")
        waiting = [q.question for q in services.questions.waiting(10)]
        dates = [p.description_updated_at.date().isoformat() for p in services.projects.list()]
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute("UPDATE actor_projects SET role = 'pm' WHERE actor_id = 4 AND project_id = 2")
        generations = {a.token_generation for a in services.actors.list()}
        counted = db.query("SELECT COUNT(*) FROM project_changes")[0][0]
    finally:
        db.close()
    assert roles == [(2, 1, "pm"), (3, 1, "teammate"), (4, 1, "teammate"), (3, 2, "pm"), (4, 2, "teammate")]
    assert waiting == ["Which?"]
    assert dates == ["2026-01-03", "2026-01-02"]
    assert (generations, counted) == ({1}, 0)


def test_migration_14_keeps_the_enabled_pm_before_a_disabled_one_of_lower_id(tmp_path):
    """Migration 14: of two PMs of a project, a disabled one of lower id becomes the developer, so the project keeps
    an active PM."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:13]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at, code) VALUES"
        " ('Web', 'blue', '2026-01-01', '2026-01-02', 'WEB');"
        "INSERT INTO actors (name, kind, created_at, public_id, disabled_at) VALUES"
        " ('old', 'agent', '2026-01-01', 'act_00000001', '2026-01-05'),"
        " ('new', 'agent', '2026-01-01', 'act_00000002', NULL);"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (2, 1, 'pm'), (3, 1, 'pm');"
        " PRAGMA user_version = 13;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        roles = [tuple(r) for r in db.query("SELECT actor_id, role FROM actor_projects ORDER BY 1")]
    finally:
        db.close()
    assert roles == [(2, "teammate"), (3, "pm")]


def test_memberships_have_no_specialty_and_projects_no_report_after_migration_15(tmp_path):
    """Migration 15, on a database of version 14: a membership keeps its role and has no specialty yet; a specialty
    over 20 characters is refused by the table; there are no reports and no mentions of agents yet."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:14]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at, code) VALUES"
        " ('Web', 'blue', '2026-01-01', '2026-01-02', 'WEB');"
        "INSERT INTO actors (name, kind, created_at, public_id) VALUES ('one', 'agent', '2026-01-01', 'act_00000001');"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (2, 1, 'developer');"
        " PRAGMA user_version = 14;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        bot = build_services(db, tmp_path / "files").actors.list()[-1]
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute("UPDATE actor_projects SET specialty = ? WHERE actor_id = 2", ("x" * 21,))
        counts = [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("project_reports", "actor_mentions")]
    finally:
        db.close()
    assert (bot.projects, bot.specialties) == ({1: "teammate"}, {})
    assert counts == [0, 0]


def test_seen_marks_and_presence_start_empty_after_migration_16(tmp_path):
    """Migration 16, on a database of version 15: two new tables, empty; a mark goes with its agent and its project,
    and a presence refuses an `every` out of 60..86400."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:15]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, color, created_at, updated_at, code) VALUES"
        " ('Web', 'blue', '2026-01-01', '2026-01-02', 'WEB');"
        "INSERT INTO actors (name, kind, created_at, public_id) VALUES ('one', 'agent', '2026-01-01', 'act_00000001');"
        " PRAGMA user_version = 15;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        counts = [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("agent_seen", "agent_presence")]
        with db.transaction() as tx:
            tx.execute("INSERT INTO agent_seen VALUES (2, 1, 0, 'h', 'teammate', '2026-01-01')")
            tx.execute(
                "INSERT INTO agent_presence (actor_id, called_at, asked_at) VALUES (2, '2026-01-01', '2026-01-01')"
            )
        with db.transaction() as tx:
            tx.execute("DELETE FROM projects")
        left = [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("agent_seen", "agent_presence")]
    finally:
        db.close()
    assert (counts, left) == ([0, 0], [0, 1])


def test_the_person_is_the_admin_and_nobody_is_signed_in_after_migration_17(tmp_path):
    """Migration 17, on a database of version 16 with a task, its event, a question and an agent: all kept, the person
    keeps their id and is the admin, the agent has no access, nobody has a password or a session, and the org has its
    cookie. The setup that follows is in tests/accounts/test_account_cli.py."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:16]:
        conn.executescript(script)
    at = "'2026-01-01T00:00:00+00:00'"
    conn.executescript(
        f"INSERT INTO contents (id, kind, title, created_at) VALUES ('c1', 'task', 'Build', {at});"
        "INSERT INTO tasks (type, content_id, assignee_id, created_at, updated_at)"
        f" VALUES ('normal', 'c1', 1, {at}, {at});"
        f"INSERT INTO events (task_id, type, changes, created_at) VALUES (1, 'created', '{{}}', {at});"
        f"INSERT INTO questions (task_id, question, asked_at) VALUES (1, 'Which?', {at});"
        f"INSERT INTO actors (name, kind, created_at, public_id) VALUES ('bot', 'agent', {at}, 'act_00000001');"
        " PRAGMA user_version = 16;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        kept = [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("tasks", "events", "questions")]
        assert kept == [1, 1, 1]
        assert db.query("SELECT actor_id, via FROM events")[0][:] == (None, None)  # a legacy event, not rewritten
        people = [tuple(r) for r in db.query("SELECT id, name, kind, access FROM actors ORDER BY id")]
        assert people == [(1, "Me", "human", "admin"), (2, "bot", "agent", None)]
        assert [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("credentials", "sessions", "links")] == [0, 0, 0]
        ((cookie,),) = db.query("SELECT cookie FROM org")
        assert re.fullmatch(r"orylunex_[0-9a-f]{12}", cookie)
        _refuses_what_migration_17_forbids(db)
    finally:
        db.close()


def _refuses_what_migration_17_forbids(db):
    link = (
        "INSERT INTO links (secret_hash, kind, actor_id, made_by, created_at, expires_at) VALUES ('h', ?, ?, 1, '', '')"
    )
    for wrong in (
        ("UPDATE actors SET access = 'owner'", ()),
        ("INSERT INTO org (id, cookie) VALUES (2, 'x')", ()),
        (link, ("invite", 1)),
        (link, ("reset", None)),
    ):
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute(*wrong)


def test_events_keep_their_rows_ids_and_next_id_after_migration_18(tmp_path):
    """Migration 18 rebuilds `events` so that a project's own events fit: the events of a task, a schedule and the
    org are kept with their ids and authors, and a new event goes on from the last id ever given, not from the newest
    row's."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:17]:
        conn.executescript(script)
    at = "'2026-01-01T00:00:00+00:00'"
    conn.executescript(
        f"INSERT INTO projects (name, code, created_at, updated_at) VALUES ('P', 'PP', {at}, {at});"
        f"INSERT INTO contents (id, kind, title, created_at) VALUES ('c1', 'task', 'Build', {at});"
        f"INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c1', {at}, {at});"
        f"INSERT INTO events (task_id, type, changes, created_at, actor_id) VALUES (1, 'created', '{{}}', {at}, 1);"
        f"INSERT INTO events (type, changes, created_at) VALUES ('settings_changed', '{{}}', {at});"
        f"INSERT INTO events (task_id, type, changes, created_at) VALUES (1, 'commented', '{{}}', {at});"
        "DELETE FROM events WHERE id = 3;"  # its id is never given again
        " PRAGMA user_version = 17;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        kept = [tuple(r) for r in db.query("SELECT id, task_id, project_id, type, actor_id FROM events ORDER BY id")]
        assert kept == [(1, 1, None, "created", 1), (2, None, None, "settings_changed", None)]
        with db.transaction() as tx:
            new = tx.execute(
                f"INSERT INTO events (project_id, type, created_at) VALUES (1, 'brief_changed', {at})"
            ).lastrowid
        assert new == 4
        indexes = {
            r[0] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'events'")
        }
        assert {"idx_events_task", "idx_events_project", "idx_events_talk", "idx_events_assigned"} <= indexes
        for wrong in (
            f"INSERT INTO events (project_id, type, created_at) VALUES (1, 'updated', {at})",
            f"INSERT INTO events (type, created_at) VALUES ('brief_changed', {at})",
            f"INSERT INTO events (task_id, project_id, type, created_at) VALUES (1, 1, 'brief_changed', {at})",
            f"INSERT INTO events (task_id, type, created_at) VALUES (1, 'brief_changed', {at})",
            f"INSERT INTO events (project_id, type, created_at) VALUES (1, 'settings_changed', {at})",
            f"INSERT INTO events (type, created_at) VALUES ('updated', {at})",
        ):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(wrong)
    finally:
        db.close()


def test_migration_19_stores_the_keys_of_titles_and_tags(tmp_path):
    """Sorting by title and filtering by tag read keys made once: the title casefolded, each tag folded as the filter
    folds it (an accent written in two code points included), one row per key though a text repeats a tag."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:18]:
        conn.executescript(script)
    at = "'2026-01-01T00:00:00+00:00'"
    conn.executescript(
        "INSERT INTO contents (id, kind, title, tags, created_at) VALUES"
        f" ('c1', 'task', 'Straße', '[\"Cafe\u0301\", \"web\", \"WEB\"]', {at}), ('c2', 'task', 'b', '[]', {at});"
        " PRAGMA user_version = 18;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        titles = [tuple(r) for r in db.query("SELECT id, title_key FROM contents ORDER BY id")]
        assert titles == [("c1", "strasse"), ("c2", "b")]
        tags = [tuple(r) for r in db.query("SELECT tag_key, content_id FROM content_tags ORDER BY tag_key")]
        assert tags == [("café", "c1"), ("web", "c1")]
        with db.transaction() as tx:
            tx.execute("DELETE FROM contents WHERE id = 'c1'")
        assert db.query("SELECT COUNT(*) FROM content_tags")[0][0] == 0
    finally:
        db.close()


def test_migration_20_keeps_the_texts_and_what_refers_to_them(tmp_path):
    """Migration 20 rebuilds `contents` with its long texts last: every column, the tasks and schedules that use a text,
    its tags and mentions, and the rules of the table stay."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:19]:
        conn.executescript(script)
    at = "2026-01-0{}T00:00:00+00:00"
    columns = "id, kind, title, title_key, tags, created_at, description, search_text"
    texts = [
        ("a", "task", "Straße", "strasse", '["web"]', at.format(2), "See #1\n" + "é" * 9000, "strasse\nsee #1"),
        ("b", "template", "Weekly", "weekly", "[]", at.format(1), "", "weekly\n"),
    ]
    conn.executemany(f"INSERT INTO contents ({columns}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", texts)
    conn.executescript(
        "INSERT INTO content_tags VALUES ('web', 'a');"
        "INSERT INTO content_mentions (content_id, task_id) VALUES ('a', 1);"
        "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'a', '', '');"
        "INSERT INTO schedules (content_id, rule, created_at, updated_at) VALUES ('b', '{}', '', '');"
        " PRAGMA user_version = 19;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [tuple(r) for r in db.query(f"SELECT {columns} FROM contents ORDER BY id")] == texts
        layout = [r["name"] for r in db.query("PRAGMA table_info(contents)")]
        assert layout[-2:] == ["description", "search_text"]
        assert db.query("SELECT COUNT(*) FROM contents WHERE rowid > 0")[0][0] == 2
        for wrong in (
            "INSERT INTO contents (id, kind, title, created_at) VALUES ('a', 'task', 'Twice', '')",
            "INSERT INTO contents (id, kind, title, created_at) VALUES (NULL, 'task', 'No id', '')",
            "INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'note', 'Kind', '')",
            "INSERT INTO contents (id, kind, title, tags, created_at) VALUES ('c', 'task', 'Tags', 'web', '')",
            "DELETE FROM contents WHERE id = 'a'",  # a task uses it
            "DELETE FROM contents WHERE id = 'b'",  # a schedule uses it
            "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'none', '', '')",
        ):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(wrong)
        with db.transaction() as tx:
            tx.execute("DELETE FROM tasks")
            tx.execute("DELETE FROM contents WHERE id = 'a'")
        for table in ("content_tags", "content_mentions"):
            assert db.query(f"SELECT COUNT(*) FROM {table}")[0][0] == 0
    finally:
        db.close()


def test_migration_22_indexes_the_open_runs_only(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:21]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO contents (id, kind, title, created_at)"
        " VALUES ('t', 'template', 'Daily', ''), ('c', 'task', 'T', '');"
        "INSERT INTO schedules (content_id, rule, created_at, updated_at) VALUES ('t', '{}', '', '');"
        "INSERT INTO tasks (type, content_id, status, completed_at, due, schedule_id, run_no, created_at, updated_at)"
        " VALUES ('schedule', 't', 'done', '2026-01-01', '2026-01-01', 1, 1, '', ''),"
        " ('schedule', 't', 'open', NULL, '2026-01-02', 1, 2, '', ''),"
        " ('normal', 'c', 'open', NULL, NULL, NULL, NULL, '', '');"
        " PRAGMA user_version = 21;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        # SQLite refuses to read a partial index for rows it does not hold: these are all it holds.
        held = "SELECT id FROM tasks INDEXED BY idx_tasks_open_runs WHERE schedule_id IS NOT NULL AND status IN"
        assert [r["id"] for r in db.query(f"{held} ('open', 'in_progress', 'pending')")] == [2]
        with pytest.raises(sqlite3.OperationalError):
            db.query("SELECT id FROM tasks INDEXED BY idx_tasks_open_runs WHERE schedule_id = 1")
    finally:
        db.close()


def test_the_version_is_read_in_turn_with_the_other_threads(tmp_path):
    """Two threads at once on one SQLite connection may hang or crash the process: the version waits for the lock of
    the connection, as every statement does."""
    db = Database(tmp_path / "org.db")
    try:
        with ThreadPoolExecutor(1) as pool:
            with db.transaction():
                reading = pool.submit(lambda: db.version)
                with pytest.raises(TimeoutError):
                    reading.result(timeout=0.2)
            assert reading.result(timeout=5) == SCHEMA_VERSION
    finally:
        db.close()


def test_migration_23_keeps_one_session_per_agent_and_task_and_goes_with_them(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:22]:
        conn.executescript(script)
    conn.execute("PRAGMA user_version = 22")
    conn.commit()
    conn.close()
    db = Database(path)
    row = (
        "INSERT INTO agent_sessions (id, actor_id, project_id, task_id, step, state, started_at, seen_at)"
        " VALUES (?, 1, 1, ?, 'lead', 'running', '', '')"
    )
    try:
        with db.transaction() as writing:
            writing.execute(
                "INSERT INTO projects (id, name, color, created_at, updated_at) VALUES (1, 'P', '', '', '')"
            )
            writing.execute(row, ("a", None))
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as writing:
            writing.execute(row, ("b", None))
        with db.transaction() as writing:
            writing.execute("DELETE FROM projects WHERE id = 1")
        assert db.query("SELECT 1 FROM agent_sessions") == []
    finally:
        db.close()


def test_migration_26_keeps_every_event_and_what_refers_to_it(tmp_path, monkeypatch):
    """It rebuilds `events` so that a project's pauses fit: the events of a task, a schedule, a project and the org keep
    their ids, authors and texts, a comment still mentions its agent, everything else in the schema (the indexes of
    `events` included) is as it was, and the next id goes on from the last one ever given."""
    monkeypatch.setattr("orylunex.core.db.MIGRATIONS", MIGRATIONS[:26])
    monkeypatch.setattr("orylunex.core.db.SCHEMA_VERSION", 26)
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:25]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, code, created_at, updated_at) VALUES ('P', 'PP', '', '');"
        "INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', ''), ('t', 'template', 'D', '');"
        "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', '', '');"
        "INSERT INTO schedules (content_id, rule, created_at, updated_at) VALUES ('t', '{}', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'bot', 'agent', '');"
        "INSERT INTO events (task_id, schedule_id, project_id, type, changes, via, created_at, actor_id) VALUES"
        " (1, NULL, NULL, 'commented', '{\"body\": \"@7 look\"}', NULL, 'a', 1),"
        " (NULL, 1, NULL, 'paused', '{}', 'scheduler', 'b', NULL),"
        " (NULL, NULL, 1, 'brief_changed', '{\"description\": {\"from\": 0, \"to\": 3}}', NULL, 'c', 1),"
        " (NULL, NULL, NULL, 'settings_changed', '{}', NULL, 'd', 1),"
        " (1, NULL, NULL, 'commented', '{}', NULL, 'e', 1);"
        "INSERT INTO actor_mentions (event_id, actor_id) VALUES (1, 7);"
        "DELETE FROM events WHERE id = 5;"  # its id is never given again
        " PRAGMA user_version = 25;"
    )
    events, mentions = "SELECT * FROM events ORDER BY id", "SELECT * FROM actor_mentions"
    before = [conn.execute(events).fetchall(), conn.execute(mentions).fetchall()]
    rest = "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name != 'events' ORDER BY type, name"
    schema = conn.execute(rest).fetchall()
    assert sum(kind == "index" and table == "events" for kind, _, table, _ in schema) == 8
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert db.version == 26
        assert [[tuple(r) for r in db.query(sql)] for sql in (events, mentions)] == before
        assert db.query("PRAGMA foreign_key_check") == []
        assert [tuple(r) for r in db.query(rest)] == schema
        add = "INSERT INTO events (project_id, task_id, type, created_at) VALUES (?, ?, ?, '')"
        with db.transaction() as tx:
            assert tx.execute(add, (1, None, "agents_paused")).lastrowid == 6
            tx.execute(add, (1, None, "agents_resumed"))
        for wrong in ((None, 1, "agents_paused"), (None, None, "agents_resumed"), (1, None, "paused")):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(add, wrong)
    finally:
        db.close()


def test_the_runs_of_schedules_are_counted_from_an_index_alone(services, monkeypatch):
    """Closed runs pile up: the list of schedules reads none of their rows (migration 27)."""
    db = services.schedules._schedules._db
    seen = []
    query = db.query
    monkeypatch.setattr(db, "query", lambda sql, params=(): seen.append((sql, params)) or query(sql, params))
    services.schedules._schedules.run_summaries([1, 2])
    ((sql, params),) = seen
    plan = [row[3] for row in query("EXPLAIN QUERY PLAN " + sql, params)]
    reads = [line for line in plan if "tasks" in line or " t " in line]
    assert reads and all("COVERING INDEX idx_tasks_runs" in line for line in reads), plan


def test_migration_29_keeps_the_memberships_and_adds_the_team_of_a_pm(tmp_path, monkeypatch):
    """Migration 29 rebuilds the table of memberships: every row, its role and specialty stay; the new roles are
    allowed, with one PM and one deputy per project; nobody was made by a project yet, and a project has its limits."""
    monkeypatch.setattr("orylunex.core.db.SCHEMA_VERSION", 29)
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:28]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (id, name, code, created_at, updated_at) VALUES"
        " (1, 'P', 'PP', '', ''), (2, 'Q', 'QQ', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'lead', 'agent', ''), (8, 'dev', 'agent', ''),"
        " (9, 'new', 'agent', '');"
        "INSERT INTO actor_projects (actor_id, project_id, role, specialty) VALUES"
        " (7, 1, 'pm', NULL), (8, 1, 'developer', 'backend'), (8, 2, 'viewer', NULL), (7, 2, 'tester', 'e2e');"
        " PRAGMA user_version = 28;"
    )
    rows = "SELECT actor_id, project_id, role, specialty FROM actor_projects ORDER BY actor_id, project_id"
    before = conn.execute(rows).fetchall()
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [tuple(r) for r in db.query(rows)] == before
        assert db.query("PRAGMA foreign_key_check") == []
        assert {tuple(r) for r in db.query("SELECT about, model FROM actor_projects")} == {("", None)}
        assert {r[0] for r in db.query("SELECT made_by_project FROM actors")} == {None}
        limits = "SELECT max_teammates, team_models, teammates_made FROM projects"
        assert {tuple(r) for r in db.query(limits)} == {(4, '["sonnet","haiku"]', 0)}
        add = "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (?, ?, ?)"
        with db.transaction() as tx:
            tx.execute(add, (9, 1, "deputy"))
            tx.execute(add, (9, 2, "teammate"))
            tx.execute("UPDATE actors SET made_by_project = 2 WHERE id = 9")
        for wrong in (
            "UPDATE actor_projects SET role = 'pm' WHERE actor_id = 8 AND project_id = 1",
            "UPDATE actor_projects SET role = 'deputy' WHERE actor_id = 8 AND project_id = 1",
            "UPDATE actor_projects SET role = 'boss' WHERE actor_id = 8",
            "UPDATE projects SET max_teammates = 21",
            "UPDATE projects SET team_models = 'sonnet'",
        ):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(wrong)
        with db.transaction() as tx:
            tx.execute("DELETE FROM projects WHERE id = 2")
        assert db.query("SELECT made_by_project FROM actors WHERE id = 9")[0][0] is None
    finally:
        db.close()


def test_migration_30_starts_without_proposals_and_checks_them(db):
    """A proposal waits until it is decided, in one of the states the table knows; it goes with its project."""
    with db.transaction() as tx:
        tx.execute("INSERT INTO projects (id, name, code, created_at, updated_at) VALUES (1, 'P', 'PP', '', '')")
        tx.execute("INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'pm', 'agent', '')")
    add = (
        "INSERT INTO proposals (project_id, proposer_id, tool, why, state, created_at, decided_at)"
        " VALUES (1, 7, 't', ?, ?, '', ?)"
    )
    with db.transaction() as tx:
        tx.execute(add, ("w", "waits_pm", None))
        tx.execute(add, ("w", "applied", "2026"))
    for wrong in (("w", "waits_person", "2026"), ("w", "void", None), ("w", "lost", "2026"), ("", "waits_pm", None)):
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute(add, wrong)
    with db.transaction() as tx:
        tx.execute("DELETE FROM projects WHERE id = 1")
    assert db.query("SELECT COUNT(*) FROM proposals")[0][0] == 0


def test_migration_31_ties_a_session_to_the_two_memberships_it_needs(db):
    """The token of a session goes with the membership of its agent, and with that of the PM that opened it."""
    add = (
        "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, task_id, opened_by, created_at,"
        " expires_at) VALUES (?, ?, 1, ?, ?, 7, '', '')"
    )
    with db.transaction() as tx:
        tx.execute("INSERT INTO projects (id, name, code, created_at, updated_at) VALUES (1, 'P', 'PP', '', '')")
        for actor, role in ((7, "pm"), (8, "teammate"), (9, "teammate")):
            tx.execute(
                "INSERT INTO actors (id, name, kind, created_at) VALUES (?, ?, 'agent', '')", (actor, f"a{actor}")
            )
            tx.execute("INSERT INTO actor_projects (actor_id, project_id, role) VALUES (?, 1, ?)", (actor, role))
    tasks = [build_services(db, "unused").tasks.add(t, project_id=1).id for t in "AB"]
    with db.transaction() as tx:
        tx.execute(add, ("a", 7, "lead", None))
        tx.execute(add, ("b", 8, "work", tasks[0]))
        tx.execute(add, ("c", 9, "work", tasks[1]))
    for wrong in (
        ("d", 7, "lead", tasks[0]),
        ("d", 8, "work", None),
        ("d", 1, "lead", None),
        ("a", 8, "work", tasks[0]),
    ):
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute(add, wrong)

    def left():
        return [r[0] for r in db.query("SELECT token_hash FROM session_tokens ORDER BY id")]

    with db.transaction() as tx:
        tx.execute("DELETE FROM actor_projects WHERE actor_id = 8")
    assert left() == ["a", "c"]
    with db.transaction() as tx:
        tx.execute("DELETE FROM actor_projects WHERE actor_id = 7")
    assert left() == []


def test_migration_32_drops_the_steps_of_before_and_knows_the_kinds_of_now(tmp_path):
    """What the runner of before said of its sessions goes: a lead has no task, and work has one."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:31]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (id, name, created_at, updated_at) VALUES (1, 'P', '', '');"
        "INSERT INTO agent_sessions (id, actor_id, project_id, task_id, step, state, started_at, seen_at)"
        " VALUES ('old', 1, 1, NULL, 'plan', 'running', '', ''); PRAGMA user_version = 31;"
    )
    conn.close()
    db = Database(path)
    add = (
        "INSERT INTO agent_sessions (id, actor_id, project_id, task_id, step, state, started_at, seen_at)"
        " VALUES (?, 1, 1, ?, ?, 'running', '', '')"
    )
    try:
        assert db.query("SELECT 1 FROM agent_sessions") == []
        task = build_services(db, "unused").tasks.add("A", project_id=1).id
        with db.transaction() as tx:
            tx.execute(add, ("a", None, "lead"))
            tx.execute(add, ("b", task, "work"))
        for wrong in (("c", None, "work"), ("c", task, "lead"), ("c", task, "develop"), ("c", task, "work")):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(add, wrong)
        indexes = {r["name"] for r in db.query("PRAGMA index_list(agent_sessions)")}
        assert {f"idx_agent_sessions_{n}" for n in ("place", "task", "project")} <= indexes
        with db.transaction() as tx:
            tx.execute("DELETE FROM tasks WHERE id = ?", (task,))
        assert [r["id"] for r in db.query("SELECT id FROM agent_sessions")] == ["a"]
    finally:
        db.close()


def test_migration_33_makes_teammates_and_ends_the_viewers(tmp_path):
    """Every role of before, an agent in several projects, a project without a PM: the PM and the names stay, a
    developer and a tester are teammates with their specialty, and a viewer is a member no longer, nor its session."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:32]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (id, name, code, created_at, updated_at) VALUES"
        " (1, 'P', 'PP', '', ''), (2, 'Q', 'QQ', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (5, 'lead', 'agent', ''), (6, 'dev', 'agent', ''),"
        " (7, 'qa', 'agent', ''), (8, 'eyes', 'agent', ''), (9, 'ann.pp', 'agent', '');"
        "INSERT INTO actor_projects (actor_id, project_id, role, specialty, about, model) VALUES"
        " (5, 1, 'pm', 'chief', '', NULL), (6, 1, 'developer', 'api', '', NULL), (7, 1, 'tester', NULL, '', NULL),"
        " (8, 1, 'viewer', NULL, '', NULL), (9, 1, 'teammate', 'web', 'Pages', 'haiku'),"
        # Project 2 has no PM; lead is the PM of one project and worked in the other.
        " (5, 2, 'developer', NULL, '', NULL), (6, 2, 'viewer', NULL, '', NULL);"
        "INSERT INTO actors (id, name, kind, created_at, disabled_at) VALUES (10, 'a', 'agent', '', NULL),"
        " (11, 'b', 'agent', '', NULL), (12, 'off', 'agent', '', '2026-01-01');"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (10, 1, 'teammate'), (11, 1, 'teammate'),"
        " (12, 1, 'teammate');"
        "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, opened_by, created_at, expires_at) VALUES"
        " ('a', 5, 1, 'lead', 5, '', ''), ('b', 8, 1, 'lead', 5, '', ''), ('c', 5, 1, 'lead', 8, '', '');"
        "INSERT INTO agent_seen VALUES (5, 1, 3, 'h', 'pm', ''), (6, 1, 3, 'h', 'developer', ''),"
        " (7, 1, 3, 'h', 'tester', ''), (8, 1, 3, 'h', 'viewer', '');"
        " PRAGMA user_version = 32;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        members = "SELECT project_id, actor_id, role, specialty, about, model FROM actor_projects ORDER BY 1, 2"
        assert [tuple(r) for r in db.query(members)] == [
            (1, 5, "pm", None, "", None),
            (1, 6, "teammate", "api", "", "sonnet"),
            (1, 7, "teammate", None, "", "sonnet"),
            (1, 9, "teammate", "web", "Pages", "haiku"),
            *((1, i, "teammate", None, "", None) for i in (10, 11, 12)),
            (2, 5, "teammate", None, "", "sonnet"),
        ]
        # Those at work stay a team the PM can keep; one who is disabled needs no place.
        assert [r[0] for r in db.query("SELECT max_teammates FROM projects ORDER BY id")] == [5, 4]
        assert [r[0] for r in db.query("SELECT token_hash FROM session_tokens")] == ["a"]
        seen = [tuple(r) for r in db.query("SELECT actor_id, role FROM agent_seen ORDER BY 1")]
        assert seen == [(5, "pm"), (6, "teammate"), (7, "teammate")]
        assert db.query("PRAGMA foreign_key_check") == []
        add = "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (8, ?, ?)"
        for project, role in ((1, "pm"), (2, "developer"), (2, "tester"), (2, "viewer")):
            with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
                tx.execute(add, (project, role))
        with db.transaction() as tx:
            tx.execute(add, (2, "pm"))
            tx.execute("DELETE FROM projects WHERE id = 1")
        assert db.query("SELECT COUNT(*) FROM session_tokens")[0][0] == 0
    finally:
        db.close()


def test_migration_34_keeps_every_event_and_takes_those_of_orbit(tmp_path, monkeypatch):
    """The form of 0.2.3 and 0.2.4: `events` is rebuilt again, and only that table and the new one differ after it."""
    monkeypatch.setattr("orylunex.core.db.MIGRATIONS", MIGRATIONS[:34])
    monkeypatch.setattr("orylunex.core.db.SCHEMA_VERSION", 34)
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:33]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, code, created_at, updated_at) VALUES ('P', 'PP', '', '');"
        "INSERT INTO contents (id, kind, title, created_at) VALUES ('c', 'task', 'T', '');"
        "INSERT INTO tasks (type, content_id, created_at, updated_at) VALUES ('normal', 'c', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'bot', 'agent', '');"
        "INSERT INTO events (task_id, project_id, type, changes, created_at, actor_id) VALUES"
        " (1, NULL, 'commented', '{\"body\": \"@7 look\"}', 'a', 1), (NULL, 1, 'agents_paused', '{}', 'b', 1),"
        " (NULL, NULL, 'settings_changed', '{}', 'c', 1), (1, NULL, 'commented', '{}', 'd', 1);"
        "INSERT INTO actor_mentions (event_id, actor_id) VALUES (1, 7);"
        "DELETE FROM events WHERE id = 4;"  # its id is never given again
        " PRAGMA user_version = 33;"
    )
    reads = ("SELECT * FROM events ORDER BY id", "SELECT * FROM actor_mentions")
    before = [conn.execute(sql).fetchall() for sql in reads]
    rest = (
        "SELECT type, name, tbl_name, sql FROM sqlite_master"
        " WHERE name NOT IN ('events', 'orbit_configurations') ORDER BY type, name"
    )
    schema = conn.execute(rest).fetchall()
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [[tuple(r) for r in db.query(sql)] for sql in reads] == before
        assert db.query("PRAGMA foreign_key_check") == []
        assert [tuple(r) for r in db.query(rest)] == schema
        add = "INSERT INTO events (project_id, type, created_at) VALUES (?, ?, '')"
        with db.transaction() as tx:
            assert tx.execute(add, (1, "orbit_configured")).lastrowid == 5
            for name in ("orbit_started", "orbit_stopped", "orbit_force_stopped"):
                tx.execute(add, (1, name))
        with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
            tx.execute(add, (None, "orbit_started"))
    finally:
        db.close()


def test_migration_35_keeps_the_sessions_and_ends_those_of_an_orbit_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr("orylunex.core.db.MIGRATIONS", MIGRATIONS[:35])
    monkeypatch.setattr("orylunex.core.db.SCHEMA_VERSION", 35)
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:34]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, code, created_at, updated_at) VALUES ('P', 'PP', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'bot', 'agent', '');"
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (7, 1, 'pm');"
        "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, opened_by, created_at, expires_at)"
        " VALUES ('a', 7, 1, 'lead', 7, '', '');"
        " PRAGMA user_version = 34;"
    )
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [tuple(r) for r in db.query("SELECT token_hash, orbit_id FROM session_tokens")] == [("a", None)]
        with db.transaction() as tx:
            tx.execute("INSERT INTO orbit_tokens (token_hash, actor_id, project_id, created_at) VALUES ('o', 7, 1, '')")
            tx.execute(
                "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, opened_by, created_at, expires_at,"
                " orbit_id) VALUES ('b', 7, 1, 'lead', 7, '', '', 1)"
            )
            tx.execute("DELETE FROM actor_projects")
        assert db.query("SELECT 1 FROM orbit_tokens UNION ALL SELECT 1 FROM session_tokens") == []
    finally:
        db.close()


def test_migration_37_keeps_every_task_and_makes_room_for_pages(tmp_path):
    """`tasks` is rebuilt: its rows, what refers to them, its indexes and its next number stay, and no other table
    changes but `attachments`, by its last column."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:36]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO projects (name, code, created_at, updated_at) VALUES ('P', 'PP', '', '');"
        "INSERT INTO actors (id, name, kind, created_at) VALUES (7, 'bot', 'agent', '');"
        "INSERT INTO contents (id, kind, title, created_at) VALUES ('a', 'task', 'A', ''), ('b', 'task', 'B', ''),"
        " ('c', 'task', 'C', ''), ('s', 'task', 'S', '');"
        "INSERT INTO schedules (content_id, rule, created_at, updated_at) VALUES ('s', '{}', '', '');"
        "INSERT INTO tasks (type, content_id, project_id, priority, status, resume_on, resume_status, due, due_time,"
        " start_date, start_time, due_zone, assignee_id, position, version, created_at, updated_at) VALUES"
        " ('normal', 'a', 1, 'high', 'pending', '2026-03-01', 'in_progress', '2026-02-02', '10:00', '2026-02-01',"
        " '09:00', 'Asia/Ho_Chi_Minh', 7, 4, 9, 'x', 'y');"
        "INSERT INTO tasks (type, content_id, status, completed_at, deleted_at, created_at, updated_at) VALUES"
        " ('normal', 'b', 'done', 'z', 'w', '', ''), ('normal', 'c', 'open', NULL, NULL, '', '');"
        "INSERT INTO tasks (type, content_id, project_id, status, due, created_at, updated_at)"
        " VALUES ('milestone', 'c', 1, 'open', '2026-05-01', '', '');"
        "INSERT INTO tasks (type, content_id, status, due, schedule_id, run_no, completed_at, created_at, updated_at)"
        " VALUES ('schedule', 's', 'missed', '2026-05-01', 1, 1, 'x', '', '');"
        "INSERT INTO task_dependencies (task_id, blocked_by_id, created_at) VALUES (4, 1, '');"
        "INSERT INTO events (task_id, type, changes, created_at, actor_id) VALUES (1, 'created', '{}', 'a', 1);"
        "INSERT INTO attachments (task_id, filename, content_type, size, sha256, storage_key, created_at)"
        " VALUES (1, 'f.txt', 'text/plain', 1, 'x', 'k', '');"
        "INSERT INTO tasks (id, type, content_id, created_at, updated_at) VALUES (9, 'normal', 'c', '', '');"
        "DELETE FROM tasks WHERE id = 9;"  # its number is never given again
        " PRAGMA user_version = 36;"
    )
    columns = ", ".join(r[1] for r in conn.execute("PRAGMA table_info(tasks)"))
    reads = (
        f"SELECT {columns} FROM tasks ORDER BY id",
        "SELECT * FROM task_dependencies",
        "SELECT * FROM events",
        "SELECT filename, task_id FROM attachments",
        "SELECT seq FROM sqlite_sequence WHERE name = 'tasks'",
        "SELECT name, tbl_name, replace(replace(sql, ' ', ''), char(10), '') FROM sqlite_master"
        " WHERE type = 'index' AND sql IS NOT NULL AND tbl_name NOT LIKE 'wiki%' ORDER BY name",
        "SELECT name, sql FROM sqlite_master WHERE type IN ('table', 'trigger') AND name NOT LIKE 'wiki%'"
        " AND name NOT IN ('tasks', 'attachments') ORDER BY name",
    )
    before = [[tuple(r) for r in conn.execute(sql)] for sql in reads]
    conn.close()
    db = Database(path)
    try:
        db.migrate()
        assert [[tuple(r) for r in db.query(sql)] for sql in reads] == before
        assert db.query("PRAGMA foreign_key_check") == []
        assert db.query("SELECT added_by FROM attachments")[0][0] is None
        page = (
            "INSERT INTO tasks (type, status, project_id, content_id, created_at, updated_at)"
            " VALUES ('page', 'none', 1, 'c', '', '')"
        )
        with db.transaction() as tx:
            assert tx.execute(page).lastrowid == 10
    finally:
        db.close()


@pytest.mark.parametrize(
    "fields",
    [
        "type = 'normal'",
        "status = 'open'",
        "status = 'done', completed_at = 'x'",
        "due = '2026-01-01'",
        "start_date = '2026-01-01'",
        "assignee_id = 1",
        "completed_at = 'x'",
        "status_id = 1",
        "resume_on = '2026-01-01'",
    ],
)
def test_the_tables_refuse_a_page_with_anything_of_work(services, db, fields):
    page = services.wiki.add(services.projects.add("P").id, "Page")
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
        tx.execute(f"UPDATE tasks SET {fields} WHERE id = ?", (page.id,))


def test_the_tables_refuse_a_task_with_the_status_of_a_page(services, db):
    task = services.tasks.add("T")
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as tx:
        tx.execute("UPDATE tasks SET status = 'none' WHERE id = ?", (task.id,))
