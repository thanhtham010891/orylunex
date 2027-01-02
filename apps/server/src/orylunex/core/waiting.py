"""Whom a waiting question waits for: the one SQL rule that the web UI, the limits,
the team cards and the agents all read, so that they never disagree. Each condition reads `questions q` joined to its
task as `tasks t`.

A question to an agent waits for it while that agent is the active PM of the task's project, the PM has not passed it
on, no person has the task, and it was asked at most ESCALATE_AFTER ago; else it waits for the people, who
are also the recipient of the questions sent to no agent. The two conditions are complements over the
unanswered questions."""

from datetime import UTC, datetime, timedelta

ESCALATE_AFTER = timedelta(hours=4)
"""How long a question waits for the PM before it waits for the people."""

_THE_PMS = (
    "(EXISTS (SELECT 1 FROM actor_projects ap JOIN actors pa ON pa.id = ap.actor_id"
    " WHERE ap.project_id = t.project_id AND ap.actor_id = q.recipient_id AND ap.role = 'pm'"
    " AND pa.disabled_at IS NULL)"
    # Where a person has the task, agents only read (tasks/whose.py).
    " AND NOT EXISTS (SELECT 1 FROM actors ta WHERE ta.id = t.assignee_id AND ta.kind = 'human'))"
)


def cutoff(now: datetime) -> str:
    """The instant before which a question to the PM waits for the people, as stored: ISO, in UTC like `asked_at`."""
    if now.utcoffset() is None:
        raise ValueError("The clock gives instants with a time zone")
    return (now - ESCALATE_AFTER).astimezone(UTC).isoformat()


def owner_condition(before: str) -> tuple[str, tuple[object, ...]]:
    """` AND …`: an unanswered question that waits for the people. `before`: `cutoff(now)`."""
    return (
        " AND q.answer IS NULL AND (q.recipient_id IS NULL OR q.escalated_at IS NOT NULL OR q.asked_at < ?"
        f" OR NOT {_THE_PMS})",
        (before,),
    )


def pm_condition(before: str, pm_id: int | None = None) -> tuple[str, tuple[object, ...]]:
    """` AND …`: an unanswered question that waits for an agent, its PM (`pm_id`, if given)."""
    recipient, params = ("q.recipient_id = ?", (pm_id,)) if pm_id is not None else ("q.recipient_id IS NOT NULL", ())
    return (
        f" AND q.answer IS NULL AND {recipient} AND q.escalated_at IS NULL AND q.asked_at >= ? AND {_THE_PMS}",
        (*params, before),
    )
