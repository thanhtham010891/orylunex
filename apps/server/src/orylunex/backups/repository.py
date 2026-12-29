"""What a backup reads: of the database that is served, and of the copies made of one."""

import sqlite3
from contextlib import closing
from pathlib import Path

from orylunex.backups.models import StoredFile
from orylunex.core.db import Database, open_copy
from orylunex.core.migrations import APPLICATION_ID

FILES = "SELECT storage_key, size, sha256 FROM attachments"


class BackupRepository:
    def __init__(self, db: Database):
        self._db = db

    def mark(self) -> str:
        """12 random hex characters this database got when it was made: its copies have the same."""
        cookie: str = self._db.query("SELECT cookie FROM org")[0][0]
        return cookie.removeprefix("orylunex_")

    def files(self) -> list[StoredFile]:
        return [StoredFile(*row) for row in self._db.query(FILES)]


def files_of_copy(path: Path) -> list[StoredFile] | None:
    """The attached files a copy names, whatever version made it; None when it cannot be read as one."""
    try:
        with closing(open_copy(path)) as conn:
            if conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
                return None
            return [StoredFile(*row) for row in conn.execute(FILES)]
    except (OSError, sqlite3.Error):
        return None
