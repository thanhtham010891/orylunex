from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


class BackupError(Exception):
    """Why there is no backup, in words for an admin."""


class HalfDoneError(Exception):
    """A restore that could not be finished once it had begun to replace the database: where everything is."""


class StoppedError(Exception):
    """The server stops: the backup is left, to be made after the next start."""


@dataclass(frozen=True)
class StoredFile:
    """An attached file as its row says it is."""

    key: str
    size: int
    sha256: str


@dataclass(frozen=True)
class BackupStatus:
    """What an admin sees. `latest`: the day of the newest backup, None when none is known. `missing_files`: the
    attached files that backup names and does not have. `problem`: why today has none."""

    kept: int
    folder: Path
    latest: date | None = None
    missing_files: int = 0
    problem: str | None = None


@dataclass(frozen=True)
class CopyFacts:
    """What a copy of a database says of itself."""

    schema: int
    newest: datetime | None
    """When the last thing in its history happened: a file that is copied gets another date."""
    files: dict[StoredFile, str]
    """The attached files it names, each as a person knows it."""
    last_ids: dict[str, int]
    """The last id each table gave: ids are never used again."""
    copies: dict[tuple[str, int], str]
    """Which copy of its repository the orbit of a project works in: by what all copies of this database have in common
    (the cookie, as in BackupRepository.mark), and the project."""
