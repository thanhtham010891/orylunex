"""Which computer this is, for the note in a folder of backups. Its name does not tell: macOS changes it with the
network, and a container gets a new one each time."""

import ctypes
import hashlib
import sys
from pathlib import Path


class _Timespec(ctypes.Structure):
    _fields_ = [("seconds", ctypes.c_long), ("nanoseconds", ctypes.c_long)]


def computer_id() -> str:
    """The same on every start, and no other computer's; empty when this system does not say."""
    try:
        found = _of_macos() if sys.platform == "darwin" else Path("/etc/machine-id").read_bytes().strip()
    except (OSError, AttributeError):
        return ""
    # Hashed: the id itself is not to be shown to others (man machine-id).
    return hashlib.sha256(b"orylunex backups " + found).hexdigest()[:16] if found else ""


def _of_macos() -> bytes:
    found = ctypes.create_string_buffer(16)
    failed = ctypes.CDLL(None).gethostuuid(found, ctypes.byref(_Timespec(1, 0)))
    return b"" if failed else found.raw
