"""Files and folders only this system user can read: the database, its folder and the attachments. What exists keeps its
mode: `orylunex serve` warns about one that others can read (cli.py)."""

import os
import stat
import sys
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

FOLDER_MODE = 0o700
FILE_MODE = 0o600
_OTHERS_READ = stat.S_IRGRP | stat.S_IROTH


def private_folder(path: Path) -> None:
    """Creates the folder, and its missing parents, for this user only."""
    missing = []
    folder = path
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for folder in reversed(missing):  # one by one: Path.mkdir(parents=True) gives the parents the default mode
        folder.mkdir(mode=FOLDER_MODE, exist_ok=True)


def private_file(path: Path) -> None:
    """Creates the file, empty, for this user only; one that exists is left as it is."""
    with suppress(FileExistsError):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE))


def write_private(path: Path, data: bytes) -> None:
    """A new file with these bytes, for this user only."""
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE), "wb") as file:
        file.write(data)


def give_to_owner_of(like: Path, paths: Iterable[Path]) -> None:
    """What root makes would else be closed to the user Orylunex runs as."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        owner = like.stat()
        for path in paths:
            with suppress(FileNotFoundError):
                os.chown(path, owner.st_uid, owner.st_gid, follow_symlinks=False)


def put_new(written: Path, path: Path) -> None:
    """Gives the finished file `written` the name `path`, whole or not at all; FileExistsError if there is one."""
    try:
        os.link(written, path)
    except FileExistsError:
        raise
    except OSError:  # FAT, exFAT and some network shares have no hard links: an empty file takes the name just before
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE))
        written.replace(path)


def why_no_database(db: Path) -> str | None:
    """Why no server can use this path; None when one can. A link to a drive that is not there must not end in a new,
    empty database where the drive would be."""
    if os.path.isdir(db):
        return f"{db} is a folder, not a database file"
    lost = os.path.islink(db) and not os.path.isdir(os.path.dirname(os.path.realpath(db)))
    if lost or any(os.path.islink(folder) and not os.path.isdir(folder) for folder in db.absolute().parents):
        return f"{db} is reached through a link to a folder that does not exist"
    return None


def lock_of(db: Path) -> Path:
    """The file `serve` locks for a database: next to the file itself, whatever links lead to it."""
    return Path(f"{os.path.realpath(db)}.lock")


def mcp_lock_of(db: Path) -> Path:
    """The file each `orylunex mcp` locks for a database, shared with the others: `serve` holds its own alone, and both
    must run at once. Who replaces the database takes the two."""
    return Path(f"{os.path.realpath(db)}.mcp.lock")


def take(path: Path, *, shared: bool = False) -> BinaryIO | None:
    """Locks the file `path`, made when missing, until what it returns is closed or this process ends, however it does.
    `shared`: together with others that say so. BlockingIOError: another process has it. None: it cannot be locked here
    (Windows, some network drives)."""
    if sys.platform == "win32":
        return None
    import fcntl

    try:
        private_folder(path.parent)
        private_file(path)
        file = path.open("rb")
    except OSError:
        return None  # what cannot be written here is said by whoever writes next
    try:
        fcntl.flock(file, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        raise
    except OSError:
        file.close()
        return None
    return file


# The bytes of a database file that every connection of SQLite to it holds a lock on, in the write-ahead mode from its
# first statement until it is closed (https://www.sqlite.org/src/file/src/os.h: SHARED_FIRST, SHARED_SIZE).
_SHARED_FIRST, _SHARED_SIZE = 0x40000002, 510


def opened_elsewhere(db: Path) -> bool | None:
    """Whether another process has the database open, whatever program and version it is; None when that cannot be told.
    Not while this process has it open: looking would end the locks of its own connections."""
    if sys.platform == "win32":
        return None
    import fcntl

    try:
        with db.open("r+b") as file:
            try:
                fcntl.lockf(file, fcntl.LOCK_EX | fcntl.LOCK_NB, _SHARED_SIZE, _SHARED_FIRST)
            except (BlockingIOError, PermissionError):  # the two answers POSIX allows
                return True
            return False
    except OSError:
        return None


def readable_by_others(path: Path) -> int | None:
    """The mode `path` should have, when its group or others can read it now; None when they cannot, or when there is
    nothing there."""
    try:
        mode = path.stat().st_mode
    except OSError:
        return None
    if not mode & _OTHERS_READ:
        return None
    return FOLDER_MODE if stat.S_ISDIR(mode) else FILE_MODE
