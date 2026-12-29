"""What `orylunex restore` (restore.py) does with single files and folders: copy them whole, compare them, and see to it
that they outlast a power cut."""

import hashlib
import os
import re
import shutil
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path

from orylunex.backups.files import check_room, sync
from orylunex.backups.models import StoredFile
from orylunex.core.files import write_private

LOGS = ("-wal", "-journal")  # what holds a part of the data, beside the database of a process that was killed
BESIDE = (*LOGS, "-shm")
KEY = re.compile(r"[0-9a-f]{32}")


def logs_of(database: Path) -> list[Path]:
    return [path for path in (Path(f"{database}{ending}") for ending in LOGS) if path.is_file()]


def copy_whole(database: Path, copy: Path) -> None:
    """With its log, if there is one, which is a part of the data. The database is not opened: SQLite would write
    beside it. The copy must not be there yet, not even as a link that leads elsewhere."""
    parts = [(database, copy), *((log, Path(f"{copy}{str(log)[len(str(database)) :]}")) for log in logs_of(database))]
    check_room(copy.parent, sum(source.stat().st_size for source, _ in parts))
    for source, target in parts:
        write_private(target, b"")
        shutil.copyfile(source, target)


def give_to_owner_of(like: Path, paths: Iterable[Path]) -> None:
    """What root makes would else be closed to the user Orylunex runs as."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        owner = like.stat()
        for path in paths:
            with suppress(FileNotFoundError):
                os.chown(path, owner.st_uid, owner.st_gid, follow_symlinks=False)


def not_in(folder: Path, files: Iterable[StoredFile], *, look: bool = True) -> list[StoredFile]:
    """Those that are not there, or have another size. `look`: or another content. A key that is none is never there:
    the file of a stranger could name any place."""

    def is_there(file: StoredFile) -> bool:
        if not KEY.fullmatch(file.key):
            return False
        try:
            path = folder / file.key
            if path.stat().st_size != file.size:
                return False
            if not look:
                return True
            with path.open("rb") as opened:
                return hashlib.file_digest(opened, "sha256").hexdigest() == file.sha256
        except OSError:
            return False

    return [file for file in files if not is_there(file)]


def is_in_place(path: Path, original: Path) -> bool:
    """Whether nothing is lost without `path`: it is a second name of the original, or a copy of it, perhaps not a whole
    one."""
    try:
        if is_same_entry(path, original):
            return False
        if path.samefile(original):
            return True
        with path.open("rb") as one, original.open("rb") as other:
            while part := one.read(1 << 20):
                if other.read(len(part)) != part:
                    return False
        return True
    except OSError:
        return False


def is_same_entry(path: Path, original: Path) -> bool:
    """Whether a link leads from `original` to `path`, so that there is one file with one name."""
    real = Path(os.path.realpath(original))
    return real.exists() and real.name == path.name and real.parent.samefile(path.parent)


def nearest(folder: Path) -> Path:
    """The folder, or the one it will be made in."""
    return next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())


def sync_file(path: Path) -> None:
    with path.open("r+b") as file:
        sync(file.fileno())


def sync_folder(folder: Path) -> None:
    """So that the names in it outlast a power cut."""
    with suppress(OSError):  # not every system lets a folder be opened
        opened = os.open(folder, os.O_RDONLY)
        try:
            sync(opened)
        finally:
            os.close(opened)
