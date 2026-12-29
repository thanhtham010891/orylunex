"""The backup of each day (orylunex/backups): what is in it, what is deleted, and when there is none."""

import errno
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from datetime import date, timedelta

import pytest
from signing import make_app, signed_in

from orylunex.attachments.storage import FileStore
from orylunex.backups import files as files_module
from orylunex.backups import folder as folder_module
from orylunex.backups import service as service_module
from orylunex.backups.daily import DailyBackup
from orylunex.backups.folder import NOTE, BackupFolder
from orylunex.backups.service import BackupService
from orylunex.core.db import Database
from orylunex.services import build_services

DAY = date(2026, 12, 29)


class Org:
    """A database with its attached files, as a server has them, and the backups made of it."""

    def __init__(self, folder, name="orylunex.db"):
        folder.mkdir(exist_ok=True)
        self.path = folder / name
        self.db = Database(self.path)
        self.store = FileStore(folder / "attachments")
        self.day = DAY
        self.mark = self.db.query("SELECT cookie FROM org")[0][0].removeprefix("orylunex_")

    def attach(self, data):
        key = self.store.save(data)
        with self.db.transaction() as conn:
            task = conn.execute("SELECT id FROM tasks LIMIT 1").fetchone()
            conn.execute(
                "INSERT INTO attachments (task_id, filename, content_type, size, sha256, storage_key, created_at)"
                " VALUES (?, 'a.txt', 'text/plain', ?, ?, ?, '2026-12-29T00:00:00+00:00')",
                (task[0], len(data), hashlib.sha256(data).hexdigest(), key),
            )
        return key

    def detach(self, key):
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM attachments WHERE storage_key = ?", (key,))
        self.store.delete(key)

    def backups(self, chosen=None, kept=7):
        parent = chosen or self.path.parent / "backups"
        folder = BackupFolder(self.path, parent, chosen=chosen is not None)
        return BackupService(folder, self.store, lambda: self.day, kept)


@pytest.fixture
def org(tmp_path, clock):
    made = Org(tmp_path / "org")
    build_services(made.db, made.store.root, clock=clock).tasks.add("A task")
    yield made
    made.db.close()


def own(org, parent=None):
    return (parent or org.path.parent / "backups") / f"orylunex-{org.mark}"


def copies(folder):
    return sorted(p.name for p in folder.glob("*.db"))


def saved(folder):
    return {p.name for p in (folder / "files").iterdir()}


def days(*numbers):
    return [f"orylunex.daily-2026-12-{n:02}.db" for n in numbers]


def test_a_backup_holds_the_database_and_its_files(org):
    key = org.attach(b"hello")
    backups = org.backups()
    assert backups.look()
    folder = own(org)
    assert copies(folder) == days(29) and saved(folder) == {key}
    assert (backups.status.latest, backups.status.missing_files, backups.status.problem) == (DAY, 0, None)
    assert backups.status.folder == folder
    with sqlite3.connect(folder / days(29)[0]) as conn:
        assert conn.execute("SELECT storage_key FROM attachments").fetchall() == [(key,)]
    assert folder.stat().st_mode & 0o777 == 0o700


def test_there_is_one_a_day_and_a_new_start_finds_it(org):
    org.backups().look()
    first = (own(org) / days(29)[0]).stat().st_ino
    again = org.backups()
    assert again.look() and again.status.latest == DAY
    assert (own(org) / days(29)[0]).stat().st_ino == first
    org.day += timedelta(1)
    assert again.look() and copies(own(org)) == days(29, 30)


def test_the_newest_are_kept_and_other_files_never_deleted(org):
    org.day = DAY - timedelta(9)
    backups = org.backups(kept=3)
    backups.look()
    folder = own(org)
    shutil.copy(folder / days(20)[0], folder / "orylunex.upgrade-1.db")
    (folder / "orylunex.daily-2026-12-20.db.zip").write_text("mine")
    for _ in range(4):
        org.day += timedelta(1)
        assert backups.look()
    assert copies(folder) == [*days(22, 23, 24), "orylunex.upgrade-1.db"]
    assert (folder / "orylunex.daily-2026-12-20.db.zip").exists()


