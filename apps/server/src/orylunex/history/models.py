from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Literal

from orylunex.core.acting import EventActor as EventActor
from orylunex.core.acting import Via as Via

MAX_HISTORY_PAGE = 100

# History event types of tasks and the shape of their `changes`:
#   created               {"title": str}
#   updated               {field: {"from": old, "to": new}} for title, priority, due, start_date, tags, status;
#                         "description": {"from": int, "to": int}, its lengths in characters (0: none), not its text;
#                         "project": {"from": {"id", "name"} | None, "to": {"id", "name"} | None};
#                         "assignee": {"from": {"id", "name", "kind"} | None, "to": {"id", "name", "kind"} | None}
#   trashed / restored    {} (trashed may carry {"reason": "project_deleted", "project": {"id", "name"}})
#   dependency_added / dependency_removed   {"task": {"id", "title"}}  (the blocking task)
#   attachment_added / attachment_deleted   {"filename": str, "size": int}
#   commented             {"body": str}  (markdown, see comments/), {"note": true} too when an agent
#                         wrote it for its own next session
#   asked                 {"question_id": int, "question": str}  (an agent asked the people, see questions/)
#   answered              {"question_id": int, "question": str, "answer": str}
#
# Of a page of a wiki: created, trashed, restored (with {"with": {"id", "title"}} when it went, or came, along with a
# page above it), commented, attachment_added and attachment_deleted as above; updated has title, tags and "text": its
# lengths, as for a description, and {"ticked": true} if boxes alone were ticked; and for pages only:
#   moved                 {"parent": {"from": {"id", "title"} | None, "to": {"id", "title"} | None}}  (None: the top)
#   confirmed / confirmation_removed   {}
# updated, moved and trashed have "agreed_by" too, {"id", "name", "kind"} of a person, when an agent proposed it.
EVENT_TYPES = Literal[
    "created",
    "updated",
    "trashed",
    "restored",
    "dependency_added",
    "dependency_removed",
    "attachment_added",
    "attachment_deleted",
    "commented",
    "asked",
    "answered",
    "moved",
    "confirmed",
    "confirmation_removed",
]

# A task's conversation: the comments, and the questions of the agents with their answers (shown apart from the
# changes of the task).
CONVERSATION = ("commented", "asked", "answered")

# History event types of schedules (creating a run writes no event: the run's row records it):
#   created               {"title": str}
#   updated               {"template": true} when the content changed; {field: {"from", "to"}} for priority and
#                         rule; "project" as for tasks
#   paused / resumed      {}
#   ended                 {"reason": "until" | "max_runs"}
#   trashed / restored    {} (trashed may carry {"reason": "project_deleted", "project": {"id", "name"}})
SCHEDULE_EVENT_TYPES = Literal["created", "updated", "paused", "resumed", "ended", "trashed", "restored"]

# History event types of the org (no task, no schedule):
#   settings_changed      {field: {"from", "to"}} for timezone, week_start, trash_retention_days; {} when the
#                         settings were saved unchanged to confirm them
ORG_EVENT_TYPES = ("settings_changed",)

# History event types of projects:
#   brief_changed         {"description": {"from": int, "to": int}}, its lengths in characters (0: none); recorded when
#                         a project is made with a description, and each time it changes; with "agreed_by",
#                         {"id", "name", "kind"} of a person, when an agent proposed the change. The newest ones are
#                         stored with "before", the text they replaced. It never comes with a ProjectEvent, which only
#                         says whether it is kept: EventRepository.brief_before reads it, no tool of the agents does
#   agents_paused / agents_resumed   {}
#   orbit_started / orbit_force_stopped   {}
#   orbit_stopped         {} by an admin; {"reason": a code} by itself
#   orbit_configured      {}: who changed the configuration of its orbit, never what (an admin alone reads it)
PROJECT_EVENT_TYPES = Literal[
    "brief_changed",
    "agents_paused",
    "agents_resumed",
    "orbit_configured",
    "orbit_started",
    "orbit_stopped",
    "orbit_force_stopped",
]

# The old descriptions kept for each project, the newest ones, however old they are.
KEPT_BRIEFS = 50


@dataclass
class TaskEvent:
    """One entry of a task's activity history. `changes` depends on `type`, see EVENT_TYPES."""

    id: int | None
    task_id: int
    type: str
    changes: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    via: Via | None = None
    actor: EventActor | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        return data


@dataclass
class ScheduleEvent:
    """One entry of a schedule's history. `changes` depends on `type`, see SCHEDULE_EVENT_TYPES."""

    id: int | None
    schedule_id: int
    type: str
    changes: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    via: Via | None = None
    actor: EventActor | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        return data


@dataclass
class ProjectEvent:
    """One entry of a project's history. `changes` depends on `type`, see PROJECT_EVENT_TYPES. `text_kept`: the
    description this change replaced can still be read."""

    id: int | None
    project_id: int
    type: str
    changes: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    via: Via | None = None
    actor: EventActor | None = None
    text_kept: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        return data


@dataclass
class BriefTexts:
    """The description of a project before and after one change of it. `after` is None when it was not kept."""

    before: str
    after: str | None
