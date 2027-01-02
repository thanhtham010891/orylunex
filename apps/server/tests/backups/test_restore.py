"""`orylunex restore` (orylunex/backups/restore.py, restore_cli.py): what comes back, what is kept, and that a stop at
any moment leaves whole data."""

import os
import shlex
import shutil
import sqlite3
import sys
import warnings
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest
from databases import NOW, Org, change, held_open, read, titles

from orylunex import restore_cli
from orylunex.attachments.storage import FileStore
from orylunex.background.system import MCP, WEB, Unit
from orylunex.backups import files as files_module
from orylunex.backups import restore as restore_module
from orylunex.backups.models import BackupError, HalfDoneError
from orylunex.backups.restore import Restore, backups_of
from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.core.files import lock_of, mcp_lock_of, opened_elsewhere, take
from orylunex.core.migrations import MIGRATIONS, SCHEMA_VERSION
from orylunex.services import build_services

ASIDE = f"orylunex.before-restore-{NOW.astimezone().date()}"


@pytest.fixture
def org(tmp_path):
    return Org(tmp_path / "org")


@pytest.fixture
def backup(org, tmp_path):
    org.old_key = org.add("Old", b"old file")[0]
    return org.backup(tmp_path / "backup")


def test_the_backup_takes_the_place_and_the_data_of_before_is_a_backup_too(org, backup):
    new_key = org.add("New", b"new file")[0]
    org.store.delete(org.old_key)
    before = org.path.stat().st_ino
    os.chmod(org.path, 0o640)

    done = org.restore(backup)

    assert titles(org.path) == ["Old"] and org.store.read(org.old_key) == b"old file" and done.lost == []
    assert done.aside == org.folder / ASIDE and titles(done.aside / "orylunex.db") == ["New", "Old"]
    assert (done.aside / "orylunex.db").stat().st_ino == before  # a second name: no space, and nothing to go wrong
    assert {p.name for p in (done.aside / "files").iterdir()} == {new_key}  # the other was lost before
    assert org.names == {"orylunex.db", ASIDE}
    assert org.path.stat().st_mode & 0o777 == 0o640 and done.aside.stat().st_mode & 0o777 == 0o700

    org.store.delete(new_key)
    back = org.restore(done.aside / "orylunex.db")
    assert titles(org.path) == ["New", "Old"] and org.store.read(new_key) == b"new file"
    assert back.aside == org.folder / f"{ASIDE}-2" and titles(back.aside / "orylunex.db") == ["Old"]


def test_a_restored_file_is_a_copy_and_those_that_are_there_are_not_touched(org, backup):
    kept = org.add("New", b"new")[0]
    org.store.delete(org.old_key)
    inode = org.store.file(kept).stat().st_ino
    org.restore(backup)
    assert org.store.file(org.old_key).stat().st_nlink == 1
    assert org.store.file(kept).stat().st_ino == inode


def test_a_log_of_before_is_kept_and_not_played_into_the_restored_data(org, backup, tmp_path):
    """As a server that was killed leaves it: the last changes are only in the log."""
    db = Database(org.path)
    build_services(db, org.store.root).tasks.add("Only in the log")
    for name in ("orylunex.db", "orylunex.db-wal"):
        shutil.copy(org.folder / name, tmp_path / name)
    db.close()
    for name in ("orylunex.db", "orylunex.db-wal"):
        shutil.copy(tmp_path / name, org.folder / name)
    assert (org.folder / "orylunex.db-wal").stat().st_size

    done = org.restore(backup)
    assert titles(org.path) == ["Old"] and read(org.path, "PRAGMA integrity_check") == [("ok",)]
    assert titles(done.aside / "orylunex.db") == ["Old", "Only in the log"]


def with_a_log(org, title):
    """As a server that was killed leaves the data: what it did last is only in the log."""
    db = Database(org.path)
    build_services(db, org.store.root).tasks.add(title)
    parts = {name: (org.folder / name).read_bytes() for name in ("orylunex.db", "orylunex.db-wal")}
    db.close()
    for name, data in parts.items():
        (org.folder / name).write_bytes(data)
    assert parts["orylunex.db-wal"]
    return parts


def test_the_log_of_data_that_cannot_be_read_does_not_get_into_the_restored(org, backup):
    """SQLite would play it in, and find nothing wrong."""
    with_a_log(org, "Only in the log")
    org.path.write_bytes(b"")
    org.restore(backup)
    assert not (org.folder / "orylunex.db-wal").exists() and titles(org.path) == ["Old"]


def test_until_the_yes_the_data_of_now_is_only_read(org, backup):
    for damage in (lambda data: data, lambda data: b""):
        parts = with_a_log(org, "Only in the log")
        parts["orylunex.db"] = damage(parts["orylunex.db"])
        org.path.write_bytes(parts["orylunex.db"])
        work = Restore(org.path, org.store.root, NOW)
        work.prepare(backup)
        work.cancel()
        assert {name: (org.folder / name).read_bytes() for name in parts} == parts
        assert org.names - {"orylunex.db-shm"} == set(parts)
        org.path.write_bytes(backup.read_bytes())


