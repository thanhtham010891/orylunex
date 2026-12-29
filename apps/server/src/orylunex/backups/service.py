"""Makes the backup of today when there is none, and knows how that went."""

import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path

from orylunex.attachments.storage import FileStore
from orylunex.backups.copies import Copies
from orylunex.backups.files import SavedFiles, check_room
from orylunex.backups.folder import BackupFolder
from orylunex.backups.models import BackupError, BackupStatus, StoppedError
from orylunex.backups.repository import BackupRepository
from orylunex.core.db import Database, DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.files import readable_by_others

log = logging.getLogger("orylunex.backups")

FILES = "files"
UNKNOWN = "Something went wrong that Orylunex does not know. The log of the server says where"


def files_in(
    folder: BackupFolder, own: Path, attachments: FileStore, stopping: Callable[[], bool] = lambda: False
) -> SavedFiles:
    """The attached files of the backups in `own`, which `folder` opened."""
    # A link is the same file: only where nothing but this machine's backups is, not in a folder that is synced.
    links = not folder.chosen and own.resolve() == folder.database.parent / "backups" / own.name
    return SavedFiles(own / FILES, attachments, links=links, stopping=stopping)


class BackupService:
    """Works in a thread of its own (daily.py), with a connection of its own: through the server's, every write would
    wait until the database is copied."""

    def __init__(self, folder: BackupFolder, attachments: FileStore, today: Callable[[], date], kept: int):
        self._folder, self._attachments, self._today = folder, attachments, today
        self._status = BackupStatus(kept, folder.parent)
        self._made: Path | None = None  # the newest: looked for each time, as it may be deleted or its disk unplugged
        self._warned = False

    @property
    def status(self) -> BackupStatus:
        return self._status

    def look(self, stopping: Callable[[], bool] = lambda: False) -> bool:
        """Makes the backup of today, unless there is one. False: it failed, which `status` and the log say."""
        try:
            today = self._today()
            there = self._made is not None and self._made.is_file()
            if self._status.latest != today or self._status.problem or not there:
                self._look(today, stopping)
        except StoppedError:
            return True
        except (BackupError, DatabaseNotReadyError, IncompatibleDatabaseError) as exc:
            return self._failed(str(exc))
        except OSError as exc:
            where = f"{exc.filename}: " if exc.filename else ""
            return self._failed(f"{where}{exc.strerror or type(exc).__name__}")
        except sqlite3.Error as exc:
            # Its name, not its words, which can quote what people wrote (SQLITE_FULL: the disk is full).
            name = getattr(exc, "sqlite_errorname", None) or type(exc).__name__
            return self._failed(f"The database could not be copied ({name})")
        except Exception:
            log.exception("the backup failed")
            return self._failed(UNKNOWN)
        return True

    def _failed(self, problem: str) -> bool:
        log.warning("There is no backup of today: %s", problem)
        self._status = replace(self._status, problem=problem)
        return False

    def _look(self, today: date, stopping: Callable[[], bool]) -> None:
        database = self._folder.database
        with closing(Database.open_existing(database, write=False)) as db:
            source = BackupRepository(db)
            own = self._folder.open(source.mark())
            self._status = replace(self._status, folder=own)
            self._warn_if_exposed(own)
            copies = Copies(own, database.stem)
            files = files_in(self._folder, own, self._attachments, stopping)
            made = copies.of(today)
            if made is None:
                self._status = replace(
                    self._status, latest=max((c.day for c in copies.daily() if c.day < today), default=None)
                )
                copies.remove_unfinished()
                files.remove_unfinished()
                size, now = database.stat().st_size, source.files()
                check_room(own, size + files.room_for(now))  # said before gigabytes are copied
                # Those of now first, as some may be deleted meanwhile; then those that came while it was copied.
                files.add(now)
                check_room(own, size)
                copies.write(db, copies.path(today), files.add)
                made = copies.of(today)
                if made is None:
                    raise BackupError(f"{copies.path(today)} was made, and cannot be read")
                log.info("Made the backup of %s", today)
                self._clean(copies, files, today)
        if files.lacking(made.files):  # the folder was moved here with links, or a file is there again
            files.add(made.files)
        missing = len(files.lacking(made.files))
        if missing:
            log.warning("The backup of %s lacks %d attached files, which are lost or damaged", today, missing)
        self._made = made.path
        self._status = replace(self._status, latest=today, missing_files=missing, problem=None)

    def _clean(self, copies: Copies, files: SavedFiles, today: date) -> None:
        """Only after a new backup: what cannot be deleted is no reason to say that there is none."""
        try:
            for path in copies.remove_old(today, self._status.kept):
                log.warning("%s is of a day to come: it is neither counted nor deleted", path)
            names = copies.names()
            if names is None:
                log.warning("A copy in the folder of the backups cannot be read: no attached file is removed there")
            else:
                files.keep_only(names)
        except OSError as exc:
            log.warning("Old backups could not be deleted: %s", exc.strerror)

    def _warn_if_exposed(self, own: Path) -> None:
        if not self._warned and readable_by_others(own) is not None:
            log.warning("The backups in %s can be read by other users of this machine", own)
        self._warned = True
