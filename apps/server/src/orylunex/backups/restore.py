"""Puts a backup in the place of the database (`orylunex restore`). Nothing else may use the database meanwhile: the
caller sees to that.

A power cut at any moment must leave a whole database under its name, as `serve` makes an empty one where there is none.
So the backup is copied beside it and made ready, the data of now is kept in a folder of its own, and only then the copy
takes the place, in one step. Until the person said yes, the data of now is only read."""

import glob
import os
import shutil
import signal
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime
from itertools import count
from pathlib import Path

from orylunex.attachments.storage import FileStore
from orylunex.backups.copies import HEADER, SUFFIX
from orylunex.backups.files import SavedFiles, check_room
from orylunex.backups.models import BackupError, CopyFacts, HalfDoneError, StoredFile
from orylunex.backups.repository import facts_of_copy, form_of_copy, make_ready
from orylunex.backups.restore_files import (
    BESIDE,
    KEY,
    copy_whole,
    give_to_owner_of,
    is_in_place,
    is_same_entry,
    logs_of,
    nearest,
    not_in,
    sync_file,
    sync_folder,
)
from orylunex.backups.service import FILES
from orylunex.core.db import Database, IncompatibleDatabaseError
from orylunex.core.files import FOLDER_MODE, opened_elsewhere, private_file, private_folder
from orylunex.core.migrations import APPLICATION_ID, SCHEMA_VERSION


@dataclass(frozen=True)
class Plan:
    """What a restore will do, for the person who is asked."""

    backup: Path
    of_backup: CopyFacts
    there: bool
    """Whether there is data now."""
    of_now: CopyFacts | None
    """None: there is none, or it cannot be read."""
    found: dict[Path, list[StoredFile]] = field(default_factory=dict)
    """The files to add, by the folder that has them."""
    lost: list[StoredFile] = field(default_factory=list)
    """Those the backup names and nobody has."""
    gone: int = 0
    """How many files the data of now names that are not there: their disk may be missing."""


@dataclass(frozen=True)
class Restored:
    aside: Path | None
    """The folder with the data of before, which is a backup itself. None: there was none."""
    lost: list[StoredFile]