def test_the_log_of_before_is_kept_as_it_was(org, backup):
    parts = with_a_log(org, "Only in the log")
    done = org.restore(backup)
    assert {name: (done.aside / name).read_bytes() for name in parts} == parts


def test_a_backup_named_through_a_link_is_read_whole(org, backup, tmp_path):
    other = Org(tmp_path / "other")
    with_a_log(other, "Only in the log")
    link = tmp_path / "link.db"
    link.symlink_to(other.path)
    org.restore(link)
    assert titles(org.path) == ["Only in the log"]


def test_a_change_the_backup_had_not_finished_is_taken_back(org, backup):
    """A journal beside it, as a program that was killed leaves it."""
    journal = Path(f"{backup}-journal")
    conn = sqlite3.connect(backup, isolation_level=None)
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.execute("PRAGMA cache_size = 1")
    conn.execute("CREATE TABLE filler (a)")
    conn.execute(
        "INSERT INTO filler SELECT randomblob(3000) FROM contents, (VALUES (1), (2), (3), (4), (5), (6), (7), (8))"
    )
    conn.execute("BEGIN")
    conn.execute("UPDATE contents SET title = 'Not finished'")
    conn.execute("UPDATE filler SET a = randomblob(3001)")
    halfway = {path: path.read_bytes() for path in (backup, journal)}
    conn.close()
    for path, data in halfway.items():
        path.write_bytes(data)
    org.restore(backup)
    assert titles(org.path) == ["Old"]


def test_a_damaged_attachment_is_replaced_and_kept(org, backup):
    org.store.file(org.old_key).write_bytes(b"XXX file")
    done = org.restore(backup)
    assert org.store.read(org.old_key) == b"old file"
    assert (done.aside / "files" / org.old_key).read_bytes() == b"XXX file"


def test_a_missing_disk_of_the_attachments_is_said_before(org, backup):
    org.add("New", b"new file")
    shutil.rmtree(org.store.root)
    assert Restore(org.path, org.store.root, NOW).prepare(backup).gone == 2


def test_a_change_while_the_question_waits_counts_too(org, backup):
    work = Restore(org.path, org.store.root, NOW)
    plan = work.prepare(backup)
    key = org.add("Meanwhile", b"meanwhile")[0]
    done = work.carry_out(plan)
    assert (done.aside / "files" / key).exists()
    org.add("After")
    assert read(org.path, "SELECT max(id) FROM tasks") == [(3,)]


