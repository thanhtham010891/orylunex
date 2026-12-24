"""How a transport opens the database. Never creates or upgrades the file:
`orylunex serve` does."""

from pathlib import Path
from typing import Protocol

from orylunex.core.db import Database


class ConnectionPolicy(Protocol):
    def database(self, write: bool) -> Database:
        """The connection to use, one that writes if `write`. May close the one it gave before."""
        ...

    def checking(self) -> Database:
        """The connection that only checks tokens. Used by one thread at a time, which may not be the one of the calls:
        `reset` leaves it alone."""
        ...

    def watching(self) -> Database:
        """The connection that only learns that somebody wrote (Database.data_version): it never writes itself. Used
        by one thread at a time."""
        ...

    def reset(self) -> None:
        """Forget the connection of the calls: the file was upgraded meanwhile."""
        ...

    def close(self) -> None: ...


class StdioPolicy:
    """One agent per process: the file is opened read-only while the agent has no role that writes, and opened again
    to write at the first request that finds one."""

    def __init__(self, path: Path):
        self._path = path
        self._db: Database | None = None
        self._writes = False

    def database(self, write: bool) -> Database:
        if self._db is None or (write and not self._writes):
            self.close()
            self._db = Database.open_existing(self._path, write=write)
            self._writes = write
        return self._db

    def checking(self) -> Database:
        return self.database(write=False)  # one agent, one call at a time: nothing to keep apart

    def watching(self) -> Database:
        return self.checking()

    def reset(self) -> None:
        self.close()

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None
            self._writes = False


class SharedPolicy:
    """Many agents per process: one connection that writes, used by one call at a time (assistant/server.py); a viewer
    is stopped by the checks of its role. Another, read-only, checks tokens while a call runs."""

    def __init__(self, path: Path):
        self._path = path
        self._db: Database | None = None
        self._checking: Database | None = None
        self._watching: Database | None = None

    def database(self, write: bool) -> Database:
        if self._db is None:
            self._db = Database.open_existing(self._path, write=True)
        return self._db

    def checking(self) -> Database:
        if self._checking is not None and not self._checking.up_to_date:
            self._checking.close()
            self._checking = None
        if self._checking is None:
            self._checking = Database.open_existing(self._path, write=False)
        return self._checking

    def watching(self) -> Database:
        if self._watching is None:
            self._watching = Database.open_existing(self._path, write=False)
        return self._watching

    def reset(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None

    def close(self) -> None:
        self.reset()
        if self._checking is not None:
            self._checking.close()
            self._checking = None
        if self._watching is not None:
            self._watching.close()
            self._watching = None
