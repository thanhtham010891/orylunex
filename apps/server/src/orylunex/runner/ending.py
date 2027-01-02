"""Why a team ends by itself."""

import errno
from typing import Any


class TeamEndsError(Exception):
    """The team cannot start, or go on, whatever it tries: why, in words, and a fixed `kind` for the web app.
    `about`: what it needs a decision on. No InvalidError: that is a ValueError, which only makes a task stuck."""

    def __init__(self, why: str, kind: str = "unknown", **about: Any):
        super().__init__(why)
        self.kind, self.about = kind, about


_FULL = ("no space left on device", "disk quota exceeded")


def is_disk_full(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT)


def unforeseen(exc: Exception) -> tuple[str, str]:
    """The `kind` of an end by an error nobody caught, and why, in words. On a full disk, another start would end so."""
    if is_disk_full(exc):
        return "disk", "the disk is full"
    return "unknown", f"the team stopped on an error it does not know ({type(exc).__name__})"


def refuse_full_disk(said: list[str]) -> None:
    """Whatever git wanted to do, nothing else would work either. Its last line often names another reason."""
    if any(line.lower().rstrip().endswith(_FULL) for line in said):
        raise TeamEndsError("the disk is full", "disk")