def damaged_log(org):
    parts = with_a_log(org, "Only in the log")
    data = bytearray(parts["orylunex.db-wal"])
    data[len(data) // 2] ^= 255
    (org.folder / "orylunex.db-wal").write_bytes(data)
    return {**parts, "orylunex.db-wal": bytes(data)}


def test_what_a_damaged_log_held_is_never_deleted(org, backup, monkeypatch):
    """Playing it into the file loses what comes after the damage: from then on only the folder set aside has it."""
    parts = damaged_log(org)
    answers = iter([False, False, True])  # of the backup, before the log is played, and after
    monkeypatch.setattr(restore_module, "opened_elsewhere", lambda path: next(answers))
    with pytest.raises(HalfDoneError, match=r"opened meanwhile.*before-restore"):
        org.restore(backup)
    assert {name: (org.folder / ASIDE / name).read_bytes() for name in parts} == parts
    assert not any(name.startswith(".") for name in org.names)


def test_one_that_opens_it_before_the_log_is_played_leaves_the_data_and_the_copy(org, backup, monkeypatch):
    """The other program plays the damaged log when it closes: only the copy has all of it then."""
    parts = damaged_log(org)
    answers = iter([False, True])
    monkeypatch.setattr(restore_module, "opened_elsewhere", lambda path: next(answers))
    with pytest.raises(HalfDoneError, match=r"opened meanwhile.*not changed.*before-restore"):
        org.restore(backup)
    assert {name: (org.folder / name).read_bytes() for name in parts} == parts
    assert {name: (org.folder / ASIDE / name).read_bytes() for name in parts} == parts


@pytest.mark.parametrize("name", [f".{ASIDE}.unfinished", ASIDE])
@pytest.mark.parametrize("one_file", [False, True])
def test_a_link_to_the_folder_that_was_left_does_not_make_its_files_second_ones(org, name, one_file):
    key = org.add("New", b"new file")[0]
    left = org.folder / name
    left.mkdir()
    os.link(org.path, left / "orylunex.db")
    org.store.root.rename(left / "files")
    if one_file:
        org.store.root.mkdir()
        (org.store.root / key).symlink_to(left / "files" / key)
    else:
        org.store.root.symlink_to(left / "files")
    _, kept = Restore(org.path, org.store.root, NOW).remove_unfinished()
    assert kept == ([left] if name.startswith(".") else []) and org.store.read(key) == b"new file"
    org.add("Newer")
    shutil.copyfile(org.path, org.folder.parent / "copy.db")
    done = org.restore(org.folder.parent / "copy.db")
    assert org.store.read(key) == (done.aside / "files" / key).read_bytes() == b"new file"


def test_half_a_copy_is_not_listed_as_a_backup(org):
    """A stop between the copy of the database and that of its log, and Orylunex went on working."""
    left = org.folder / ".orylunex.before-restore-2026-12-28.unfinished"
    left.mkdir()
    shutil.copyfile(org.path, left / "orylunex.db")
    org.add("New")
    _, (kept,) = Restore(org.path, org.store.root, NOW).remove_unfinished()
    assert [path.name for path in kept.iterdir()] == ["orylunex.db.unfinished"]
    assert backups_of(org.path, org.folder / "none") == ([], [])


def test_a_stop_while_a_folder_is_emptied_leaves_nothing_for_good(org, tmp_path):
    org.add("New", b"new file", b"another")
    left = org.folder / "orylunex.before-restore-2026-12-28"
    left.mkdir()
    os.link(org.path, left / "orylunex.db")
    shutil.copytree(org.store.root, left / "files")
    code = 9
    for step in range(1, 30):
        folder = tmp_path / f"at-{step}"
        shutil.copytree(org.folder, folder)
        (folder / left.name / "orylunex.db").unlink()
        os.link(folder / "orylunex.db", folder / left.name / "orylunex.db")
        work = Restore(folder / "orylunex.db", folder / "attachments", NOW)
        code = killed_at(step, work.remove_unfinished)
        assert work.remove_unfinished()[1] == []
        assert {path.name for path in folder.iterdir()} == {"orylunex.db", "attachments"}
        if code == 0:
            break
    assert code == 0 and step > 4


@pytest.mark.parametrize(
    "name", [".orylunex.before-restore-2026-12-28.unfinished", "orylunex.before-restore-2026-12-28"]
)
def test_what_is_nowhere_else_stays_when_the_rest_is_removed(org, name):
    key = org.add("New", b"new file")[0]
    left = org.folder / name
    (left / "files").mkdir(parents=True)
    os.link(org.path, left / "orylunex.db")
    for file in (key, org_key := org.add("Newer", b"newer file")[0]):
        os.link(org.store.file(file), left / "files" / file)
    (left / "files" / ("0" * 32)).write_bytes(b"")
    org.store.delete(key)
    (left / "my-notes.txt").write_text("mine")
    found, (kept,) = Restore(org.path, org.store.root, NOW).remove_unfinished()
    assert found and not kept.name.startswith(".")
    assert (kept / "files" / key).read_bytes() == b"new file" and (kept / "my-notes.txt").exists()
    assert not (kept / "files" / org_key).exists() and not (kept / "orylunex.db").exists()


def test_a_damaged_file_nobody_has_whole_is_said_after_too(org, backup):
    shutil.rmtree(backup.parent / "files")
    org.store.file(org.old_key).write_bytes(b"XXX file")
    assert [file.key for file in org.restore(backup).lost] == [org.old_key]


def test_what_root_makes_goes_to_the_owner_of_the_data(org, backup, monkeypatch, tmp_path):
    given = {}
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "chown", lambda path, uid, gid, follow_symlinks: given.update({Path(path).name: uid}))
    folder = tmp_path / "new"
    folder.mkdir()
    work = Restore(folder / "orylunex.db", folder / "attachments", NOW)
    work.carry_out(work.prepare(backup))
    assert set(given) == {".orylunex.db.restoring", "attachments", org.old_key}
    assert set(given.values()) == {folder.stat().st_uid}


def test_a_key_that_is_none_names_no_file(org, backup, tmp_path):
    (tmp_path / "secret").write_bytes(b"old file")
    for key in ("../../secret", "a\0b"):
        change(backup, "UPDATE attachments SET storage_key = ?", key)
        done = org.restore(backup)
        assert [file.key for file in done.lost] == [key]
    again = org.restore(backup)
    assert not (again.aside / "files").exists()


def test_a_folder_that_was_never_left_by_the_data_is_no_backup(org, backup):
    """A stop right before the replacement: the folder holds the very file that is still in place."""
    aside = org.folder / "orylunex.before-restore-2026-12-28"
    aside.mkdir()
    os.link(org.path, aside / "orylunex.db")
    assert Restore(org.path, org.store.root, NOW).remove_unfinished() == (True, [])
    assert not aside.exists() and titles(org.path) == ["Old"]


