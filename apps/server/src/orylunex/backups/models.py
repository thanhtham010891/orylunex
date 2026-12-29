from dataclasses import dataclass
from datetime import date
from pathlib import Path


class BackupError(Exception):
    """Why there is no backup, in words for an admin."""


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
