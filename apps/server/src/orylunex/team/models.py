from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from orylunex.actors.models import Actor
from orylunex.history.models import TaskEvent

WORKING_ON_SHOWN = 3
"""How many of an actor's tasks in progress the Activity page names; it counts them all."""


@dataclass
class TaskRef:
    id: int
    title: str


@dataclass
class TeamMember:
    """One actor's row of the Activity page."""

    actor: Actor
    # Its tasks in progress, the latest changed first (WORKING_ON_SHOWN at most), and how many it has.
    working_on: list[TaskRef] = field(default_factory=list)
    in_progress: int = 0
    unfinished: int = 0
    # Its tasks done since the start of the org's day.
    done_today: int = 0
    # Its questions to the people still waiting (an agent's only).
    waiting_questions: int = 0
    # Its newest event of a task, with the task's title.
    last_activity: tuple[TaskEvent, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        last = None
        if self.last_activity is not None:
            event, title = self.last_activity
            last = event.to_dict() | {"task": {"id": event.task_id, "title": title}}
        return {
            "actor": self.actor.to_dict(),
            "working_on": [{"id": t.id, "title": t.title} for t in self.working_on],
            "in_progress": self.in_progress,
            "unfinished": self.unfinished,
            "done_today": self.done_today,
            "waiting_questions": self.waiting_questions,
            "last_activity": last,
        }


@dataclass(frozen=True)
class Presence:
    """When an agent was seen: its last call of anything, the last time its runner asked what it may
    start (`/agent/ready`), and its last tool call."""

    actor_id: int
    called_at: datetime | None = None
    asked_at: datetime | None = None
    tool_at: datetime | None = None


PresenceState = Literal["working", "waiting", "not_seen"]


@dataclass(frozen=True)
class AgentPresence:
    """An agent's card on the Activity page: its state, when it last called anything,
    and whether it has work to do, over its active projects (shown when it is not seen: work waits for nobody)."""

    actor_id: int
    state: PresenceState
    seen_at: datetime | None
    seen_minutes: int | None  # since `seen_at`, by the server's clock
    has_work: bool
