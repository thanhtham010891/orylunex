import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from orylunex.actors.models import Actor
from orylunex.core.errors import InvalidError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
PASSWORD_LENGTH_RULE = f"A password has {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
SAME_AS_NAME_RULE = "A password cannot be your name."

SESSION_LASTS = timedelta(days=14)
INVITE_LASTS = timedelta(days=7)
RESET_LASTS = timedelta(hours=24)
LINKS_KEPT = timedelta(days=7)
"""How long a link stays in the database past its end."""


class LinkKind(StrEnum):
    INVITE = "invite"
    RESET = "reset"


@dataclass(frozen=True)
class PasswordCost:
    """The parameters of scrypt: a check holds 128 * r * 2**log2_n bytes, 128 MiB by default."""

    log2_n: int = 17
    r: int = 8
    p: int = 1


DEFAULT_COST = PasswordCost()


@dataclass(frozen=True)
class Session:
    """A signed-in person, and the session (its cookie's hash) they are signed in with."""

    person: Actor
    token_hash: str
    expires_at: datetime


@dataclass(frozen=True)
class SignedIn:
    """A new session. `token` (the cookie's value) and `key` (the sign-in key) are given this once: only their hashes
    are kept."""

    person: Actor
    token: str
    key: str
    expires_at: datetime


@dataclass(frozen=True)
class Link:
    """An open invite or reset link, without its secret. `person`: whose password a reset link sets, (id, name)."""

    id: int
    kind: LinkKind
    person: tuple[int, str] | None
    created_at: datetime
    expires_at: datetime


def normal(password: str) -> str:
    """The same characters typed on two systems may come composed or not: both are the same password."""
    return unicodedata.normalize("NFC", password)


def check_password_rules(password: str, name: str) -> None:
    password = normal(password)
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise InvalidError(PASSWORD_LENGTH_RULE)
    if password.strip().casefold() == name.casefold():
        raise InvalidError(SAME_AS_NAME_RULE)
