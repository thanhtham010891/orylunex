import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from orylunex.core.errors import InvalidError

MAX_NAME_LENGTH = 40
MAX_SPECIALTY_LENGTH = 20
# A name is one word, so that a search can name it as `@dev-bot` and nothing in it reads as markup; it starts with a
# letter, so that it is never taken for an id. "none" means nobody in a search (`@none`).
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,39}")
NAME_RULE = "1-40 letters, digits, '_', '.' or '-', starting with a letter, and not 'none'"
NOBODY = "none"


class ActorKind(StrEnum):
    HUMAN = "human"
    AGENT = "agent"


class Access(StrEnum):
    """What a person may do: an admin also manages people and agents."""

    ADMIN = "admin"
    MEMBER = "member"


class Role(StrEnum):
    """What an agent may do in one project it is a member of, set by an admin."""

    PM = "pm"
    DEVELOPER = "developer"
    TESTER = "tester"
    VIEWER = "viewer"


ROLE_RULE = "one of: " + ", ".join(r.value for r in Role)
# An agent's id: what it connects with (`orylunex mcp --as act_7f3k9q2x`). Random, so that a mistyped id names no
# other agent.
PUBLIC_ID_PATTERN = re.compile(r"act_[0-9a-z]{8}")


@dataclass
class Actor:
    """A person (the first made by migration 5, named "Me") or an AI agent, which an admin adds (`orylunex actor add`)
    and which connects with its id and its token (`orylunex mcp`). An agent is a member of the projects an admin invites
    it into, with one role in each (`projects`, by project id): it reaches those only. A disabled one cannot
    connect."""

    id: int
    name: str
    kind: ActorKind
    created_at: datetime
    public_id: str | None = None
    projects: dict[int, str] = field(default_factory=dict)
    specialties: dict[int, str] = field(default_factory=dict)
    """Its specialty in some of its projects (`frontend`, `qa`…), by project id: it changes no permission."""
    disabled_at: datetime | None = None
    version: int = 1
    """Moved on by each change of an agent (memberships, token, disabled), so that an edit of a stale one is
    refused."""
    token_generation: int = 1
    """Moved on by each new token: an agent's daily count of changes is kept per token (assistant/ledger.py)."""
    access: Access | None = None
    """A person's; None for an agent."""

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind.value}


def actor_ref(actor: Actor | None) -> dict[str, Any] | None:
    """How an actor is referred to in history events and task lists."""
    return {"id": actor.id, "name": actor.name, "kind": actor.kind.value} if actor else None


def clean_name(name: str) -> str:
    name = name.strip()
    if not NAME_PATTERN.fullmatch(name) or name.lower() == NOBODY:
        raise InvalidError(f"An actor's name is {NAME_RULE}")
    return name


def clean_specialty(specialty: str | None) -> str | None:
    """A membership's specialty: free text on one line, up to 20 characters; empty is none."""
    text = (specialty or "").strip()
    if not text:
        return None
    if len(text) > MAX_SPECIALTY_LENGTH or not text.isprintable():
        raise InvalidError(f"A specialty is one line of up to {MAX_SPECIALTY_LENGTH} characters")
    return text


def clean_role(role: str) -> Role:
    try:
        return Role(role.strip().lower())
    except ValueError:
        raise InvalidError(f"A role is {ROLE_RULE}") from None
