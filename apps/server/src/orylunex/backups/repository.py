"""What a backup reads: of the database that is served, and of the copies made of one. And what is changed in a copy
that takes the place of the database."""

import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from orylunex.backups.models import BackupError, CopyFacts, StoredFile
from orylunex.core.db import Database, open_copy
from orylunex.core.migrations import APPLICATION_ID
from orylunex.core.repository import utc_iso

MARK = re.compile("orylunex_([0-9a-f]{12})")
FILES = "SELECT storage_key, size, sha256 FROM attachments"


class BackupRepository:
    def __init__(self, db: Database):
        self._db = db

    def mark(self) -> str:
        """12 random hex characters this database got when it was made: its copies have the same. It names a folder,
        and a backup of a stranger could hold anything."""
        cookie = str(self._db.query("SELECT cookie FROM org")[0][0])
        found = MARK.fullmatch(cookie)
        if found is None:
            raise BackupError("The database has no mark that can name the folder of its backups")
        return found[1]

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


def form_of_copy(path: Path) -> tuple[int, int]:
    """Which app made a database, and the number of its form."""
    with closing(open_copy(path)) as conn:
        app: int = conn.execute("PRAGMA application_id").fetchone()[0]
        form: int = conn.execute("PRAGMA user_version").fetchone()[0]
        return app, form


def facts_of_copy(path: Path) -> CopyFacts | None:
    """What a copy says of itself, whatever version made it; None when it cannot be read. What is only in a write-ahead
    log beside it is not seen."""
    try:
        with closing(open_copy(path)) as conn:
            newest = conn.execute("SELECT created_at FROM events ORDER BY id DESC LIMIT 1").fetchone()
            files = conn.execute("SELECT storage_key, size, sha256, filename, task_id FROM attachments ORDER BY id")
            return CopyFacts(
                schema=conn.execute("PRAGMA user_version").fetchone()[0],
                newest=datetime.fromisoformat(newest[0]) if newest else None,
                files={StoredFile(*row[:3]): f"{row[3]} of task {row[4]}" for row in files},
                last_ids=dict(conn.execute("SELECT name, seq FROM sqlite_sequence").fetchall()),
                copies=_copies(conn),
            )
    except (OSError, ValueError, sqlite3.Error):
        return None


def _copies(conn: sqlite3.Connection) -> dict[tuple[str, int], str]:
    """Nothing of a schema without orbits."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'orbits'").fetchone():
        return {}
    found = conn.execute("SELECT cookie, project_id, copy FROM org, orbits").fetchall()
    return {(str(mark), project): copy for mark, project, copy in found}


def make_ready(copy: Database, now: datetime, before: CopyFacts | None) -> None:
    """Changes a copy that takes the place of the database `before`. It may have an older schema, so some tables may not
    be there."""
    at = utc_iso(now)
    with copy.transaction() as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        # Else a sign-in that was ended, or a link that was used, works again.
        for name in {"sessions", "session_tokens", "orbit_tokens"} & tables:
            conn.execute(f"DELETE FROM {name}")
        if "orbits" in tables:  # nobody pressed Start on what comes back
            conn.execute("UPDATE orbits SET wanted = 0, reason = 'restored', about = '{}' WHERE wanted = 1")
        if "orbits" in tables and before:
            # Else an orbit does not know its own folder any more, with the code that is only there.
            conn.executemany(
                "INSERT INTO orbits (project_id, copy, wanted, text, version, changed_at)"
                " SELECT p.id, ?, 0, '', 0, ? FROM projects p, org WHERE org.cookie = ? AND p.id = ?"
                " ON CONFLICT (project_id) DO UPDATE SET copy = excluded.copy",
                [(name, at, *of) for of, name in before.copies.items()],
            )
        if "orbit_questions" in tables:  # its repository went on since, and the team asks again
            conn.execute("DELETE FROM orbit_questions WHERE settled = 0")
        if "links" in tables:
            conn.execute("UPDATE links SET withdrawn_at = ? WHERE used_at IS NULL AND withdrawn_at IS NULL", (at,))
        # Else the first start deletes for good what was in the trash too long by today.
        for name in ("tasks", "schedules"):
            conn.execute(f"UPDATE {name} SET deleted_at = ? WHERE deleted_at IS NOT NULL", (at,))
        # Else a new task gets the number of one that is gone, and an agent goes on with that one's branch.
        for name, last in (before.last_ids if before else {}).items():
            if name in tables:
                done = conn.execute("UPDATE sqlite_sequence SET seq = max(seq, ?) WHERE name = ?", (last, name))
                if not done.rowcount:
                    conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, last))