def test_data_of_now_that_cannot_be_read_is_kept_as_it_is(org, backup):
    stray = org.store.save(b"named by nobody readable")
    broken = b"SQLite format 3\0" + b"x" * 5000
    org.path.write_bytes(broken)
    (org.folder / "orylunex.db-wal").write_bytes(b"a log")
    work = Restore(org.path, org.store.root, NOW)
    plan = work.prepare(backup)
    assert plan.there and plan.of_now is None
    done = work.carry_out(plan)
    assert (done.aside / "orylunex.db").read_bytes() == broken
    assert (done.aside / "orylunex.db-wal").read_bytes() == b"a log"
    assert not (org.folder / "orylunex.db-wal").exists()
    assert {p.name for p in (done.aside / "files").iterdir()} == {stray, org.old_key}
    assert titles(org.path) == ["Old"]


def test_a_backup_with_a_log_beside_it_is_read_whole_and_left_alone(org, backup, tmp_path):
    db = Database(backup)
    build_services(db, tmp_path / "none").tasks.add("In the log of the backup")
    other = tmp_path / "other"
    other.mkdir()
    for ending in ("", "-wal"):
        shutil.copy(f"{backup}{ending}", other / f"b.db{ending}")
    db.close()
    before = {p.name: p.read_bytes() for p in other.iterdir()}
    org.restore(other / "b.db")
    assert titles(org.path) == ["In the log of the backup", "Old"]
    assert {p.name: p.read_bytes() for p in other.iterdir()} == before


def test_a_backup_in_a_folder_that_cannot_be_written_to(org, backup):
    os.chmod(backup, 0o400)
    os.chmod(backup.parent, 0o500)
    try:
        org.restore(backup)
    finally:
        os.chmod(backup.parent, 0o700)
    assert titles(org.path) == ["Old"]


def test_restoring_where_there_is_no_data(backup, tmp_path):
    path = tmp_path / "new" / "orylunex.db"
    work = Restore(path, path.parent / "attachments", NOW)
    plan = work.prepare(backup)
    assert not plan.there
    done = work.carry_out(plan)
    assert done.aside is None and titles(path) == ["Old"] and done.lost == []
    assert {p.name for p in path.parent.iterdir()} == {"orylunex.db", "attachments"}
    assert path.stat().st_mode & 0o777 == 0o600


def test_the_database_behind_a_link_is_replaced_and_the_link_stays(org, backup, tmp_path):
    link = tmp_path / "link.db"
    link.symlink_to(org.path)
    org.add("New")
    work = Restore(link, org.store.root, NOW)
    work.carry_out(work.prepare(backup))
    assert link.is_symlink() and titles(org.path) == ["Old"]


def test_everybody_signs_in_again_and_open_links_end(org, backup):
    hour = timedelta(hours=1)
    later = (NOW + hour).isoformat()
    with closing(sqlite3.connect(backup)) as conn, conn:
        conn.execute("INSERT INTO sessions VALUES ('t', 'k', 1, ?, ?)", (NOW.isoformat(), later))
        conn.execute(
            "INSERT INTO session_tokens (token_hash, actor_id, project_id, kind, opened_by, created_at, expires_at)"
            " VALUES ('t', 1, 1, 'lead', 1, 'c', ?)",
            (later,),
        )
        for number, (used, withdrawn) in enumerate([(None, None), ("u", None), (None, "w")]):
            conn.execute(
                "INSERT INTO links (secret_hash, kind, made_by, created_at, expires_at, used_at, withdrawn_at)"
                " VALUES (?, 'invite', 1, 'c', ?, ?, ?)",
                (str(number), later, used, withdrawn),
            )
    org.restore(backup)
    assert read(org.path, "SELECT * FROM sessions") == [] == read(org.path, "SELECT * FROM session_tokens")
    assert read(org.path, "SELECT used_at, withdrawn_at FROM links ORDER BY id") == [
        (None, NOW.isoformat()),
        ("u", None),
        (None, "w"),
    ]


def test_no_orbit_is_on_in_what_comes_back(org, backup):
    change(
        backup,
        "INSERT INTO projects (id, name, code, color, created_at, updated_at)"
        " VALUES (1, 'S', 'SHP', '#000000', 'c', 'c')",
    )
    change(
        backup,
        "INSERT INTO orbits (project_id, copy, wanted, text, version, changed_at) SELECT id, 'c', 1, '', 1, 'c'"
        " FROM projects LIMIT 1",
    )
    change(
        backup,
        "INSERT INTO orbit_questions (project_id, key, title, waits, state, asked_at, settled)"
        " VALUES (1, 'settled', '', 1, 'allowed', 'c', 1), (1, 'not used yet', '', 1, 'allowed', 'c', 0),"
        " (1, 'open', '', 1, 'open', 'c', 0)",
    )
    org.restore(backup)
    assert {tuple(r) for r in read(org.path, "SELECT wanted, reason, copy FROM orbits")} <= {(0, "restored", "c")}
    assert {tuple(r) for r in read(org.path, "SELECT key FROM orbit_questions")} == {("settled",)}
    assert read(org.path, "SELECT COUNT(*) FROM orbits") == read(org.path, "SELECT MIN(1, COUNT(*)) FROM projects")


