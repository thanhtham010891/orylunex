"""The JSON form of what the tools return. Short, because an assistant reads all of it: a field that is empty is left
out, and a list says that a description exists, not what it is. Only formatting: what may be shown is decided in
`assistant.access`."""

from collections.abc import Iterable
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from orylunex.actors.models import ActorKind
from orylunex.attachments.checks import AUDIO_TYPES, IMAGE_TYPES
from orylunex.attachments.images import MAX_IMAGE_SIZE
from orylunex.attachments.models import Attachment
from orylunex.history.models import TaskEvent
from orylunex.projects.models import ProjectStatus
from orylunex.questions.models import Question
from orylunex.tasks.models import Task, time_text
from orylunex.timeline.models import BaselineSummary, Plan

MAX_HISTORY_VALUE = 200


def compact(data: dict[str, Any]) -> dict[str, Any]:
    """`data` without its empty fields. False and 0 stay."""
    return {key: value for key, value in data.items() if value is not None and value not in ("", [], {})}


def status_view(status: ProjectStatus) -> dict[str, Any]:
    return {"id": status.id, "name": status.name, "category": status.category}


def actor_view(actor: dict[str, Any] | None) -> dict[str, Any] | None:
    """Who did something, by id and name (an actor ref of the history), a person with `kind`: their answer is the
    people's word, an agent's is not. None: Orylunex itself, or an assistant that did not name itself."""
    if actor is None:
        return None
    named = {"id": actor["id"], "name": actor["name"]}
    return {**named, "kind": "person"} if actor["kind"] == ActorKind.HUMAN else named


def task_row(
    task: Task,
    *,
    today: Any,
    code: str | None,
    status: ProjectStatus | None,
    assignee: str | None,
    blocked: bool,
    outside: dict[str, int],
) -> dict[str, Any]:
    """A task as a row of a list: enough to act on it, the version included. `outside`: its links to tasks of other
    projects, counted."""
    return compact(
        {
            "id": task.id,
            "version": task.version,
            "title": task.title,
            "type": None if task.type.value == "normal" else task.type.value,
            "project": code,
            "status": task.status.value,
            "status_id": task.status_id,
            "status_name": status.name if status else None,
            "priority": task.priority.value,
            "assignee": {"id": task.assignee_id, "name": assignee} if task.assignee_id else None,
            "start_date": task.start_date.isoformat() if task.start_date else None,
            "start_time": time_text(task.start_time),
            "due": task.due.isoformat() if task.due else None,
            "due_time": time_text(task.due_time),
            "resume_on": task.resume_on.isoformat() if task.resume_on else None,
            "overdue": True if task.is_overdue(today) else None,
            "blocked": True if blocked else None,
            "tags": task.tags,
            "has_description": True if task.description else None,
            "schedule": {"run_no": task.run_no} if task.schedule_id else None,
            **{name: count or None for name, count in outside.items()},
        }
    )


def last_due(plan: Plan) -> str | None:
    """The latest due date of the unfinished tasks of a timeline."""
    return latest(bar.due for bar in plan.bars if bar.task.is_open)


def latest(days: Iterable[date]) -> str | None:
    last = max(days, default=None)
    return last.isoformat() if last else None


def brief(task: Task) -> dict[str, Any]:
    """A task named by another one."""
    due = task.due.isoformat() if task.due else None
    return compact({"id": task.id, "title": task.title, "status": task.status.value, "due": due})


def _cut(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_HISTORY_VALUE:
        return value[:MAX_HISTORY_VALUE] + "…"
    if isinstance(value, dict):
        return {key: _cut(item) for key, item in value.items()}
    return [_cut(item) for item in value] if isinstance(value, list) else value


def local_time(at: datetime, zone: str) -> str:
    """An instant in the org's zone, as every other time the assistant reads."""
    return at.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M")


def baseline_view(baseline: BaselineSummary | None, zone: str) -> dict[str, Any] | None:
    """A project's baseline in a timeline: when it was saved, its end then and now, and the working days between."""
    if baseline is None:
        return None
    return compact(
        {
            "saved_at": local_time(baseline.saved_at, zone),
            "last_due_date": baseline.end.isoformat(),
            "last_due_date_now": baseline.end_now.isoformat() if baseline.end_now else None,
            "slip_working_days": baseline.slip_days,
        }
    )


def event_view(event: TaskEvent, zone: str) -> dict[str, Any]:
    """An entry of the history (redacted: assistant/access/redact.py), its time in the org's zone as every other
    date. `by`: who made it (none: Orylunex itself, or an assistant that did not name itself)."""
    at = local_time(event.created_at, zone) if event.created_at else None
    return compact(
        {"at": at, "type": event.type, "by": actor_view(event.actor), "via": event.via, "changes": _cut(event.changes)}
    )


MAX_COMMENT_SHOWN = 2_000


def comment_view(event: TaskEvent, zone: str, *, whole: bool = False) -> dict[str, Any]:
    """A comment: when, by whom and what, cut if long unless `whole`."""
    at = local_time(event.created_at, zone) if event.created_at else None
    body = event.changes.get("body", "")
    cut = body[:MAX_COMMENT_SHOWN] + "…" if len(body) > MAX_COMMENT_SHOWN and not whole else body
    return compact({"at": at, "by": actor_view(event.actor), "body": cut})


def question_view(question: Question, zone: str) -> dict[str, Any]:
    """A question of an agent, and its answer once there is one."""
    return compact(
        {
            "task": {"id": question.task_id, "title": question.task_title},
            "by": actor_view(question.asked_by),
            "question": question.question,
            "asked_at": local_time(question.asked_at, zone),
            "answer": question.answer,
            "answered_at": local_time(question.answered_at, zone) if question.answered_at else None,
        }
    )


def _readable(attachment: Attachment) -> bool:
    """Whether `read_attachment` takes it, as far as its row tells."""
    if attachment.content_type in AUDIO_TYPES:
        return False
    return attachment.content_type not in IMAGE_TYPES or attachment.size <= MAX_IMAGE_SIZE


def attachment_view(attachment: Attachment, zone: str) -> dict[str, Any]:
    """A file of a task, without its content."""
    return compact(
        {
            "id": attachment.id,
            "filename": attachment.filename,
            "type": attachment.content_type,
            "size": attachment.size,
            "added": local_time(attachment.created_at, zone) if attachment.created_at else None,
            "readable": _readable(attachment) or None,
        }
    )
