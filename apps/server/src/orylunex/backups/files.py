"""The attached files of a folder of backups, in `files/`: one of each, for all the copies of the database there. They
keep the names they have among the attachments, and like there never change."""

import errno
import hashlib
import os
import re
import shutil
from collections.abc import Callable, Iterable
from contextlib import suppress
from pathlib import Path

from orylunex.attachments.service import MIN_FREE_DISK_BYTES
from orylunex.attachments.storage import FileStore
from orylunex.backups.models import BackupError, StoppedError, StoredFile
from orylunex.core.files import FOLDER_MODE, write_private

UNFINISHED = ".part"


def check_room(folder: Path, needed: int) -> None:
    """The database and the uploads need some of the same disk, often."""
    if shutil.disk_usage(folder).free - needed < MIN_FREE_DISK_BYTES:
        raise BackupError(f"The disk of {folder} has not enough free space for it")


def sync(file: int) -> None:
    try:
        os.fsync(file)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):  # some network disks cannot
            raise


class SavedFiles:
    def __init__(self, folder: Path, attachments: FileStore, *, links: bool, stopping: Callable[[], bool]):
        """`links`: a hard link to the attachment will do, where the disk has them. It takes no space, but it is the
        same file: who changes one changes the other."""
        self._folder, self._attachments = folder, attachments
        self._links, self._stopping = links, stopping

    def lacking(self, files: Iterable[StoredFile]) -> list[StoredFile]:
        saved = self._saved()
        return [file for file in files if file.key not in saved or not self._is_whole(saved[file.key], file)]

    def _is_whole(self, saved: os.stat_result, file: StoredFile) -> bool:
        """By its size: what was compared once is not read again each day. A link that came here with a folder somebody
        moved is not enough where copies are wanted."""
        return saved.st_size == file.size and (self._links or saved.st_nlink <= 1)

    def _saved(self) -> dict[str, os.stat_result]:
        found = {}
        for name in os.listdir(self._folder) if self._folder.is_dir() else ():
            with suppress(FileNotFoundError):  # taken away meanwhile, or a link to nothing
                found[name] = (self._folder / name).stat()
        return found

    def room_for(self, files: Iterable[StoredFile]) -> int:
        """The bytes they will take, as far as that is known: links take none."""
        return 0 if self._links else sum(file.size for file in self.lacking(files))

    def add(self, files: Iterable[StoredFile]) -> None:
        """Those that are not there yet. One that is lost or damaged among the attachments is left out."""
        self._folder.mkdir(mode=FOLDER_MODE, exist_ok=True)  # never its parents: the disk may be gone
        self.replace(self.lacking(files))

    def replace(self, files: Iterable[StoredFile]) -> None:
        """Also those that are there, which somebody found damaged."""
        for file in files:
            if self._stopping():
                raise StoppedError
            self._add(file)

    def _add(self, file: StoredFile) -> None:
        try:
            original = self._attachments.file(file.key)
            data = original.read_bytes()
        except OSError:
            return
        if len(data) != file.size or hashlib.sha256(data).hexdigest() != file.sha256:
            return
        path = self._folder / file.key
        draft = path.with_name(file.key + UNFINISHED)
        draft.unlink(missing_ok=True)
        if self._links:
            try:
                os.link(original, draft)
                draft.replace(path)
                return
            except OSError:  # another disk, or one without links
                pass
        check_room(self._folder, file.size)
        write_private(draft, data)
        with draft.open("rb") as written:
            sync(written.fileno())  # before it gets its name: only its size is looked at later
        draft.replace(path)

    def remove_unfinished(self) -> None:
        for name in self._saved():
            if name.endswith(UNFINISHED):
                (self._folder / name).unlink(missing_ok=True)

    def keep_only(self, keys: set[str]) -> None:
        for name in self._saved():
            if self._stopping():
                return
            if re.fullmatch(r"[0-9a-f]{32}", name) and name not in keys:
                (self._folder / name).unlink(missing_ok=True)
