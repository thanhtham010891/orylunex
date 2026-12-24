"""Domain errors: what a service raises to refuse a request. Each says how HTTP answers it, and one handler (app.py)
turns it into a response (core.http.refused)."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any


class DomainError(Exception):
    """A refusal, its message written for people. `code` tells clients which one it is, where they need to know;
    `data` holds extra JSON-serializable details."""

    status: int
    code: str | None = None
    headers: dict[str, str] | None = None
    data: Mapping[str, Any] = MappingProxyType({})

    def __init__(self, message: str, **data: Any):
        super().__init__(message)
        if data:  # set only then: a validator's error is answered with the attributes of its instance
            self.data = data

    def body(self) -> dict[str, Any]:
        return {"detail": str(self), **({"code": self.code} if self.code else {}), **self.data}


class NotFoundError(DomainError):
    status = 404


class ConflictError(DomainError):
    """The request is valid but conflicts with the stored state."""

    status = 409
    code = "conflict"


class DuplicateNameError(ConflictError):
    code = "duplicate_name"


class VersionConflictError(ConflictError):
    """The caller edited an outdated version. `current` is the latest stored object: the Guard adds it to `data`, as
    the API shows it."""

    code = "version_conflict"

    def __init__(self, message: str, current: Any):
        super().__init__(message)
        self.current = current


class InvalidError(DomainError, ValueError):
    """The input breaks a rule ("The resume date must be after today"). A ValueError, as pydantic asks of a validator;
    any other ValueError is a bug, and fails the request (500)."""

    status = 422


class TooLargeError(InvalidError):
    """The payload is over a size limit."""

    status = 413


class UnsupportedTypeError(InvalidError):
    """The payload has a type that is not accepted."""

    status = 415


class UnauthorizedError(DomainError):
    """Nobody is signed in, or signing in was refused."""

    status = 401


class ForbiddenError(DomainError):
    """Whoever is signed in may not do this."""

    status = 403


class TooManyAttemptsError(DomainError):
    """The address made its attempts of this minute (core/limits.py)."""

    status = 429
    code = "too_many_attempts"

    def __init__(self) -> None:
        super().__init__("Too many attempts from this address: wait a minute, then try again.")
        self.headers = {"Retry-After": "60"}


class BusyError(DomainError):
    """The request did not run, or did not finish, and may work in a moment. By default: a write held the database past
    the wait (core/busy.py)."""

    status = 503
    code = "busy"

    def __init__(self, message: str = "Orylunex is busy. Try again in a moment.", retry_after: int = 1):
        super().__init__(message)
        self.headers = {"Retry-After": str(retry_after)}
