import secrets
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class ContentKind(StrEnum):
    TASK = "task"  # owned by one task, edited in place
    TEMPLATE = "template"  # a version of a schedule's template, shared by its runs, never edited


@dataclass
class Content:
    id: str | None
    kind: ContentKind
    title: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    created_at: datetime | None = None


def new_content_id() -> str:
    """A random 128-bit id (22 base64url characters)."""
    return secrets.token_urlsafe(16)
