"""When the database is busy: how long each wait lasts, and how a wait that ran out fails. Both SQLite's lock, held by
another connection, and this process's own writer and read connections fail the same way, so callers handle one
error."""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

# How long a connection waits for SQLite's lock held by another connection before it fails.
BUSY_TIMEOUT_MS = 5000
# How long a thread waits for this process's writer, or for a read connection, before it fails as SQLite does when its
# lock stays held ("database is locked"): one slow write never leaves the other requests waiting without end.
LOCK_WAIT_S = 10.0
# A job of many transactions in a row pauses this long once it wrote for that long (Turns). The pause is longer than the
# 0.1 seconds after which SQLite asks again for a lock: a shorter one can fall between two tries, many times in a row.
PAUSE_S = 0.11
WRITES_S = 0.4


class Lock(Protocol):
    """What `held` needs of a lock or a semaphore. `threading.RLock` is a function before Python 3.14, not a type."""

    def acquire(self, *, timeout: float) -> bool: ...

    def release(self) -> None: ...


@contextmanager
def held(lock: Lock, seconds: float) -> Iterator[None]:
    """Holds `lock` for the block; raises busy when it stays taken `seconds`."""
    if not lock.acquire(timeout=seconds):
        raise sqlite3.OperationalError("database is locked")
    try:
        yield
    finally:
        lock.release()


class Turns:
    """For a job of many short transactions, one after the other: another process (an agent's) that waits for the write
    lock asks for it again only now and then, and would find it taken by the next one each time, until its wait runs
    out. Call `rest` between two of them; a job that is soon done never pauses."""

    def __init__(self) -> None:
        self._since = time.monotonic()

    def rest(self) -> None:
        if time.monotonic() - self._since >= WRITES_S:
            time.sleep(PAUSE_S)
            self._since = time.monotonic()


def is_busy(exc: sqlite3.OperationalError) -> bool:
    """Whether SQLite failed because another connection held its lock past the wait."""
    return getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or "locked" in str(
        exc
    )