def test_a_file_goes_when_no_copy_names_it(org):
    old, kept = org.attach(b"old"), org.attach(b"kept")
    backups = org.backups(kept=1)
    backups.look()
    folder = own(org)
    shutil.copy(folder / days(29)[0], folder / "orylunex.upgrade-1.db")
    org.detach(old)
    org.day += timedelta(1)
    backups.look()
    assert saved(folder) == {old, kept}  # the copy of an upgrade still names it
    (folder / "orylunex.upgrade-1.db").unlink()
    org.day += timedelta(1)
    backups.look()
    assert saved(folder) == {kept} and (folder / "files" / kept).read_bytes() == b"kept"


def test_nothing_is_removed_beside_a_copy_that_cannot_be_read(org):
    old = org.attach(b"old")
    backups = org.backups(kept=1)
    backups.look()
    org.detach(old)
    folder = own(org)
    broken = folder / "orylunex.upgrade-1.db"
    for name, data in ((broken, b"not a database" * 99), (folder / ".orylunex.daily-2026-12-01.db.icloud", b"")):
        name.write_bytes(data)
        org.day += timedelta(1)
        assert backups.look() and old in saved(folder)
        name.unlink()


def test_an_empty_or_cut_file_is_no_backup(org):
    org.day -= timedelta(1)
    backups = org.backups(kept=2)
    backups.look()
    folder = own(org)
    whole = (folder / days(28)[0]).read_bytes()
    (folder / days(26)[0]).write_bytes(b"")
    (folder / days(27)[0]).write_bytes(whole[: len(whole) // 2])
    (folder / days(29)[0]).write_bytes(whole[: len(whole) // 2])
    org.day = DAY
    assert org.backups(kept=2).look()
    # That of today is made anew, the cut one neither counts nor goes, and the empty one goes.
    assert copies(folder) == days(27, 28, 29)
    assert (folder / days(29)[0]).stat().st_size == len(whole)


def test_a_day_to_come_is_neither_counted_nor_deleted(org, caplog):
    org.day += timedelta(2)
    org.backups().look()
    org.day = DAY
    backups = org.backups(kept=1)
    assert backups.look() and backups.status.latest == DAY
    assert copies(own(org)) == days(29, 31)
    assert "2026-12-31.db is of a day to come" in caplog.text


def test_a_failed_backup_deletes_nothing_and_says_why(org, monkeypatch):
    backups = org.backups(kept=1)
    backups.look()
    org.day += timedelta(1)

    def full(self, _destination):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(Database, "backup", full)
    assert not backups.look()
    assert backups.status.problem == "The database could not be copied (OperationalError)"
    assert backups.status.latest == DAY and copies(own(org)) == days(29)


def test_no_room_is_said_before_anything_is_copied(org, monkeypatch, tmp_path):
    org.attach(b"x" * 1000)
    room = shutil._ntuple_diskusage(10**12, 0, files_module.MIN_FREE_DISK_BYTES + 999)
    monkeypatch.setattr(files_module.shutil, "disk_usage", lambda _path: room)
    (tmp_path / "disk").mkdir()
    backups = org.backups(tmp_path / "disk")
    assert not backups.look() and "not enough free space" in backups.status.problem
    assert copies(own(org, tmp_path / "disk")) == []


def test_what_a_killed_backup_left_is_removed(org):
    org.backups().look()
    folder = own(org)
    left = [
        f".{days(29)[0]}.new",
        *(f"..{days(29)[0]}.new.12ab34cd.partial{end}" for end in ("", "-wal", "-shm")),
    ]
    for name in left:
        (folder / name).write_text("x")
    (folder / "files" / ("a" * 32 + ".part")).write_text("x")
    org.day += timedelta(1)
    org.backups().look()
    assert not [name for name in left if (folder / name).exists()] and saved(folder) == set()


def test_the_real_leftovers_have_the_names_that_are_removed(org, monkeypatch):
    """The names of `Database.backup` are its own: if they change, a killed copy would stay for ever."""
    seen = []
    real = sqlite3.connect

    def connect(name, *args, **kwargs):
        if str(name).endswith(".partial"):
            seen.append(os.path.basename(name))
        return real(name, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    org.backups().look()
    (own(org) / seen[0]).write_text("x")
    org.day += timedelta(1)
    org.backups().look()
    assert not (own(org) / seen[0]).exists()


def test_a_lost_or_damaged_file_is_counted_and_stops_nothing(org, tmp_path):
    lost, damaged = org.attach(b"lost"), org.attach(b"damaged")
    org.store.delete(lost)
    (org.store.root / damaged).write_bytes(b"DAMAGED")
    (tmp_path / "disk").mkdir()
    backups = org.backups(tmp_path / "disk")
    assert backups.look() and backups.status.missing_files == 2
    assert org.backups(tmp_path / "disk").look()  # a new start says the same


def test_files_that_come_or_go_while_the_database_is_copied(org, monkeypatch):
    goes = org.attach(b"goes")
    real, came = Database.backup, []

    def copy(self, destination):
        came.append(org.attach(b"comes"))
        real(self, destination)
        org.detach(goes)

    monkeypatch.setattr(Database, "backup", copy)
    backups = org.backups()
    assert backups.look() and backups.status.missing_files == 0
    assert saved(own(org)) == {goes, *came}


def test_beside_the_database_files_are_links_elsewhere_copies(org, tmp_path):
    key = org.attach(b"hello")
    (tmp_path / "disk").mkdir()
    org.backups().look()
    org.backups(tmp_path / "disk").look()
    original = org.store.root / key
    assert os.path.samefile(original, own(org) / "files" / key)
    assert not os.path.samefile(original, own(org, tmp_path / "disk") / "files" / key)


def test_a_disk_without_links_gets_copies(org, monkeypatch):
    key = org.attach(b"hello")

    def refused(*_args, **_kwargs):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(os, "link", refused)
    backups = org.backups()
    assert backups.look(), backups.status.problem
    assert not os.path.samefile(org.store.root / key, own(org) / "files" / key)


def test_a_chosen_folder_that_is_not_there_is_not_made(org, tmp_path):
    disk = tmp_path / "disk"
    backups = org.backups(disk)
    assert not backups.look() and "Is its disk connected?" in backups.status.problem
    assert not disk.exists() and not (org.path.parent / "backups").exists()


def test_the_empty_place_of_an_unplugged_disk_is_refused(org, tmp_path):
    disk = tmp_path / "disk"
    disk.mkdir()
    assert org.backups(disk).look()
    disk.rename(tmp_path / "unplugged")
    disk.mkdir()
    org.day += timedelta(1)
    backups = org.backups(disk)
    assert not backups.look() and "is gone" in backups.status.problem
    assert list(disk.iterdir()) == []
    disk.rmdir()
    (tmp_path / "unplugged").rename(disk)
    assert backups.look() and backups.status.problem is None  # by itself, once it is back


def test_a_copied_database_does_not_write_among_the_backups_of_the_first(org, tmp_path):
    disk = tmp_path / "disk"
    disk.mkdir()
    org.backups(disk).look()
    twin = tmp_path / "twin"
    twin.mkdir()
    org.db.backup(twin / "orylunex.db")
    other = Org(twin)
    try:
        backups = other.backups(disk)
        assert not backups.look() and str(org.path.resolve()) in backups.status.problem
    finally:
        other.db.close()


@pytest.mark.parametrize(("mine", "theirs", "goes"), [("a", "b", False), ("", "b", True), ("a", "", True)])
def test_another_computer_is_told_by_its_id_when_it_has_one(org, tmp_path, monkeypatch, mine, theirs, goes):
    monkeypatch.setattr(folder_module, "computer_id", lambda: mine)
    folder = own(org, tmp_path)
    folder.mkdir()
    note = {"computer": theirs, "database": str(org.path.resolve()), "name": "old-mac"}
    (folder / NOTE).write_text(json.dumps(note))
    backups = org.backups(tmp_path)
    assert backups.look() is goes
    assert goes or "old-mac" in backups.status.problem


def test_two_databases_of_one_name_have_a_folder_each(org, tmp_path):
    disk = tmp_path / "disk"
    disk.mkdir()
    other = Org(tmp_path / "other")
    try:
        assert org.backups(disk).look() and other.backups(disk).look()
        assert own(org, disk) != own(other, disk) and len(list(disk.iterdir())) == 2
    finally:
        other.db.close()


def test_beside_the_database_is_beside_the_real_file(org, tmp_path):
    from orylunex import config

    link = tmp_path / "link.db"
    link.symlink_to(org.path)
    assert config.backups_folder(link, {}) == org.path.resolve().parent / "backups"


def test_a_database_of_a_stranger_does_not_choose_where_its_backups_go(org, tmp_path):
    with org.db.transaction() as conn:
        conn.execute("UPDATE org SET cookie = 'orylunex_x/../../../escaped'")
    backups = org.backups()
    assert not backups.look() and "has no mark" in backups.status.problem
    assert not list(tmp_path.rglob("escaped*"))


def test_the_note_of_somebody_else_writes_no_line_into_the_log(org, tmp_path, caplog):
    folder = own(org, tmp_path)
    folder.mkdir()
    note = {"computer": "", "database": "/x\x1b[2J.db", "name": "evil\r\nINFO: all is well"}
    (folder / NOTE).write_text(json.dumps(note))
    assert not org.backups(tmp_path).look()
    assert "/x?[2J.db on evil??INFO: all is well" in caplog.text


def test_a_backup_that_is_interrupted_is_no_failure(org):
    org.attach(b"hello")
    backups = org.backups()
    assert backups.look(lambda: True)
    assert backups.status.problem is None and backups.status.latest is None
    assert copies(own(org)) == []


def test_an_unknown_error_is_not_shown(org, monkeypatch):
    def broken(self):
        raise RuntimeError("a secret title")

    monkeypatch.setattr(service_module.BackupRepository, "files", broken)
    backups = org.backups()
    assert not backups.look() and "secret" not in backups.status.problem


def test_the_thread_tries_again_later_after_a_failure(monkeypatch):
    looked, twice = [], threading.Event()

    class Backups:
        def look(self, stopping):
            looked.append(1)
            if len(looked) == 2:
                twice.set()
            return False

    monkeypatch.setattr("orylunex.backups.daily.AFTER_FAILURE", 0.01)
    daily = DailyBackup(Backups())
    daily.start()
    assert twice.wait(5)
    daily.stop()
    assert not daily._thread.is_alive()


def test_the_server_makes_it_and_tells_admins_only(tmp_path, static_dir, monkeypatch):
    from signing import join

    monkeypatch.setenv("ORYLUNEX_BACKUPS_KEPT", "2")
    monkeypatch.setenv("ORYLUNEX_SCHEDULER_INTERVAL", "0")
    monkeypatch.setenv("ORYLUNEX_BACKUPS_FOLDER", str(tmp_path / "nowhere"))
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir)
    done = threading.Event()
    real = BackupService.look

    def look(self, *args):
        try:
            return real(self, *args)
        finally:
            done.set()

    monkeypatch.setattr(BackupService, "look", look)
    with signed_in(app, headers={"X-Requested-With": "test"}) as client:
        assert done.wait(10)
        said = client.get("/api/backups").json()
        assert (said["kept"], said["latest"], said["missing_files"]) == (2, None, 0)
        assert str(tmp_path / "nowhere") in said["problem"]
        assert join(app, client, "Ann").get("/api/backups").status_code == 403


def test_the_server_copies_what_people_attached(tmp_path, static_dir, clock, monkeypatch):
    """Through the app itself: its own folder of attachments, and the org's day."""
    monkeypatch.setenv("ORYLUNEX_BACKUPS_KEPT", "0")
    path, own_files = tmp_path / "orylunex.db", tmp_path / "papers"
    with signed_in(make_app(path, static_dir, own_files, clock), headers={"X-Requested-With": "test"}) as client:
        task = client.post("/api/tasks", json={"title": "A task"}).json()["id"]
        sent = client.post(f"/api/tasks/{task}/attachments", files={"file": ("a.txt", b"hello", "text/plain")})
        assert sent.status_code == 201, sent.text
        today = client.get("/api/settings").json()["today"]
    monkeypatch.setenv("ORYLUNEX_BACKUPS_KEPT", "7")
    with signed_in(make_app(path, static_dir, own_files, clock), headers={"X-Requested-With": "test"}) as client:
        for _ in range(200):
            said = client.get("/api/backups").json()
            if said["latest"] or said["problem"]:
                break
            time.sleep(0.05)
        thread = next(t for t in threading.enumerate() if t.name == "daily backup")
    assert not thread.is_alive()  # it ends with the server
    assert (said["latest"], said["problem"], said["missing_files"]) == (today, None, 0)
    (folder,) = (tmp_path / "backups").iterdir()
    assert copies(folder) == [f"orylunex.daily-{today}.db"]
    assert [p.read_bytes() for p in (folder / "files").iterdir()] == [b"hello"]


@pytest.mark.parametrize("name", [".plan.db", "._plan.db", "plan", "a [1] b*%#.db", "x.daily-2026-12-29.db"])
def test_an_unusual_name_of_the_database(tmp_path, clock, name):
    org = Org(tmp_path / "org", name)
    try:
        build_services(org.db, org.store.root, clock=clock).tasks.add("A task")
        key = org.attach(b"hello")
        for _ in range(3):
            backups = org.backups(kept=1)
            assert backups.look() and backups.status.missing_files == 0
            (folder,) = (tmp_path / "org" / "backups").iterdir()
            assert saved(folder) == {key}
            org.day += timedelta(1)
    finally:
        org.db.close()


def test_a_disk_unplugged_in_the_middle_is_not_made_again(org, tmp_path, monkeypatch):
    disk = tmp_path / "disk"
    disk.mkdir()
    real = Database.backup

    def unplugged(self, destination):
        real(self, destination)
        disk.rename(tmp_path / "away")
        disk.mkdir()

    monkeypatch.setattr(Database, "backup", unplugged)
    backups = org.backups(disk)
    assert not backups.look()
    monkeypatch.setattr(Database, "backup", real)
    assert not backups.look() and "is gone" in backups.status.problem  # also when it was the very first
    assert list(disk.iterdir()) == []


def test_links_never_reach_a_chosen_folder(org, tmp_path):
    key = org.attach(b"hello")
    org.backups().look()
    disk = tmp_path / "synced"
    (org.path.parent / "backups").rename(disk)  # moved by hand, with its links
    org.day += timedelta(1)
    assert org.backups(disk).look()
    assert not os.path.samefile(org.store.root / key, own(org, disk) / "files" / key)


def test_backups_that_is_a_link_to_elsewhere_gets_copies_and_is_named(org, tmp_path):
    key = org.attach(b"hello")
    disk = tmp_path / "synced"
    disk.mkdir()
    (org.path.parent / "backups").symlink_to(disk)
    assert org.backups().look()
    assert not os.path.samefile(org.store.root / key, own(org) / "files" / key)
    assert folder_module.folders_elsewhere(org.path) == [str(own(org, disk.resolve()))]
    disk.rename(tmp_path / "unplugged")
    disk.mkdir()
    org.day += timedelta(1)
    backups = org.backups()
    assert not backups.look() and "is gone" in backups.status.problem and list(disk.iterdir()) == []


def test_a_copy_of_the_database_beside_it_is_refused(org, tmp_path):
    """One folder, one name but for its ending: the second would find the first's backup of today, and be told so."""
    org.backups().look()
    org.db.backup(org.path.with_suffix(".sqlite"))
    twin = Org(org.path.parent, "orylunex.sqlite")
    try:
        backups = twin.backups()
        assert not backups.look() and "holds the backups of" in backups.status.problem
    finally:
        twin.db.close()


def test_the_whole_folder_can_be_moved(org, tmp_path):
    org.backups().look()
    shutil.copytree(org.path.parent, tmp_path / "moved")
    moved = Org(tmp_path / "moved")
    try:
        moved.day += timedelta(1)
        assert moved.backups().look() and copies(own(moved)) == days(29, 30)
    finally:
        moved.db.close()


def test_copies_of_any_name_keep_their_files(org):
    key = org.attach(b"old")
    backups = org.backups(kept=1)
    backups.look()
    folder = own(org)
    shutil.copy(folder / days(29)[0], folder / "keep-me.sqlite")
    org.detach(key)
    org.day += timedelta(1)
    assert backups.look() and saved(folder) == {key}
    (folder / "keep-me.sqlite").rename(folder / "opened.db")
    (folder / "opened.db-wal").write_bytes(b"what was written since")  # it may name more
    org.day += timedelta(1)
    assert backups.look() and saved(folder) == {key}


def test_a_link_is_made_only_to_a_whole_file(org):
    key = org.attach(b"hello")
    (org.store.root / key).write_bytes(b"HELLO")
    backups = org.backups()
    assert backups.look() and backups.status.missing_files == 1 and saved(own(org)) == set()


def test_the_room_is_that_of_the_database_and_the_files_together(org, monkeypatch, tmp_path):
    org.attach(b"x" * 1000)
    size = org.path.stat().st_size
    room = shutil._ntuple_diskusage(10**12, 0, files_module.MIN_FREE_DISK_BYTES + size + 999)
    monkeypatch.setattr(files_module.shutil, "disk_usage", lambda _path: room)
    (tmp_path / "disk").mkdir()
    assert not org.backups(tmp_path / "disk").look()
    assert org.backups().look()  # links take no room


def test_a_backup_that_is_deleted_is_made_again_the_same_day(org):
    backups = org.backups()
    backups.look()
    (own(org) / days(29)[0]).unlink()
    assert backups.look() and copies(own(org)) == days(29)


def test_a_link_to_nothing_among_the_files_stops_no_backup(org):
    org.backups().look()
    (own(org) / "files" / "gone").symlink_to("/nowhere/at/all")
    org.day += timedelta(1)
    assert org.backups().look()


def test_backups_others_can_read_are_named_in_the_log(org, caplog):
    org.backups().look()
    own(org).chmod(0o755)
    org.day += timedelta(1)
    org.backups().look()
    assert "can be read by other users" in caplog.text


def test_zero_makes_none(client, tmp_path):
    assert client.get("/api/backups").json()["kept"] == 0
    assert not (tmp_path / "backups").exists()


def test_two_databases_whose_backups_lead_to_one_disk(org, tmp_path):
    disk = tmp_path / "disk"
    disk.mkdir()
    (org.path.parent / "backups").symlink_to(disk)
    assert org.backups().look()
    (tmp_path / "twin").mkdir()
    org.db.backup(tmp_path / "twin" / "orylunex.db")
    (tmp_path / "twin" / "backups").symlink_to(disk)
    twin = Org(tmp_path / "twin")
    try:
        assert not twin.backups().look()
    finally:
        twin.db.close()


def test_a_link_to_another_folder_beside_the_database_gets_copies(org):
    key = org.attach(b"hello")
    synced = org.path.parent / "Dropbox"
    synced.mkdir()
    (org.path.parent / "backups").symlink_to(synced)
    assert org.backups().look()
    assert not os.path.samefile(org.store.root / key, own(org) / "files" / key)


def test_a_folder_moved_today_gets_its_copies_today(org, tmp_path):
    key = org.attach(b"hello")
    org.backups().look()
    disk = tmp_path / "synced"
    (org.path.parent / "backups").rename(disk)
    backups = org.backups(disk)
    assert backups.look() and backups.status.missing_files == 0
    assert not os.path.samefile(org.store.root / key, own(org, disk) / "files" / key)


@pytest.mark.parametrize(("error", "goes"), [(errno.ENOTSUP, True), (errno.EIO, False)])
def test_a_disk_that_cannot_sync_is_no_failure_and_a_broken_one_is(org, tmp_path, monkeypatch, error, goes):
    org.attach(b"hello")
    disk = tmp_path / "disk"
    disk.mkdir()

    def refused(_file):
        raise OSError(error, "no")

    monkeypatch.setattr(os, "fsync", refused)
    assert org.backups(disk).look() is goes


def test_a_broken_memory_is_said_in_the_log(org, caplog):
    org.path.with_name("orylunex.db.backups").write_text("{")
    assert folder_module.folders_elsewhere(org.path) == [] and "cannot be read" in caplog.text
