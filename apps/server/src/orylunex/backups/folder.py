"""The folder the backups of one database are in: `orylunex-3fa92c71b0de/`, in `backups/` beside the database or in the
folder somebody chose. The chosen one may be on a disk that is not there now, or be shared by several computers."""

import json
import logging
import os
import socket
from pathlib import Path

from orylunex.backups.computer import computer_id
from orylunex.backups.models import BackupError
from orylunex.core.files import FOLDER_MODE, private_folder, write_private
from orylunex.core.text import printable

log = logging.getLogger("orylunex.backups")

NOTE = "whose-backups.json"


def _memory_of(database: Path) -> Path:
    """The file beside the database that names the folders made for its backups on other disks, those of now and of
    before."""
    return Path(f"{database}.backups")


def _read(memory: Path) -> list[str] | None:
    try:
        found = json.loads(memory.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError:
        return None
    return [str(path) for path in found] if isinstance(found, list) else None


def folders_elsewhere(db_path: Path) -> list[str]:
    """Where backups of a database are, or were, but for the folder beside it: no session of an agent may read them.
    Read each time, as `serve` may have made one since."""
    try:
        found = _read(_memory_of(Path(os.path.realpath(db_path))))
    except OSError:
        found = None
    if found is None:
        log.warning("%s cannot be read: orylunex orbit is not told where the backups are", _memory_of(db_path))
    return [os.path.realpath(path) for path in found or []]


class BackupFolder:
    def __init__(self, db_path: Path, parent: Path, *, chosen: bool):
        """`chosen`: `parent` was named by somebody, so it must exist, and is never made."""
        self.database = Path(os.path.realpath(db_path))
        self.parent = parent
        self._chosen = chosen
        self._memory = _memory_of(self.database)

    def path(self, mark: str) -> Path:
        """`mark` tells two databases of one name apart (BackupRepository.mark)."""
        return self.parent / f"{self.database.stem}-{mark}"

    def open(self, mark: str) -> Path:
        """The folder, made when it was never there. BackupError: it cannot be used, or should not be."""
        own = self.path(mark)
        if not self.chosen:
            private_folder(own)
            self._claim(own)
            return own
        if not self.parent.is_dir():
            raise BackupError(f"The folder {self.parent} is not there. Is its disk connected?")
        if not own.is_dir():
            if str(own) in self._remembered():
                raise BackupError(
                    f"The folder {own}, which held the backups, is gone. Is its disk connected? To begin again without"
                    f" them, take it out of the list in {self._memory}, with a comma beside it if there is one"
                )
            own.mkdir(mode=FOLDER_MODE)  # not its parents: they were there a moment ago
        self._claim(own)
        self._remember(own)
        return own

    @property
    def chosen(self) -> bool:
        """Whether somebody chose the place: by the setting, or as `backups/` is a link that leads elsewhere."""
        return self._chosen or os.path.realpath(self.parent) != str(self.database.parent / "backups")

    def _claim(self, own: Path) -> None:
        """Two databases that began as one have the same mark: only one of them may write here. Beside the database the
        whole folder may have been moved or copied, so there only the name of the file counts."""
        note, me = own / NOTE, {"computer": computer_id(), "database": str(self.database)}
        try:
            found = json.loads(note.read_text(encoding="utf-8"))
            theirs = {key: str(found[key]) for key in me}
        except FileNotFoundError:
            draft = own / f".{NOTE}"
            draft.unlink(missing_ok=True)
            write_private(draft, json.dumps({**me, "name": socket.gethostname()}, indent=2).encode())
            draft.replace(note)
            return
        except (ValueError, KeyError, TypeError):
            raise BackupError(f"{note} cannot be read. Delete it if only this Orylunex writes there") from None
        if not self._is_mine(me, theirs):
            where = printable(f"{theirs['database']} on {found.get('name') or 'another computer'}")
            raise BackupError(
                f"{own} holds the backups of {where}. Choose another backups_folder, or delete {note} if that one is no"
                " longer used"
            )

    def _is_mine(self, me: dict[str, str], theirs: dict[str, str]) -> bool:
        noted = Path(theirs["database"])
        if not self.chosen:
            return noted.name == self.database.name
        if me["computer"] and theirs["computer"] and me["computer"] != theirs["computer"]:
            return False
        try:
            return noted.samefile(self.database)  # macOS takes a path in capitals or not
        except OSError:
            return noted == self.database

    def _remember(self, own: Path) -> None:
        """Before anything is written there: from now on the folder missing means that its disk is, and
        `folders_elsewhere` names it."""
        known = self._remembered()
        if str(own) not in known:
            draft = self._memory.with_name(f".{self._memory.name}.new")
            draft.unlink(missing_ok=True)
            write_private(draft, json.dumps([*known, str(own)], indent=2).encode())
            draft.replace(self._memory)

    def _remembered(self) -> list[str]:
        found = _read(self._memory)
        if found is None:
            raise BackupError(f"{self._memory} cannot be read. Delete it if the disk of the backups is connected")
        return found
