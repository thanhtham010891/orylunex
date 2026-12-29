"""The copy `orylunex upgrade` makes: beside the daily ones, with the attached files too, also when none are made daily.
No `serve` runs meanwhile."""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from orylunex.attachments.storage import FileStore
from orylunex.backups.copies import Copies
from orylunex.backups.files import SavedFiles, check_room
from orylunex.backups.folder import BackupFolder
from orylunex.backups.repository import BackupRepository, files_of_copy
from orylunex.backups.service import files_in
from orylunex.core.db import Database


class CopyBeforeUpgrade:
    """Every method raises BackupError, or what the database or the disk says, when there can be no copy."""

    def __init__(self, folder: BackupFolder, attachments: FileStore):
        self._folder, self._attachments = folder, attachments

    @contextmanager
    def _opened(self) -> Iterator[tuple[Database, Path, SavedFiles]]:
        with closing(Database.open_existing(self._folder.database, write=False)) as db:
            own = self._folder.open(BackupRepository(db).mark())
            files = files_in(self._folder, own, self._attachments)
            check_room(own, self._folder.database.stat().st_size + files.room_for(BackupRepository(db).files()))
            yield db, own, files

    def check(self) -> Path:
        """The folder of the copy. `serve` may run: this is said before it is stopped."""
        with self._opened() as (_, own, _files):
            return own

    def make(self, version: str, day: date, notify: Callable[[int], None]) -> Path:
        """`notify` gets how many attached files the copy names and lacks, as they are lost or damaged."""
        with self._opened() as (db, own, files):
            copies = Copies(own, self._folder.database.stem)
            copies.remove_unfinished()
            path = copies.before_upgrade(version, day)
            copies.write(db, path, files.add)
            missing = len(files.lacking(files_of_copy(path) or []))
        if missing:
            notify(missing)
        return path