class Restore:
    def __init__(self, db_path: Path, files_dir: Path, now: datetime):
        self.database = Path(os.path.realpath(db_path))
        self.files_dir = files_dir
        self._now = now
        self._folder, self._stem = self.database.parent, self.database.stem
        self._draft = self._folder / f".{self.database.name}.restoring"
        self.done: Restored | None = None
        """From the moment the backup is in place, whatever happens then."""
        self._adding = False

    def remove_unfinished(self) -> tuple[bool, list[Path]]:
        """What a restore that was killed left, which had not replaced the database: whether there was anything, and the
        folders that hold what is nowhere else any more. Those stay."""
        scratch = Path(f"{self._draft}.now")
        found = [p for base in (self._draft, scratch) for p in (base, *self._beside(base)) if os.path.lexists(p)]
        for path in found:
            path.unlink()
        name = f"{glob.escape(self._stem)}.before-restore-*"
        for path in list(self._folder.glob(name)):
            if self._is_second_name(path / self.database.name) and not self._is_read_from(path):
                with suppress(OSError):  # so that a stop while it is emptied leaves what the next one knows
                    path.rename(path.with_name(f".{path.name}.unfinished"))
        folders = list(self._folder.glob(f".{name}.unfinished"))
        in_use = [folder for folder in folders if self._is_read_from(folder)]
        kept = [folder for folder in folders if folder not in in_use and not self._discard(folder)]
        return bool(found or folders), [*in_use, *(self._show(folder) for folder in kept)]

    def _is_read_from(self, folder: Path) -> bool:
        """Whether a link of the person makes its files the attached ones: then even its name has to stay."""
        inside = (folder / FILES).iterdir() if (folder / FILES).is_dir() else ()
        return any(is_same_entry(path, self.files_dir / path.name) for path in inside)

    @staticmethod
    def _beside(database: Path) -> list[Path]:
        return [Path(f"{database}{ending}") for ending in BESIDE]

    def _discard(self, folder: Path) -> bool:
        """Deletes from a folder that was not finished what is still in place, and the folder when nothing is left."""
        for path in list(folder.iterdir()):
            if path.is_file() and is_in_place(path, self._folder / path.name):
                path.unlink()
        if (folder / FILES).is_dir():
            for path in list((folder / FILES).iterdir()):
                if is_in_place(path, self.files_dir / path.name):
                    path.unlink()
            with suppress(OSError):
                (folder / FILES).rmdir()
        with suppress(OSError):
            folder.rmdir()
        return not folder.exists()

    def _show(self, folder: Path) -> Path:
        for path in (folder / self.database.name, *self._beside(folder / self.database.name)):
            if path.exists():  # perhaps without its log: under its own name it would be listed as a backup
                path.rename(f"{path}.unfinished")
        shown = self._free_name()
        folder.rename(shown)
        return shown

    def _free_name(self) -> Path:
        name = f"{self._stem}.before-restore-{self._now.astimezone().date().isoformat()}"
        for number in count(1):
            path = self._folder / (name if number == 1 else f"{name}-{number}")
            if not path.exists() and not path.with_name(f".{path.name}.unfinished").exists():
                return path
        raise AssertionError("count() does not end")

    def _is_second_name(self, database: Path) -> bool:
        """Whether it is the very file that is in place, which it was going to leave."""
        try:
            return database.samefile(self.database) and not any(
                path.exists() and path.stat().st_size for path in self._beside(database)
            )
        except OSError:
            return False

    def prepare(self, backup: Path) -> Plan:
        """Copies the backup beside the database and looks at both. BackupError: it cannot be used. The data of now is
        as it was; `cancel` removes the copy."""
        self._check_source(backup)
        private_folder(self._folder)
        copy_whole(Path(os.path.realpath(backup)), self._draft)
        of_backup = self._check_draft(backup)
        of_now = self._facts_of_now()
        gone = len(not_in(self.files_dir, of_now.files, look=False)) if of_now else 0
        plan = Plan(backup, of_backup, bool(self._now_there()), of_now, gone=gone)
        self._look_for_files(plan)
        self._check_room(plan)
        return plan

    def cancel(self) -> None:
        self.remove_unfinished()

    def _check_source(self, backup: Path) -> None:
        if backup.is_dir():
            inside = sorted((path.name for path in backup.glob(f"*{SUFFIX}")), reverse=True)
            names = f". Name one of the databases in it: {', '.join(inside[:10])}" if inside else ""
            raise BackupError(f"{backup} is a folder, not a backup{names}")
        if not backup.is_file():
            raise BackupError(f"There is no backup at {backup}")
        if self.database.exists() and backup.samefile(self.database):
            raise BackupError(f"{backup} is the database of now, not a backup of it")
        if opened_elsewhere(backup):
            raise BackupError(f"{backup} is in use. Stop what uses it")

    def _check_draft(self, backup: Path) -> CopyFacts:
        with self._draft.open("rb") as file:
            if file.read(len(HEADER)) != HEADER:
                raise BackupError(f"{backup} is not a backup of Orylunex")
        try:
            with closing(Database(self._draft, migrate=False)) as db:
                if not db.version:
                    raise BackupError(f"{backup} is empty")
                damage = db.query("PRAGMA integrity_check(1)")[0][0]
                if damage != "ok":
                    raise BackupError(f"{backup} is damaged ({damage})")
        except IncompatibleDatabaseError:
            raise BackupError(self._why_incompatible(backup)) from None
        except sqlite3.Error as exc:
            raise BackupError(f"{backup} is damaged ({exc})") from None
        facts = facts_of_copy(self._draft)
        if facts is None or self._has_log(self._draft):
            raise BackupError(f"{backup} cannot be read")
        return facts

    @staticmethod
    def _has_log(database: Path) -> bool:
        return any(path.stat().st_size for path in logs_of(database))

    def _why_incompatible(self, backup: Path) -> str:
        app, version = form_of_copy(self._draft)
        if app == APPLICATION_ID and version > SCHEMA_VERSION:
            return (
                f"{backup} was made by a newer version of Orylunex: its form is {version}, and this version knows those"
                f" up to {SCHEMA_VERSION}. Install the newer one first"
            )
        return f"{backup} is not a backup of Orylunex"

    def _now_there(self) -> list[Path]:
        """The files that hold the data of now."""
        return [path for path in (self.database, *logs_of(self.database)) if path.exists()]

    def _facts_of_now(self) -> CopyFacts | None:
        """Read from a copy when there is a log: SQLite would play it into the file, and damaged data would be lost."""
        if not self._has_log(self.database):
            return facts_of_copy(self.database)
        if not self.database.exists() or not self.database.stat().st_size:
            return None
        scratch = Path(f"{self._draft}.now")
        try:
            copy_whole(self.database, scratch)
            with suppress(IncompatibleDatabaseError, sqlite3.Error):
                Database(scratch, migrate=False).close()
            return None if self._has_log(scratch) else facts_of_copy(scratch)
        finally:
            for path in (scratch, *self._beside(scratch)):
                path.unlink(missing_ok=True)

    def _look_for_files(self, plan: Plan) -> None:
        missing = not_in(self.files_dir, plan.of_backup.files)
        beside = Path(os.path.realpath(plan.backup)).parent
        for folder in (beside / FILES, beside / "attachments"):
            still = not_in(folder, missing)
            here = [file for file in missing if file not in still]
            if here:
                plan.found[folder] = here
            missing = still
        plan.lost.extend(missing)

    def _check_room(self, plan: Plan) -> None:
        """Said before anything is changed. Files that are on the disk of the database get a second name there."""
        for folder, size in (
            (nearest(self.files_dir), sum(file.size for files in plan.found.values() for file in files)),
            (self._folder, 0 if self._one_disk() else sum(path.stat().st_size for path in self._attached(plan.of_now))),
            (self._folder, sum(p.stat().st_size for p in self._now_there()) if self._has_log(self.database) else 0),
        ):
            if size:
                check_room(folder, size)

    def _one_disk(self) -> bool:
        return nearest(self.files_dir).stat().st_dev == self._folder.stat().st_dev

    def _attached(self, of_now: CopyFacts | None) -> list[Path]:
        """The attached files of now: those the database names, or all of them when it cannot be read."""
        if not self._now_there() or not self.files_dir.is_dir():
            return []
        keys = os.listdir(self.files_dir) if of_now is None else [file.key for file in of_now.files]
        return [self.files_dir / key for key in keys if KEY.fullmatch(key) and (self.files_dir / key).is_file()]

    def carry_out(self, plan: Plan) -> Restored:
        """HalfDoneError: only then something was replaced."""
        aside = None
        try:
            of_now = self._facts_of_now()  # again: a command may have changed something while the question waited
            with closing(Database(self._draft, migrate=False)) as db:
                make_ready(db, self._now, of_now.last_ids if of_now else {})
            if self._has_log(self._draft):
                raise BackupError(f"{self._draft} could not be written")
            if self.database.exists():
                now = self.database.stat()
                os.chmod(self._draft, now.st_mode & 0o777)
            give_to_owner_of(self._like, [self._draft])
            sync_file(self._draft)
            filling = self._begin_aside(of_now) if self._now_there() else None
            self._add_files(plan)
            if filling is not None:
                aside = self._finish_aside(filling)
            if self.database.exists() and opened_elsewhere(self.database):
                raise BackupError(f"{self.database} was opened meanwhile, by another program")
        except BaseException as exc:
            left = self.remove_unfinished()[1]
            if aside is not None and aside.exists():  # copies, which what was opened meanwhile may need
                left.append(aside)
            if (left or self._adding) and isinstance(exc, BackupError | OSError | sqlite3.Error | KeyboardInterrupt):
                raise HalfDoneError(self._how_far(exc, left)) from exc
            raise
        with uninterrupted():  # and from here on nothing is deleted from what was set aside
            if self._has_log(self.database):
                self._play_log(aside)
            self._replace(aside)
            lost = not_in(self.files_dir, plan.of_backup.files, look=False)
            self.done = Restored(aside, [file for file in plan.of_backup.files if file in lost or file in plan.lost])
        return self.done

    def _how_far(self, exc: BaseException, left: list[Path]) -> str:
        why = str(exc)
        if isinstance(exc, KeyboardInterrupt):
            why = "It was stopped"
        elif isinstance(exc, OSError) and exc.strerror:
            why = f"{f'{exc.filename}: ' if exc.filename else ''}{exc.strerror}"
        added = " Attached files may have been added from the backup." if self._adding else ""
        kept = f" What was set aside is in {', '.join(map(str, left))}." if left else ""
        return f"{why}. The database was not changed.{added}{kept}"

    def _play_log(self, aside: Path | None) -> None:
        """So that the file in place is whole without it, as the log goes before the file does. Damaged data may lose
        something by it: that is only in `aside` then."""
        with suppress(IncompatibleDatabaseError, sqlite3.Error):
            Database(self.database, migrate=False).close()
        if opened_elsewhere(self.database):
            self._remove_draft()
            raise HalfDoneError(
                f"{self.database} was opened meanwhile, by another program, so the backup was not put in its place. The"
                f" data as it was is in {aside}, too"
            )

    def _remove_draft(self) -> None:
        for path in (self._draft, *self._beside(self._draft)):
            path.unlink(missing_ok=True)

    @property
    def _like(self) -> Path:
        """Whose owner the new files get."""
        return self.database if self.database.exists() else self._folder

    def _add_files(self, plan: Plan) -> None:
        self._adding = bool(plan.found)
        if plan.found and not self.files_dir.exists():
            private_folder(self.files_dir)
            give_to_owner_of(self._like, [self.files_dir])
        for folder, files in plan.found.items():
            # Copies: a second name would let who changes the backup change the attachment.
            SavedFiles(self.files_dir, FileStore(folder), links=False, stopping=lambda: False).replace(files)
            give_to_owner_of(self.files_dir, [self.files_dir / file.key for file in files])
        if plan.found:
            sync_folder(self.files_dir)

    def _begin_aside(self, of_now: CopyFacts | None) -> Path:
        """A folder under a name for unfinished ones, with the attached files."""
        filling = self._folder / f".{self._free_name().name}.unfinished"
        filling.mkdir(mode=FOLDER_MODE)
        attached = self._attached(of_now)
        if attached:
            (filling / FILES).mkdir(mode=FOLDER_MODE)
            for path in attached:
                self._keep(path, filling / FILES / path.name)
            sync_folder(filling / FILES)
        return filling

    def _finish_aside(self, filling: Path) -> Path:
        """The database last: from here to the replacement the folder looks like a backup and is the file in place."""
        # Copies when there is a log, as playing it changes the files themselves.
        has_log = self._has_log(self.database)
        for path in self._now_there():
            self._keep(path, filling / path.name, link=not has_log)
        sync_folder(filling)
        aside = filling.with_name(filling.name.removeprefix(".").removesuffix(".unfinished"))
        filling.rename(aside)
        sync_folder(self._folder)
        return aside

    @staticmethod
    def _keep(path: Path, second: Path, *, link: bool = True) -> None:
        """Gives a file a second name, or copies it where the disk has no such names."""
        if link:
            with suppress(OSError):
                os.link(path, second)
                return
        check_room(second.parent, path.stat().st_size)
        private_file(second)
        shutil.copyfile(path, second)
        sync_file(second)

    def _replace(self, aside: Path | None) -> None:
        """What is beside the old database goes first: SQLite would play it into the new one, and find nothing wrong."""
        try:
            for path in self._beside(self.database):
                path.unlink(missing_ok=True)
            self._draft.replace(self.database)
        except OSError as exc:
            kept = f" The data of before is in {aside}." if aside else ""
            raise HalfDoneError(f"{self.database} could not be replaced: {exc.strerror}.{kept}") from None
        sync_folder(self._folder)


@contextmanager
def uninterrupted() -> Iterator[None]:
    """Ctrl-C waits for nothing here: it is not heard."""
    try:
        before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    except ValueError:  # not in the main thread, which alone gets it
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


def backups_of(database: Path, folder: Path) -> tuple[list[tuple[Path, CopyFacts]], list[Path]]:
    """The backups of a database that are where Orylunex puts them, the newest data first, and those of them that cannot
    be read. `folder`: that of the daily ones."""
    real = Path(os.path.realpath(database))
    stem, suffix = glob.escape(real.stem), glob.escape(real.suffix)
    found = [
        *folder.glob(f"{stem}-*/{stem}.*{SUFFIX}"),
        *real.parent.glob(f"{stem}.before-restore-*/{glob.escape(real.name)}"),
        *real.parent.glob(f"{stem}.schema-*{suffix}"),
    ]
    read = [(path, facts_of_copy(path)) for path in found]
    known = [(path, facts) for path, facts in read if facts is not None]
    known.sort(key=lambda pair: (pair[1].newest is not None, pair[1].newest, pair[0]), reverse=True)
    return known, [path for path, facts in read if facts is None]
