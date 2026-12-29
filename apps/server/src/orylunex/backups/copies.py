"""The copies of the database in a folder of backups: those made each day, `orylunex.daily-2026-12-29.db`, beside others
that `orylunex` or a person put there."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from itertools import count
from pathlib import Path

from orylunex.backups.models import StoredFile
from orylunex.backups.repository import files_of_copy
from orylunex.core.db import Database

SUFFIX = ".db"
UNFINISHED = ".new"
HEADER = b"SQLite format 3\0"
CLOUD = ".icloud"  # what iCloud Drive leaves, on an older macOS, of a file that is only in the cloud: `.name.icloud`


@dataclass(frozen=True)
class DailyCopy:
    day: date
    path: Path
    files: list[StoredFile]


class Copies:
    def __init__(self, folder: Path, name: str):
        """`name`: that of the database file, without its ending."""
        self._folder, self._name = folder, name

    def path(self, day: date) -> Path:
        return self._folder / f"{self._name}.daily-{day.isoformat()}{SUFFIX}"

    def _days(self) -> list[tuple[date, Path]]:
        """The files that are named as a daily copy, newest first."""
        pattern = re.compile(re.escape(f"{self._name}.daily-") + r"(\d{4}-\d\d-\d\d)" + re.escape(SUFFIX))
        found = []
        for path in self._folder.iterdir():
            named = pattern.fullmatch(path.name)
            try:
                if named and path.is_file():
                    found.append((date.fromisoformat(named[1]), path))
            except ValueError:  # the 31st of February
                continue
        return sorted(found, reverse=True)

    def daily(self) -> list[DailyCopy]:
        """Those that can be read, newest first. An empty or broken file is no backup."""
        read = [(day, path, files_of_copy(path)) for day, path in self._days()]
        return [DailyCopy(day, path, files) for day, path, files in read if files is not None]

    def of(self, day: date) -> DailyCopy | None:
        path = self.path(day)
        files = files_of_copy(path) if path.is_file() else None
        return None if files is None else DailyCopy(day, path, files)

    def remove_unfinished(self) -> None:
        """What a copy that was killed left, as large as the database. Only one process writes here."""
        kind = r"\.(daily|before-upgrade)-[\w.-]+"
        name = re.escape(self._name) + kind + re.escape(SUFFIX + UNFINISHED)
        # The second: what `Database.backup` writes on the way to the first.
        pattern = re.compile(rf"\.{name}|\.\.{name}\.[0-9a-f]+\.partial(-wal|-shm|-journal)?")
        for path in list(self._folder.iterdir()):
            if pattern.fullmatch(path.name):
                path.unlink(missing_ok=True)

    def before_upgrade(self, version: str, day: date) -> Path:
        """A free name for the copy made before `version` is replaced. Nothing deletes such a copy by itself."""
        name = f"{self._name}.before-upgrade-{version}-{day.isoformat()}"
        for number in count(1):
            path = self._folder / (f"{name}{SUFFIX}" if number == 1 else f"{name}-{number}{SUFFIX}")
            if not path.exists():
                return path
        raise AssertionError("count() does not end")

    def write(self, db: Database, path: Path, complete: Callable[[list[StoredFile]], None]) -> None:
        """Copies `db` to `path`, which it gets as its name once `complete` added the files it names. One of that name
        that is there already could not be read: it is replaced."""
        draft = path.with_name(f".{path.name}{UNFINISHED}")
        try:
            db.backup(draft)
            complete(files_of_copy(draft) or [])
            draft.replace(path)
        finally:
            draft.unlink(missing_ok=True)

    def remove_old(self, today: date, kept: int) -> list[Path]:
        """Deletes the daily copies after the newest `kept`, and the empty files of past days. One that cannot be read
        stays, and neither it nor one of a later day than `today` counts. Gives those of later days."""
        past = [copy for copy in self.daily() if copy.day <= today]
        for copy in past[kept:]:
            copy.path.unlink(missing_ok=True)
        for day, path in self._days():
            if day < today and path.stat().st_size == 0:
                path.unlink(missing_ok=True)
        return [path for day, path in self._days() if day > today]

    def names(self) -> set[str] | None:
        """The attached files that any copy here names, whatever its name and whoever put it here; None when one of them
        cannot be read whole."""
        found: set[str] = set()
        daily = {path for _, path in self._days()}
        for path in self._folder.iterdir():
            if path.name.startswith(".") and path.name.endswith(CLOUD):
                return None
            if (
                path.name.startswith("._") and path not in daily
            ) or not path.is_file():  # `._`: what macOS adds on a disk of another system
                continue
            with path.open("rb") as file:
                is_database = file.read(len(HEADER)) == HEADER
            if not is_database and path.suffix != SUFFIX:
                continue
            log = path.with_name(f"{path.name}-wal")
            files = None if log.exists() and log.stat().st_size else files_of_copy(path)
            if files is None:
                return None
            found.update(file.key for file in files)
        return found
