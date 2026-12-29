"""Databases in files, with their attached files, for the tests of what copies and replaces them."""

import hashlib
import multiprocessing
import shutil
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from orylunex.attachments.storage import FileStore
from orylunex.backups.restore import Restore
from orylunex.core.db import Database
from orylunex.services import build_services

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class Org:
    """A database and its attached files, nobody using them between two steps of a test."""

    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder, self.path = folder, folder / "orylunex.db"
        self.store = FileStore(folder / "attachments")
        with closing(Database(self.path)):
            pass

    def add(self, title, *files):
        with closing(Database(self.path)) as db:
            task = build_services(db, self.store.root).tasks.add(title)
            keys = []
            for data in files:
                key = self.store.save(data)
                keys.append(key)
                with db.transaction() as conn:
                    conn.execute(
                        "INSERT INTO attachments"
                        " (task_id, filename, content_type, size, sha256, storage_key, created_at)"
                        " VALUES (?, 'plan.txt', 'text/plain', ?, ?, ?, '2026-12-01T00:00:00+00:00')",
                        (task.id, len(data), hashlib.sha256(data).hexdigest(), key),
                    )
        return keys

    def backup(self, folder):
        """As a daily one is: the database, and `files/` beside it."""
        folder.mkdir(parents=True)
        with closing(Database(self.path)) as db:
            db.backup(folder / "orylunex.daily-2026-12-20.db")
        if self.store.root.is_dir():
            shutil.copytree(self.store.root, folder / "files")
        return folder / "orylunex.daily-2026-12-20.db"

    def change(self, sql, *params):
        change(self.path, sql, *params)

    def restore(self, backup, now=NOW):
        work = Restore(self.path, self.store.root, now)
        work.remove_unfinished()
        try:
            plan = work.prepare(backup)
        except BaseException:
            work.cancel()
            raise
        return work.carry_out(plan)

    @property
    def names(self):
        return {p.name for p in self.folder.iterdir()} - {"attachments"}


def change(path, sql, *params):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(sql, params)


def read(path, sql):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


def titles(path):
    return [row[0] for row in read(path, "SELECT title FROM contents ORDER BY title")]


def _hold(path, opened, done):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("SELECT * FROM tasks").fetchall()
        opened.set()
        done.wait(30)


@contextmanager
def held_open(path):
    """Another process has the database open, as any program that uses SQLite."""
    spawn = multiprocessing.get_context("spawn")
    opened, done = spawn.Event(), spawn.Event()
    child = spawn.Process(target=_hold, args=(path, opened, done))
    child.start()
    assert opened.wait(30)
    try:
        yield
    finally:
        done.set()
        child.join()
