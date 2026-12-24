"""On-disk storage of attachment bytes under random names (`storage_key`, 32 hex chars)."""

import re
import uuid
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder, write_private

_STORAGE_KEY = re.compile(r"^[0-9a-f]{32}$")


class FileStore:
    """Stores file bytes in one directory under random keys."""

    def __init__(self, root: Path | str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        if not _STORAGE_KEY.match(key):
            raise InvalidError("Invalid storage key")
        return self.root / key

    def save(self, data: bytes) -> str:
        private_folder(self.root)
        key = uuid.uuid4().hex
        tmp = self.root / f"{key}.part"
        write_private(tmp, data)
        tmp.replace(self._path(key))
        return key

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def file(self, key: str) -> Path:
        """The path of the file of `key`, to read it a part at a time. FileNotFoundError if there is none."""
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(path)
        return path

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
