from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, TypedDict

from orylunex.core.errors import NotFoundError
from orylunex.tasks.models import Priority


class ScheduleState(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ENDED = "ended"  # `until` or `max_runs` reached; editing the rule can make it active again


class SchedulePatch(TypedDict, total=False):
    """What an update of a schedule may change: only the fields given are."""

    title: str
    description: str
    tags: list[str]
    priority: Priority
    project_id: int | None
    rule: dict[str, Any]


@dataclass(frozen=True)
class Schedule:
    """A schedule row joined with its current template version (title, description, tags). A change makes a new one
    (`replace`)."""

    id: int | None
    title: str
    rule: dict[str, Any]
    description: str = ""
    tags: list[str] = field(default_factory=list)
    priority: Priority = Priority.MEDIUM
    project_id: int | None = None
    state: ScheduleState = ScheduleState.ACTIVE
    next_run_at: datetime | None = None
    version: int = 1
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    # Id of the `contents` row of the current template version; None until stored.
    content_id: str | None = None

    @property
    def stored_id(self) -> int:
        """The id of a schedule read from or written to the database (only a new schedule has none)."""
        if self.id is None:
            raise RuntimeError("The schedule is not stored yet")
        return self.id

    @property
    def in_trash(self) -> bool:
        return self.deleted_at is not None

    def to_dict(self) -> dict[str, Any]:
        """The stored fields in JSON form (the content id is internal)."""

        def text(value: datetime | None) -> str | None:
            return value.isoformat() if value else None

        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "tags": list(self.tags),
            "priority": self.priority.value,
            "project_id": self.project_id,
            "rule": dict(self.rule),
            "state": self.state.value,
            "next_run_at": text(self.next_run_at),
            "created_at": text(self.created_at),
            "updated_at": text(self.updated_at),
            "deleted_at": text(self.deleted_at),
            "version": self.version,
        }


class ScheduleNotFoundError(NotFoundError):
    pass


def is_fixed(schedule: Schedule) -> bool:
    return bool(schedule.rule["trigger"] == "fixed")
