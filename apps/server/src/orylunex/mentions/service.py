"""Reading the mentions of a task: what its description names, and where it is named."""

import builtins
from collections.abc import Iterable

from orylunex.core.text import MAX_MENTIONS
from orylunex.mentions.repository import MentionRepository
from orylunex.tasks.lookup import active_task
from orylunex.tasks.models import Task
from orylunex.tasks.repository import TaskRepository

MAX_MENTIONED_IN = 50
"""How many of the tasks that mention a task are listed, the newest first."""


class MentionService:
    def __init__(self, mentions: MentionRepository, tasks: TaskRepository):
        self._mentions = mentions
        self._tasks = tasks

    def list(self, task_id: int) -> tuple[list[Task], list[Task]]:
        """The tasks an active task mentions, and the newest of those that mention it."""
        task = active_task(self._tasks, task_id)
        return self._mentions.mentioned(task), self._mentions.mentioned_in(task_id, MAX_MENTIONED_IN)

    def named(self, ids: builtins.list[int]) -> builtins.list[Task]:
        """The tasks a text names as `#12` (a comment, a question, an answer), to show each as a link."""
        return self._mentions.named(sorted(set(ids))[:MAX_MENTIONS])

    def count_mentioned_in(self, task_id: int) -> int:
        """How many active tasks mention `task_id`, all of them (list gives the newest only)."""
        return self._mentions.count_mentioned_in(task_id)

    def within(
        self, task_id: int, projects: frozenset[int], limit: int
    ) -> tuple[builtins.list[Task], builtins.list[Task], int, int]:
        """For an active task: the active tasks of `projects` its description mentions; the newest `limit` of
        `projects` that mention it; how many of `projects` mention it, and how many elsewhere (Home included). The
        tasks it mentions elsewhere are neither listed nor counted:
        its text is the agent's to write, so a count would tell which numbers name a task."""
        task = active_task(self._tasks, task_id)
        mentioned = [t for t in self._mentions.mentioned(task) if not t.in_trash and t.project_id in projects]
        inside, outside = self._mentions.count_mentioned_in_within(task_id, projects)
        return mentioned, self._mentions.mentioned_in_within(task_id, projects, limit), inside, outside

    def outside_counts(self, task_ids: Iterable[int], projects: frozenset[int]) -> dict[int, int]:
        """For those of `task_ids` that have any: how many active tasks of other projects than `projects` (Home
        included) mention each."""
        return self._mentions.mentioned_in_outside(task_ids, projects)
