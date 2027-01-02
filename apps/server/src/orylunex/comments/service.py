"""Comments are events of type "commented" of the task's history: listed, paged and deleted with it, and written
without changing the task (no new version: a comment never conflicts with an edit). A comment mentions an agent by its
actor id (`@7`) when that agent is a member of the task's project."""

import re
from collections.abc import Mapping
from datetime import datetime, timedelta

from orylunex.comments.repository import AgentMentionRepository
from orylunex.core.clock import Clock, utcnow
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_required, outside_code
from orylunex.history.models import TaskEvent
from orylunex.history.repository import EventRepository
from orylunex.tasks.models import ProjectsIn
from orylunex.tasks.numbers import NumberRepository

MAX_COMMENT_LENGTH = 50_000
"""As long as a task's description."""
COMMENTED = "commented"
# `@7`, on its own and outside code: not inside a word, an e-mail address or a longer token. ASCII digits only, as
# the web UI reads it.
AGENT_MENTION = re.compile(r"(?<![\w.@/-])@([1-9][0-9]{0,8})(?![\w-])")
MAX_AGENTS_MENTIONED = 20
MENTIONS_KEPT_IN_VIEW = timedelta(days=7)


class CommentService:
    def __init__(
        self,
        numbers: NumberRepository,
        events: EventRepository,
        mentions: AgentMentionRepository,
        clock: Clock = utcnow,
    ):
        self._numbers = numbers
        self._events = events
        self._mentions = mentions
        self._unit = events.atomic
        self._clock = clock

    @unit_of_work
    def add(self, task_id: int, body: str, *, note: bool = False) -> TaskEvent:
        """A comment on an active task or page, by whoever the services were built for (`actor` of build_services).
        `note`: an agent wrote it for its own next session."""
        body = clean_required(body, "A comment", MAX_COMMENT_LENGTH)
        holder = self._numbers.active(task_id)
        event = self._events.add(task_id, COMMENTED, {"body": body} | ({"note": True} if note else {}), self._clock())
        mentioned = [int(n) for n in AGENT_MENTION.findall(outside_code(body))]
        if mentioned and event.id is not None:
            self._mentions.add(
                event.id, task_id, mentioned, self._events.actor_id, MAX_AGENTS_MENTIONED, only_pm=holder.is_page
            )
        return event

    def mentioning(
        self, actor_id: int, projects: ProjectsIn, limit: int, read_at: Mapping[int, datetime]
    ) -> tuple[list[tuple[TaskEvent, str]], int]:
        """The comments on the active tasks of `projects` that mention the agent, of the last 7 days or since it last
        read that project (`read_at`) when that is longer ago, the newest first, each with its task's title, and how
        many."""
        since = self._clock() - MENTIONS_KEPT_IN_VIEW
        unread = {p: at for p, at in read_at.items() if at < since}
        return (
            self._mentions.of_actor(actor_id, projects, since, unread, limit),
            self._mentions.count_of_actor(actor_id, projects, since, unread),
        )

    def said(self, task_id: int, actor_id: int, since: datetime) -> bool:
        """Whether an actor commented on a task since then."""
        return self._mentions.said(task_id, actor_id, since)

    def newest(self, task_id: int, limit: int) -> tuple[list[TaskEvent], int]:
        """The newest comments of an active task or page, and how many it has."""
        self._numbers.active(task_id)
        return self._events.list(task_id, limit, only=(COMMENTED,)), self._events.count(task_id, only=(COMMENTED,))