def test_what_is_in_the_trash_is_counted_from_today(org, backup, clock):
    long_ago = "2025-01-01T00:00:00+00:00"
    change(backup, "UPDATE tasks SET deleted_at = ?", long_ago)
    change(
        backup,
        "INSERT INTO schedules (content_id, rule, created_at, updated_at, deleted_at)"
        " SELECT id, '{}', 'c', 'u', ? FROM contents",
        long_ago,
    )
    org.restore(backup)
    clock.now = NOW
    with closing(Database(org.path)) as db:
        services = build_services(db, org.store.root, clock=clock)
        assert services.tasks.purge_expired() == 0
        assert db.query("SELECT deleted_at FROM tasks")[0][0] == NOW.isoformat()
        assert db.query("SELECT deleted_at FROM schedules")[0][0] == NOW.isoformat()


def test_no_id_is_given_twice(org, backup):
    org.add("New")
    org.add("Newer")
    org.restore(backup)
    org.add("After")
    assert read(org.path, "SELECT id FROM tasks ORDER BY id") == [(1,), (4,)]


@pytest.mark.parametrize("version", [1, 16, SCHEMA_VERSION - 1])
def test_a_backup_of_an_older_version_is_upgraded_by_the_next_start(org, tmp_path, version):
    """1 has neither people nor sessions."""
    old = tmp_path / "orylunex.schema.db"
    with closing(Database(old, migrate=False)) as db:
        for number in range(1, version + 1):
            db._conn.executescript(f"PRAGMA foreign_keys = OFF; {MIGRATIONS[number - 1]}")
        db._conn.execute(f"PRAGMA user_version = {version}")
    org.add("New")
    org.restore(old)
    assert read(org.path, "PRAGMA user_version") == [(version,)]
    assert Database.upgrade_file(org.path) is not None
    assert read(org.path, "PRAGMA user_version") == [(SCHEMA_VERSION,)]
    org.add("After")
    assert read(org.path, "SELECT id FROM tasks") == [(2,)]


def damaged(path):
    data = bytearray(path.read_bytes())
    for start in range(4096, len(data), 4096):
        data[start : start + 200] = b"\xff" * 200
    path.write_bytes(data)


