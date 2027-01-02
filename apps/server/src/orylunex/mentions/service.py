"""Reading the mentions of a task: what its description names, and where it is named."""

import builtins
from collections.abc import Iterable

from orylunex.core.text import MAX_MENTIONS
from orylunex.mentions.repository import MentionRepository
from orylunex.tasks.models import ProjectsIn, Task
from orylunex.tasks.numbers import Numbered, NumberRepository

MAX_MENTIONED_IN = 50
"""How many of the tasks that mention a task are listed, the newest first."""


class MentionService:
    def __init__(self, mentions: MentionRepository, numbers: NumberRepository):
        self._mentions = mentions
        self._numbers = numbers

    def list(self, task_id: int) -> tuple[list[Task], list[Task]]:
        """The tasks an active task or page mentions, and the newest of those that mention it."""
        self._numbers.active(task_id)
        return self._mentions.mentioned(task_id), self._mentions.mentioned_in(task_id, MAX_MENTIONED_IN)

    def pages(self, number: int) -> tuple[builtins.list[Numbered], builtins.list[Numbered]]:
        """The pages an active task or page mentions, and the newest of those that mention it."""
        self._numbers.active(number)
        return self._mentions.pages_mentioned(number), self._mentions.pages_mentioned_in(number, MAX_MENTIONED_IN)

    def pages_within(self, number: int, projects: frozenset[int], limit: int) -> builtins.list[int]:
        """The active pages of `projects` that an active task or page mentions, then the newest `limit` of theirs that
        mention it."""
        self._numbers.active(number)
        mentioned = [p for p in self._mentions.pages_mentioned(number) if p.project_id in projects and not p.in_trash]
        return [p.id for p in (*mentioned, *self._mentions.pages_mentioned_in(number, limit, projects))]

    def named_pages(self, ids: builtins.list[int]) -> builtins.list[Numbered]:
        """As `named`, the pages."""
        return [n for n in self._numbers.many(sorted(set(ids))[:MAX_MENTIONS]).values() if n.is_page]

    def named(self, ids: builtins.list[int]) -> builtins.list[Task]:
        """The tasks a text names as `#12` (a comment, a question, an answer), to show each as a link."""
        return self._mentions.named(sorted(set(ids))[:MAX_MENTIONS])

    def count_mentioned_in(self, task_id: int) -> int:
        """How many active tasks mention `task_id`, all of them (list gives the newest only)."""
        return self._mentions.count_mentioned_in(task_id)

    def within(
        self, task_id: int, projects: ProjectsIn, limit: int
    ) -> tuple[builtins.list[Task], builtins.list[Task], int, int]:
        """For an active task or page: the active tasks of `projects` its description mentions; the newest `limit` of
        `projects` that mention it; how many of `projects` mention it, and how many elsewhere (Home included). The
        tasks it mentions elsewhere are neither listed nor counted:
        its text is the agent's to write, so a count would tell which numbers name a task."""
        self._numbers.active(task_id)
        mentioned = [t for t in self._mentions.mentioned(task_id) if not t.in_trash and projects.has(t)]
        inside, outside = self._mentions.count_mentioned_in_within(task_id, projects)
        return mentioned, self._mentions.mentioned_in_within(task_id, projects, limit), inside, outside

    def outside_counts(self, task_ids: Iterable[int], projects: ProjectsIn) -> dict[int, int]:
        """For those of `task_ids` that have any: how many active tasks of other projects than `projects` (Home
        included) mention each."""
        return self._mentions.mentioned_in_outside(task_ids, projects)
