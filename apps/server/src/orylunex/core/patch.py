"""What every partial update checks first: that it names fields it may change, and that nobody changed the object since
the caller read it."""

from collections.abc import Collection
from typing import Any, Protocol

from orylunex.core.errors import InvalidError, VersionConflictError


class Versioned(Protocol):
    @property
    def version(self) -> int: ...


def check_fields(changes: Collection[str], allowed: Collection[str]) -> None:
    """Refuses an update of no field, or of one that is not in `allowed`."""
    if not changes:
        raise InvalidError("No fields to update")
    unknown = set(changes) - set(allowed)
    if unknown:
        raise InvalidError(f"Unknown field(s): {', '.join(sorted(unknown))}")


def changed_by_someone(what: str, current: Any) -> VersionConflictError:
    """The refusal of a write based on an older version of `what` ("Task 12"); `current`: the object as it is now."""
    return VersionConflictError(f"{what} was changed by someone else", current=current)


def expect_version(current: Versioned, expected: int | None, what: str) -> None:
    """Refuses the write when `current` is no longer the version the caller read. None: it gave none."""
    if expected is not None and current.version != expected:
        raise changed_by_someone(what, current)
