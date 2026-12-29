import glob
import os
import queue
import secrets
import sqlite3
import stat
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from itertools import count
from pathlib import Path
from typing import Any

from orylunex.core.busy import BUSY_TIMEOUT_MS, LOCK_WAIT_S, held, is_busy
from orylunex.core.files import private_file, private_folder, put_new
from orylunex.core.migrations import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION
from orylunex.core.sqlfuncs import add_functions, count_rows

# The page cache of each connection, SQLite's default being 2 MB: enough for the pages that a search or a sort of the
# org's texts reads twice. No larger: a commit empties the caches of the other connections, and filling 64 MB again
# made a search after a write slower than with 2 MB (measured on 10,000 tasks).
CACHE_KIB = 8 * 1024


class IncompatibleDatabaseError(RuntimeError):
    """The file was created by another version of the schema. It is never changed or deleted."""


class DatabaseNotReadyError(RuntimeError):
    """The file is missing, or its schema is older than this version's: `orylunex serve` creates or upgrades it."""


def _check_compatible(conn: sqlite3.Connection, path: Path | str) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    application_id = conn.execute("PRAGMA application_id").fetchone()[0]
    if version == 0:
        # An empty file is fine; a file with tables but no version is someone else's database.
        tables = conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
        if tables == 0:
            return
    if application_id != APPLICATION_ID:
        raise IncompatibleDatabaseError(
            f"{path} was created by an earlier development version of Orylunex and cannot be opened."
            " To start a new database, move it away together with its -wal and -shm files, and its attachments"
            " folder, whose files only it knows."
        )
    if version > SCHEMA_VERSION:
        raise IncompatibleDatabaseError(
            f"{path} was created by a newer version of Orylunex (schema {version}, this version knows"
            f" {SCHEMA_VERSION})."
        )


def open_copy(path: Path) -> sqlite3.Connection:
    # For a file nobody writes, such as a backup, of any version. SQLite writes nothing beside it either.
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)


