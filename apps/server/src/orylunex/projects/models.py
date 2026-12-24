import re
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, TypedDict

from orylunex.core.errors import InvalidError

PROJECT_COLORS = ("slate", "red", "orange", "amber", "green", "teal", "blue", "indigo", "violet", "pink")

MAX_PROJECT_STATUSES = 12
MAX_STATUS_NAME_LENGTH = 30
# The statuses of a new project, one per category: (name, color, category).
DEFAULT_STATUSES = (
    ("To do", "slate", "open"),
    ("In progress", "blue", "in_progress"),
    ("On hold", "amber", "pending"),
    ("Done", "green", "done"),
)


# A project's code: how agents name it. Unique in any case, stored in upper case.
MAX_CODE_LENGTH = 10
CODE_PATTERN = re.compile(r"[A-Z][A-Z0-9-]{1,9}")
CODE_RULE = "2 to 10 letters A-Z, digits or '-', starting with a letter"


def clean_code(code: str) -> str:
    """A code as it is stored: upper case, checked."""
    cleaned = code.strip().upper()
    if not CODE_PATTERN.fullmatch(cleaned):
        raise InvalidError(f"A project's code is {CODE_RULE}")
    return cleaned


def code_from_name(name: str, taken: Callable[[str], bool]) -> str:
    """A free code made from a project's name: folded to ASCII letters and digits (Đ becomes D), upper case, `P` in
    front if it does not start with a letter, padded with X to 2 characters, cut to 10; `-2`, `-3`… if taken."""
    folded = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    base = "".join(c for c in folded.upper() if "A" <= c <= "Z" or "0" <= c <= "9")
    if not base or not base[0].isalpha():
        base = "P" + base
    base = base.ljust(2, "X")[:MAX_CODE_LENGTH]
    code, n = base, 1
    while taken(code):
        n += 1
        suffix = f"-{n}"
        code = base[: MAX_CODE_LENGTH - len(suffix)] + suffix
    return code


class ProjectPatch(TypedDict, total=False):
    """What an update of a project may change: only the fields given are."""

    name: str
    description: str
    color: str
    code: str


@dataclass(frozen=True)
class Project:
    """A project row. A change makes a new one (`replace`)."""

    id: int | None
    name: str
    description: str = ""
    color: str = "indigo"
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int = 1
    code: str = ""
    description_updated_at: datetime | None = None
    """When the description (an agent team's Brief) last changed."""
    agents_paused_at: datetime | None = None
    """Since when a person paused the project's agents: they only read there."""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("created_at", "updated_at", "description_updated_at", "agents_paused_at"):
            value = getattr(self, key)
            data[key] = value.isoformat() if value else None
        return data


@dataclass
class ProjectStatus:
    """A status of a project: a name and color inside one category. The first
    status of a category, by position, is its default."""

    id: int | None
    project_id: int
    name: str
    color: str
    category: str
    position: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "color": self.color,
            "category": self.category,
            "position": self.position,
        }


def status_ref(status: ProjectStatus | None) -> dict[str, Any] | None:
    """How a project status is referred to in history events: its name at the time of the change."""
    return {"id": status.id, "name": status.name} if status else None


def project_ref(project: Project | None) -> dict[str, Any] | None:
    """How a project is referred to in history events."""
    return {"id": project.id, "name": project.name} if project else None
