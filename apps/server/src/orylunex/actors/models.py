import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from orylunex.core.errors import InvalidError

MAX_NAME_LENGTH = 40
MAX_SPECIALTY_LENGTH = 20
MAX_ABOUT_LENGTH = 500
MAX_TEAMMATES = 20
"""The most teammates a project can be allowed at once."""
MODELS = ("opus", "sonnet", "haiku", "fable")
"""What a teammate may run on: the models the runner knows (runner/orbitfile.py)."""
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
    """What an agent may do in one project it is a member of. An admin gives those of GIVEN_ROLES; the project's PM
    makes its teammates (actors/roster.py). No project has a deputy yet."""

    PM = "pm"
    DEPUTY = "deputy"
    TEAMMATE = "teammate"
    DEVELOPER = "developer"
    TESTER = "tester"
    VIEWER = "viewer"


GIVEN_ROLES = (Role.PM, Role.DEVELOPER, Role.TESTER, Role.VIEWER)
ROLE_RULE = "one of: " + ", ".join(r.value for r in GIVEN_ROLES)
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
    abouts: dict[int, str] = field(default_factory=dict)
    """What it is for in the projects where it is a teammate, in its PM's words."""
    models: dict[int, str] = field(default_factory=dict)
    """The model it runs on in the projects where it is a teammate."""
    made_by_project: int | None = None
    """The project whose PM made it: it has no token, and is a member of that project only."""
    disabled_at: datetime | None = None
    version: int = 1
    """Moved on by each change of an agent (memberships, token, disabled), so that an edit of a stale one is
    refused."""
    token_generation: int = 1
    """Moved on by each new token."""
    access: Access | None = None
    """A person's; None for an agent."""

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind.value}


@dataclass(frozen=True)
class Teammate:
    id: int
    name: str
    specialty: str | None
    about: str
    model: str | None
    made_by_project: int | None


@dataclass(frozen=True)
class TeamLimits:
    """What an admin allows a project's PM: teammates at once, their models; and how many were ever made there.
    `project_version`: the version
    of the project, which a change of them moves on."""

    code: str
    teammates: int
    models: tuple[str, ...]
    made: int
    project_version: int


@dataclass(frozen=True)
class Team:
    """Who works for a project, as people see it. `lead`: its PM, disabled or not. `unfinished`: how many unfinished
    tasks each has there, by actor id. `version`: the
    project's."""

    limits: TeamLimits
    lead: Actor | None
    teammates: list[Teammate]
    unfinished: dict[int, int]
    version: int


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