class Database:
    """A single SQLite connection shared by the repositories, guarded by a lock. A transaction holds the lock until
    it ends, so it is also the writer lock of the file within this process: a second writer waits for the first
    instead of spinning on SQLite's busy timeout, and no other thread reads what it has not committed."""

    @classmethod
    def open_existing(cls, path: Path, write: bool, *, older: bool = False) -> "Database":
        """Open a file that another process may be serving, for a process that must not create or upgrade it. Without
        `write`, SQLite itself refuses every change. `older`: also one of an earlier schema, left at it, only to copy
        it: the repositories know the latest schema alone."""
        if not path.is_file():
            raise DatabaseNotReadyError(f"There is no database at {path}")
        uri = f"{path.resolve().as_uri()}?mode=ro"
        probe = sqlite3.connect(uri, uri=True)
        try:
            version = probe.execute("PRAGMA user_version").fetchone()[0]
        finally:
            probe.close()
        if version < (1 if older else SCHEMA_VERSION):
            raise DatabaseNotReadyError(f"{path} has not been upgraded to this version of Orylunex")
        db = cls(path, migrate=False)  # a newer file, or another app's, is refused here
        db._owns_file = False  # a server may have it open: closing leaves its write-ahead log to it
        if not write:
            db._conn.execute("PRAGMA query_only = ON")
            db._writes = False
        return db

    @classmethod
    def check_file(cls, path: Path) -> None:
        """Raise IncompatibleDatabaseError if `path` holds a database this version cannot open; read only, so a
        refused file stays untouched. A missing or empty file passes: the app creates its schema."""
        if not path.is_file():
            return
        probe = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            _check_compatible(probe, path)
        finally:
            probe.close()

    @classmethod
    def upgrade_file(cls, path: Path) -> Path | None:
        """Upgrade `path` if its schema is an earlier one; the copy made before (`migrate`), or None when there was
        nothing to upgrade. Raises what `check_file`, the copy and the migrations do."""
        cls.check_file(path)
        if not path.is_file():
            return None
        db = cls(path, migrate=False)
        try:
            return db.migrate() if db.version else None  # an empty file is the app's to fill
        finally:
            db.close()

    @property
    def up_to_date(self) -> bool:
        """Whether the file still has the schema of this version: another process can upgrade it meanwhile."""
        return self.version == SCHEMA_VERSION

    def __init__(self, path: Path | str = ":memory:", read_connections: int = 0, *, migrate: bool = True):
        """`read_connections`: at most that many read-only connections, for reads outside a transaction, so that they
        run in parallel with each other and with the writer (WAL). 0, and any `:memory:` database, read through the
        writer's connection, except in a `snapshot` of a file."""
        if str(path) != ":memory:":
            private_folder(Path(path).parent)
            private_file(Path(path))  # SQLite gives its -wal and -shm files the same mode
        self._conn = sqlite3.connect(
            Path(path).resolve().as_uri() if str(path) != ":memory:" else ":memory:",
            uri=True,
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self.lock_wait = LOCK_WAIT_S  # seconds (core/busy.py)
        self._depth = 0  # nesting level of transaction()
        self._owner: int | None = None  # the thread inside the transaction, if any
        # Called when the outermost transaction commits; each with the level that registered it (on_commit).
        self._after_commit: list[tuple[int, Callable[[], None]]] = []
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute(f"PRAGMA cache_size = -{CACHE_KIB}")  # negative: in KiB, not in pages
        add_functions(self._conn)
        self._on_file = str(path) != ":memory:"
        self._owns_file = self._on_file
        self._writes = True
        self._path = Path(path)
        self._progress: tuple[Callable[[], int] | None, int] = (None, 0)
        self._read_slots = threading.BoundedSemaphore(read_connections) if self._on_file and read_connections else None
        self._readers: queue.LifoQueue[sqlite3.Connection] = queue.LifoQueue()
        self._snapshots = threading.local()  # `reader`: the read connection of this thread's snapshot(), if any
        try:
            _check_compatible(self._conn, path)
            if self._on_file:
                self._use_wal()
            if migrate:
                self.migrate()
        except BaseException:
            self._conn.close()
            raise

    def _use_wal(self) -> None:
        """Write-ahead log: readers do not wait for the writer.
        `synchronous=FULL` keeps the last commits on power loss. Set only on a file this app owns (after
        `_check_compatible`), as it changes the file. A plain copy of the file is then safe only while no server
        has it open: use `backup` instead."""
        mode = self._conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if mode != "wal":
            raise sqlite3.OperationalError(f"Cannot use the write-ahead log: journal mode is {mode}")
        self._conn.execute("PRAGMA synchronous = FULL")
        self._conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")

    @property
    def data_version(self) -> int:
        """A number that moves when another connection, of any process, commits a change; not when this one does."""
        with held(self._lock, self.lock_wait):
            version: int = self._conn.execute("PRAGMA data_version").fetchone()[0]
        return version

    @property
    def version(self) -> int:
        with held(self._lock, self.lock_wait):  # as every statement: two threads at once on a connection may hang
            version: int = self._conn.execute("PRAGMA user_version").fetchone()[0]
        return version

    def migrate(self) -> Path | None:
        """Apply the missing migrations. A file that holds data is copied first, and not touched when it cannot be:
        gives that copy. When no migration was applied the file is as it was, and the copy goes: a server that is
        started again and again does not fill the disk with them."""
        with self._lock:
            before = self.version
            if before >= SCHEMA_VERSION:
                return None
            # What an upgrade that was killed left of its copy: as large as the database.
            for partial in self._path.parent.glob(f".{glob.escape(self._path.stem)}.schema-*.partial"):
                partial.unlink(missing_ok=True)
            copy = self._copy_beside(before) if self._on_file and before else None
            try:
                self._apply_migrations()
            except BaseException:
                if copy is not None and self.version == before:
                    copy.unlink(missing_ok=True)
                raise
            return copy

    def _copy_beside(self, version: int) -> Path:
        """A copy next to the file, named by its schema: `orylunex.schema-24.db`, then `orylunex.schema-24-2.db`."""
        for number in count(1):
            again = f"-{number}" if number > 1 else ""
            copy = self._path.with_name(f"{self._path.stem}.schema-{version}{again}{self._path.suffix}")
            try:
                self.backup(copy)
            except FileExistsError:
                continue
            return copy
        raise AssertionError("count() does not end")

    def _apply_migrations(self) -> None:
        """Each missing migration in its own transaction.

        Foreign keys are off while a migration runs, so that it can rebuild a table other tables refer to
        (with them on, dropping the old table would cascade to the rows that refer to it). The references
        are checked before the migration commits."""
        self._conn.execute("PRAGMA foreign_keys = OFF")
        try:
            for number in range(self.version + 1, SCHEMA_VERSION + 1):
                # Migration and version bump commit together, or not at all.
                try:
                    self._conn.executescript(f"BEGIN;\n{MIGRATIONS[number - 1]}")
                    broken = self._conn.execute("PRAGMA foreign_key_check").fetchall()
                    if broken:
                        raise sqlite3.IntegrityError(
                            f"Migration {number} breaks {len(broken)} reference(s), first in table {broken[0][0]}"
                        )
                    self._conn.execute(f"PRAGMA user_version = {number}")
                    self._conn.execute("COMMIT")
                except sqlite3.Error:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise
        finally:
            self._conn.execute("PRAGMA foreign_keys = ON")

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Run one statement and return its rows. Outside a transaction of this thread, and with read connections, it
        runs on one of them (read only): it does not wait for the writer and sees what is committed. Inside one, it
        runs on the writer's connection and sees what this transaction wrote."""
        pinned: sqlite3.Connection | None = getattr(self._snapshots, "reader", None)
        if pinned is not None and self._owner != threading.get_ident():
            rows = pinned.execute(sql, params).fetchall()
        elif self._read_slots is not None and self._owner != threading.get_ident():
            rows = self._read(self._read_slots, sql, params)
        else:
            with held(self._lock, self.lock_wait):
                rows = self._conn.execute(sql, params).fetchall()
        count_rows(len(rows))
        return rows

    def _read(self, slots: threading.BoundedSemaphore, sql: str, params: tuple[Any, ...]) -> list[sqlite3.Row]:
        with held(slots, self.lock_wait):  # the cap: past it a read waits for a free connection
            try:
                conn = self._readers.get_nowait()
            except queue.Empty:
                conn = self._open_reader()
            try:
                conn.set_progress_handler(*self._progress)
                return conn.execute(sql, params).fetchall()
            finally:
                self._readers.put(conn)

    @contextmanager
    def snapshot(self) -> Iterator[None]:
        """Run several reads of this thread on one state of the database: a write committed between two of them is
        seen by none, so what one read found is still there for the next. The reads share a read transaction on a
        read-only connection: another process may write the file meanwhile, and no lock of this one holds it back.
        Without `read_connections`, one is opened for the snapshots, and this process's writes wait. Inside a
        transaction, or another snapshot, nothing changes: the reads already share one state."""
        if getattr(self._snapshots, "reader", None) is not None or self._owner == threading.get_ident():
            yield
            return
        if not self._on_file:  # in memory: this connection is the only one
            with held(self._lock, self.lock_wait):
                yield
            return
        with held(self._lock if self._read_slots is None else self._read_slots, self.lock_wait):
            try:
                conn = self._readers.get_nowait()
            except queue.Empty:
                conn = self._open_reader()
            try:
                conn.set_progress_handler(*self._progress)
                conn.execute("BEGIN")
                self._snapshots.reader = conn
                try:
                    yield
                finally:
                    self._snapshots.reader = None
                    conn.execute("ROLLBACK")  # it wrote nothing: ending the read transaction is all
            finally:
                self._readers.put(conn)

    def _open_reader(self) -> sqlite3.Connection:
        uri = f"{self._path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        conn.execute(f"PRAGMA cache_size = -{CACHE_KIB}")
        add_functions(conn)
        return conn

    def set_progress_handler(self, handler: Callable[[], int] | None, steps: int) -> None:
        """Call `handler` every `steps` virtual machine instructions, on every connection (tests use it to measure
        work)."""
        with self._lock:
            self._progress = (handler, steps)
            self._conn.set_progress_handler(handler, steps)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run several statements atomically; rolls back if the block raises.

        The outermost block starts with BEGIN IMMEDIATE: it takes SQLite's write lock at once, so a block that
        reads, checks, then writes never fails half way with "database is locked" because another connection
        wrote in between. Transactions nest: an inner block runs
        in a SAVEPOINT, so services can combine several repository writes (e.g. an update and its history
        event) into one unit.
        """
        with held(self._lock, self.lock_wait):
            savepoint = f"sp_{self._depth}"
            self._conn.execute("BEGIN IMMEDIATE" if self._depth == 0 else f"SAVEPOINT {savepoint}")
            self._depth += 1
            self._owner = threading.get_ident()
            try:
                yield self._conn
            except BaseException:
                self._depth -= 1
                try:
                    # SQLite may have rolled the whole transaction back by itself (an interrupt, a full disk, an I/O
                    # error): rolling back again would fail and hide the error that got us here.
                    if self._conn.in_transaction:
                        if self._depth == 0:
                            self._conn.execute("ROLLBACK")
                        else:
                            self._conn.execute(f"ROLLBACK TO {savepoint}")
                            self._conn.execute(f"RELEASE {savepoint}")
                finally:
                    if self._depth == 0:
                        self._owner = None
                        self._after_commit.clear()
                    else:
                        self._after_commit = [(level, f) for level, f in self._after_commit if level <= self._depth]
                raise
            self._depth -= 1
            if self._depth > 0:
                self._conn.execute(f"RELEASE {savepoint}")
                return
            self._owner = None
            try:
                self._conn.execute("COMMIT")
            except BaseException:
                # COMMIT itself failed (a full disk, an I/O error, a deferred foreign key): undo the transaction, or
                # the shared connection would stay in it and every later write would fail.
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                self._after_commit.clear()
                raise
            callbacks, self._after_commit = self._after_commit, []
            for _, callback in callbacks:
                callback()

    @property
    def writes(self) -> bool:
        """False for a file opened read-only (open_existing without `write`): SQLite refuses every change."""
        return self._writes

    @contextmanager
    def try_write(self, wait_ms: int = 250) -> Iterator[sqlite3.Connection | None]:
        """A short write transaction for bookkeeping: None (and nothing written) when this database is read-only, or
        when the write lock is not free within `wait_ms`. Never raises for the lock; the block's own errors are
        raised, and roll it back. Never inside another transaction: bookkeeping is never part of a call's own work."""
        if not self._writes:
            yield None
            return
        if not self._lock.acquire(timeout=wait_ms / 1000):  # this process's writer is busy: as SQLite's lock
            yield None
            return
        try:
            if self._depth:
                raise RuntimeError("try_write runs outside every transaction")
            # The connection is this process's alone and the lock is held: no other statement waits this short.
            self._conn.execute(f"PRAGMA busy_timeout = {int(wait_ms)}")
            try:
                with ExitStack() as stack:
                    conn: sqlite3.Connection | None
                    try:
                        conn = stack.enter_context(self.transaction())
                    except sqlite3.OperationalError as exc:
                        if not is_busy(exc):
                            raise
                        conn = None
                    yield conn
            finally:
                self._conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        finally:
            self._lock.release()

    def on_commit(self, callback: Callable[[], None]) -> None:
        """Run `callback` once the outermost transaction commits (at once outside a transaction); never if it, or
        the savepoint that registered it, rolls back. For state kept outside the database, such as a cache."""
        with self._lock:
            if self._depth == 0:
                callback()
            else:
                self._after_commit.append((self._depth, callback))

    def backup(self, destination: Path | str) -> None:
        """Copy the database, committed writes still in the write-ahead log included, to a new file with SQLite's
        backup API. It runs while the server runs; a plain copy of the `.db` file could miss committed data.

        The copy is written beside `destination` under a temporary name, checked, then linked to it: it appears whole or
        not at all, and replaces no file (FileExistsError). Its folder must exist: it may be on an unplugged disk."""
        target_path = Path(destination)
        if target_path.exists():
            raise FileExistsError(f"{target_path} exists already")
        partial = target_path.with_name(f".{target_path.name}.{secrets.token_hex(4)}.partial")
        try:
            # Created private, then given the source's permissions: the copy holds the same data.
            os.close(os.open(partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            if self._on_file:
                with suppress(PermissionError):  # a disk without permissions
                    os.chmod(partial, stat.S_IMODE(self._path.stat().st_mode))
            target = sqlite3.connect(str(partial))
            try:
                with self._lock:
                    self._conn.backup(target)
                check = target.execute("PRAGMA integrity_check").fetchall()
                if check != [("ok",)]:
                    raise sqlite3.DatabaseError(f"The copy failed its integrity check: {check[0][0]}")
            finally:
                target.close()
            put_new(partial, target_path)
        finally:
            partial.unlink(missing_ok=True)

    def close(self) -> None:
        """Close the connection, after moving the write-ahead log into the file (the `-wal` file is left empty). A
        database from open_existing does not: a server may be using the file, and its log is the server's to move."""
        while True:
            try:
                self._readers.get_nowait().close()
            except queue.Empty:
                break
        with self._lock:
            if self._owns_file:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._conn.close()