def test_what_is_no_usable_backup_is_refused_and_nothing_changes(org, backup, tmp_path):
    org.add("New")
    before = org.path.read_bytes()
    bad = tmp_path / "bad.db"

    def refused(path, why):
        with pytest.raises(BackupError, match=why):
            org.restore(path)
        assert org.path.read_bytes() == before and org.names == {"orylunex.db"}

    refused(tmp_path / "none.db", "no backup at")
    refused(backup.parent, r"is a folder.*orylunex\.daily-2026-12-20\.db")
    refused(org.path, "the database of now")
    bad.write_bytes(b"")
    refused(bad, "not a backup of Orylunex")
    bad.write_text("Dear diary" * 100)
    refused(bad, "not a backup of Orylunex")
    bad.unlink()
    change(bad, "CREATE TABLE other (id)")
    refused(bad, "not a backup of Orylunex")
    shutil.copy(backup, bad)
    change(bad, f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    refused(bad, rf"newer version.*its form is {SCHEMA_VERSION + 1}")
    shutil.copy(backup, bad)
    damaged(bad)
    refused(bad, "damaged")
    shutil.copy(backup, bad)
    data = bytearray(bad.read_bytes())
    data[36:40] = (3).to_bytes(4)  # three free pages, which there are not: only the check of the whole file sees it
    bad.write_bytes(data)
    refused(bad, "damaged")
    with held_open(backup):
        refused(backup, "in use")
    bad.unlink()
    with closing(Database(bad, migrate=False)) as db:
        db._conn.execute("PRAGMA application_id = 5")
    refused(bad, "empty|not a backup")


def test_files_nobody_has_are_said_by_name(org, backup):
    shutil.rmtree(backup.parent / "files")
    org.store.delete(org.old_key)
    work = Restore(org.path, org.store.root, NOW)
    plan = work.prepare(backup)
    assert restore_cli.names(plan.of_backup, plan.lost) == "plan.txt of task 1"
    assert [file.key for file in work.carry_out(plan).lost] == [org.old_key]


def test_the_folder_attachments_beside_a_copy_made_by_hand_is_looked_in(org, backup):
    (backup.parent / "files").rename(backup.parent / "attachments")
    org.store.delete(org.old_key)
    assert org.restore(backup).lost == [] and org.store.read(org.old_key) == b"old file"


def test_a_disk_without_second_names_gets_copies(org, backup, monkeypatch):
    key = org.add("New", b"new file")[0]

    def no_links(*args, **options):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(os, "link", no_links)
    done = org.restore(backup)
    assert titles(done.aside / "orylunex.db") == ["New", "Old"]
    assert (done.aside / "files" / key).read_bytes() == b"new file"
    assert (done.aside / "orylunex.db").stat().st_mode & 0o777 == 0o600


def test_a_full_disk_is_said_before_anything_changes(org, backup, monkeypatch):
    before = org.path.read_bytes()
    monkeypatch.setattr(files_module.shutil, "disk_usage", lambda path: shutil._ntuple_diskusage(1, 1, 0))
    with pytest.raises(BackupError, match="not enough free space"):
        org.restore(backup)
    assert org.path.read_bytes() == before and org.names == {"orylunex.db"}


def test_a_failure_on_the_way_leaves_the_database_and_says_what_changed(org, backup, monkeypatch):
    org.add("New", b"new file")
    org.store.delete(org.old_key)

    class Broken(files_module.SavedFiles):
        def replace(self, files):
            raise OSError(5, "Input/output error")

    monkeypatch.setattr(restore_module, "SavedFiles", Broken)
    with pytest.raises(HalfDoneError, match=r"^Input/output error\. The database was not changed\. Attached files may"):
        org.restore(backup)
    assert titles(org.path) == ["New", "Old"] and org.names == {"orylunex.db"}


STEPS = {
    "os.remove",
    "os.rename",
    "os.rmdir",
    "os.link",
    "os.mkdir",
    "os.chmod",
    "shutil.copyfile",
    "shutil.rmtree",
    "sqlite3.connect",
}


def killed_at(step, run):
    """Runs `run` in a process of its own, which ends without a word before its `step`-th change of a file; whether it
    came that far."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)  # that a test runner may have threads
        child = os.fork()
    if child == 0:
        left = step

        def count(event, _):
            nonlocal left
            if event in STEPS:
                left -= 1
                if left == 0:
                    os._exit(9)

        sys.addaudithook(count)
        try:
            run()
        except BaseException:
            os._exit(1)
        os._exit(0)
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])


def test_a_stop_at_any_moment_leaves_whole_data_and_the_next_restore_works(org, backup, tmp_path):
    key = org.add("New", b"new file")[0]
    org.store.delete(org.old_key)
    seen = set()
    for step in range(1, 200):
        here = Org.__new__(Org)
        here.folder = tmp_path / f"at-{step}"
        shutil.copytree(org.folder, here.folder)
        here.path, here.store = here.folder / "orylunex.db", FileStore(here.folder / "attachments")
        code = killed_at(step, lambda here=here: here.restore(backup))
        assert code in (0, 9)
        # As the service does by itself after a power cut.
        with closing(Database(here.path)) as db:
            now = [row[0] for row in db.query("SELECT title FROM contents ORDER BY title")]
        assert now in (["New", "Old"], ["Old"])
        seen.add(tuple(now))
        if now == ["Old"]:
            assert here.store.read(org.old_key) == b"old file"
            asides = list(here.folder.glob("orylunex.before-restore-*"))
            assert len(asides) == 1 and titles(asides[0] / "orylunex.db") == ["New", "Old"]
        assert here.store.read(key) == b"new file"
        here.restore(backup)
        assert titles(here.path) == ["Old"]
        assert not [name for name in here.names if name.startswith(".")]
        if code == 0:
            break
    assert code == 0 and step > 15 and len(seen) == 2


def test_a_database_another_process_has_open_is_noticed(org):
    """Also one that holds no lock of Orylunex, as `orylunex mcp` of an older version."""
    assert opened_elsewhere(org.path) is False
    with held_open(org.path):
        assert opened_elsewhere(org.path) is True
    assert opened_elsewhere(org.path) is False
    assert opened_elsewhere(org.folder / "none.db") is None


def test_one_that_opens_it_after_the_question_stops_the_restore(org, backup):
    org.add("New")
    work = Restore(org.path, org.store.root, NOW)
    plan = work.prepare(backup)
    with held_open(org.path), pytest.raises(BackupError, match="opened meanwhile"):
        work.carry_out(plan)
    assert titles(org.path) == ["New", "Old"] and not any("restor" in name for name in org.names)


# ---------------- the command ----------------


@pytest.fixture
def command(org, monkeypatch, capsys):
    """Runs `orylunex restore`, with an answer to its question."""

    def run(*words, answer="yes", db=org.path):
        def reply(question):
            if isinstance(answer, type):
                raise answer
            return answer

        monkeypatch.setattr("builtins.input", reply)
        named = ["--db", str(db)] if db else []
        code = main([*named, "restore", *map(str, words)])
        said = capsys.readouterr()
        return code, said.out + said.err

    class NoService:
        unit = None

        def installed(self):
            return self.unit

    run.service, run.mcp = NoService(), NoService()
    monkeypatch.setattr(restore_cli, "system_manager", lambda part=WEB: run.mcp if part == MCP else run.service)
    monkeypatch.delenv("ORYLUNEX_FILES", raising=False)
    monkeypatch.delenv("ORYLUNEX_BACKUPS_FOLDER", raising=False)
    return run


def test_the_command_asks_and_says_the_way_back(org, backup, command):
    org.add("New")
    code, said = command(backup)
    assert code == 0 and titles(org.path) == ["Old"]
    for text in ("its last change: ", "Everybody signs in again", "Restored", "restore ", " serve"):
        assert text in said
    aside = next(org.folder.glob("orylunex.before-restore-*"))
    assert f"restore {aside}/orylunex.db" in said


@pytest.mark.parametrize("answer", ["", "no", "y", EOFError, KeyboardInterrupt])
def test_without_a_yes_nothing_changes(org, backup, command, answer):
    org.add("New")
    before = org.path.read_bytes()
    code, said = command(backup, answer=answer)
    assert code == 1 and "nothing was changed" in said.lower() and org.path.read_bytes() == before
    assert org.names == {"orylunex.db", "orylunex.db.lock", "orylunex.db.mcp.lock"}


@pytest.mark.parametrize("lock", [lock_of, mcp_lock_of])
def test_it_refuses_while_orylunex_runs(org, backup, command, lock):
    with take(lock(org.path), shared=lock is mcp_lock_of):
        code, said = command(backup)
    assert code == 1 and "is in use" in said and "service stop" in said


def test_it_refuses_before_it_asks_while_another_program_has_it_open(org, backup, command):
    with held_open(org.path):
        code, said = command(backup, answer=AssertionError)
    assert code == 1 and "is in use" in said and "Nothing was changed" in said


def test_it_removes_what_a_stopped_one_left(org, backup, command):
    (org.folder / ".orylunex.db.restoring").write_bytes(b"half")
    left = org.folder / ".orylunex.before-restore-2026-12-28.unfinished"
    left.mkdir()
    code, said = command(backup, answer="no")
    assert code == 1 and "stopped before it replaced the database" in said and not left.exists()


def test_a_link_with_the_name_of_what_it_writes_leads_nowhere(org, backup, command):
    victim = org.folder.parent / "victim"
    (org.folder / ".orylunex.db.restoring").symlink_to(victim)
    code, said = command(backup, answer="no")
    assert code == 1 and "Nothing was changed" in said and not victim.exists()
    assert not os.path.lexists(org.folder / ".orylunex.db.restoring")


def test_the_list_prints_nothing_a_terminal_obeys(org, command):
    own = org.folder / "backups" / "orylunex-0123456789ab"
    org.backup(own).rename(own / "orylunex.\x1b]0;x\x07.db")
    (own / "orylunex.\x1b[2J\nbad.db").write_bytes(b"no database")
    said = command()[1]
    assert "\x1b" not in said and "orylunex.?]0;x?.db" in said and "orylunex.?[2J?bad.db" in said


def test_a_path_of_the_list_can_be_copied_into_the_command(org, command):
    own = org.folder / "backups" / "orylunex-0123456789ab"
    path = org.backup(own)
    path = path.rename(own / "orylunex.Sao lưu\u202f👨\u200d👩 của tôi.db")
    said = command()[1]
    listed = next(line for line in said.splitlines() if "Sao lưu" in line)
    assert shlex.split(listed)[-1] == str(path)


def test_a_stop_after_the_replacement_does_not_say_that_nothing_changed(org, backup, command, monkeypatch):
    for stop in (KeyboardInterrupt, BrokenPipeError):

        def tell(*args, stop=stop, **options):
            raise stop

        monkeypatch.setattr(restore_cli, "tell", tell)
        code, said = command(backup)
        assert code == 0 and "The backup is in place" in said and "before-restore" in said
        assert "Nothing was changed" not in said


def test_a_replacement_that_fails_says_where_the_data_is(org, backup, command, monkeypatch):
    replace = Path.replace

    def fails(self, target):
        if self.name == ".orylunex.db.restoring":
            raise OSError(5, "Input/output error")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fails)
    code, said = command(backup)
    aside = next(org.folder.glob("orylunex.before-restore-*"))
    assert code == 1 and f"The data of before is in {aside}" in said and "Nothing was changed" not in said


def test_what_the_last_words_say(org, backup, command):
    org.add("Old one", b"x")
    change(backup, "UPDATE attachments SET filename = 'a' || char(27) || '[31m.txt'")
    change(backup, f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    shutil.rmtree(backup.parent / "files")
    org.store.delete(org.old_key)
    org.path.write_bytes(b"broken")
    code, said = command(backup)
    assert code == 0 and "\x1b" not in said and "a?[31m.txt of task 1" in said
    assert "copy them into" in said and "The next start upgrades it" in said
    assert "cannot go back to it" in said and "state.json" in said and "To go back to it" not in said
    assert f"orylunex --db {org.path} serve" in said


def test_it_says_when_it_cannot_tell(org, backup, command, monkeypatch):
    monkeypatch.setattr(restore_cli, "opened_elsewhere", lambda db: None)
    assert restore_cli.CANNOT_TELL in command(backup, answer="no")[1]


def test_without_a_backup_it_lists_those_there_are(org, backup, command, monkeypatch, tmp_path):
    code, said = command()
    assert code == 1 and f"orylunex --db {org.path} restore <file>" in said
    daily = org.folder / "backups" / "orylunex-0123456789ab"
    shutil.copytree(backup.parent, daily)
    org.add("New")
    command(backup)
    code, said = command()
    aside = next(org.folder.glob("orylunex.before-restore-*"))
    assert code == 0
    assert said.index(f"{aside}/orylunex.db") < said.index(f"{daily}/orylunex.daily-2026-12-20.db")
    assert [path.name for path, _ in backups_of(org.path, org.folder / "backups")[0]] == [
        "orylunex.db",
        "orylunex.daily-2026-12-20.db",
    ]


def test_the_list_says_what_it_cannot_see(org, command, monkeypatch, tmp_path):
    monkeypatch.setenv("ORYLUNEX_BACKUPS_FOLDER", str(tmp_path / "gone"))
    (org.folder / "orylunex.schema-28.db").write_bytes(b"broken")
    said = command()[1]
    assert f"{tmp_path / 'gone'}, is not there" in said and "cannot be read" in said and "schema-28" in said


def test_the_service_may_mean_another_database(org, backup, command, monkeypatch, tmp_path):
    command.service.unit = Unit(Path("/bin/orylunex"), tmp_path / "other.db")
    monkeypatch.setenv("ORYLUNEX_DB", str(org.path))
    code, said = command(backup, db=None)
    assert code == 1 and f"--db {tmp_path / 'other.db'} restore" in said
    assert command(db=None)[0] == 1  # the list asks the same
    assert command(backup)[0] == 0  # named: it is meant
    command.service.unit = Unit(Path("/bin/orylunex"), org.path)
    code, said = command(backup)
    assert code == 0 and "orylunex service start" in said and "start orylunex mcp --transport http" in said
    command.mcp.unit = command.service.unit
    code, said = command(backup)
    assert code == 0 and "It starts the MCP server too" in said and "--transport http" not in said
    monkeypatch.setenv("ORYLUNEX_FILES", str(tmp_path / "elsewhere"))
    code, said = command(backup)
    assert code == 1 and "ORYLUNEX_FILES" in said


def test_mcp_and_serve_run_at_once_but_not_during_a_restore(org, capsys, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_TOKEN", "wrong")
    words = ["--db", str(org.path), "mcp", "--as", "act_1"]
    with take(lock_of(org.path)), take(mcp_lock_of(org.path), shared=True):
        assert main(words) == 1
        assert "being replaced" not in capsys.readouterr().err  # it went on, to refuse the token
    with take(mcp_lock_of(org.path)):
        assert main(words) == 1
        assert "being replaced, by orylunex restore" in capsys.readouterr().err


def test_an_orbit_still_knows_its_folder_in_what_comes_back(org, backup, tmp_path):
    project = (
        "INSERT INTO projects (id, name, code, color, created_at, updated_at) VALUES (?, ?, ?, '#000000', 'c', 'c')"
    )
    orbit = "INSERT INTO orbits (project_id, copy, wanted, text, version, changed_at) VALUES (?, ?, ?, 'x', 1, 'c')"
    for path in (backup, org.path):
        change(path, project, 7, "Old", "OLD")
        change(path, project, 8, "Older", "ODR")
    change(org.path, project, 9, "New", "NEW")
    change(backup, orbit, 7, "before", 1)
    for number in (7, 8, 9):  # they were started since
        change(org.path, orbit, number, f"now-{number}", 1)
    other = tmp_path / "other.db"
    other.write_bytes(backup.read_bytes())
    change(other, "UPDATE org SET cookie = 'orylunex_0123456789ab'")

    org.restore(backup)
    assert read(org.path, "SELECT project_id, copy, wanted, version, reason FROM orbits ORDER BY 1") == [
        (7, "now-7", 0, 1, "restored"),
        (8, "now-8", 0, 0, ""),
    ]
    org.restore(other)  # of somebody else: its projects are others, whatever their numbers
    assert read(org.path, "SELECT project_id, copy FROM orbits") == [(7, "before")]
