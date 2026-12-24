"""How many changes an agent made today: counted in the database, per
agent, token and org day, so that every process and both transports share one count, and a scheduled agent that starts
a new process for each work cycle is still bounded per day."""

from collections.abc import Callable
from datetime import date, timedelta

from orylunex.assistant.errors import ToolError
from orylunex.assistant.repository import ChangeRepository
from orylunex.core.db import Database

DEFAULT_MAX_CHANGES = 200
"""Items one agent may change per org day, per token (`orylunex mcp --max-changes`): tasks created, changed, claimed,
released or trashed, dependencies, comments, questions, answers, files, reports. Dry runs and refused calls do not
count."""
KEPT_DAYS = 7
"""Counts older than this many days are deleted: only today's is read."""

DAILY_LIMIT = (
    "This agent may make {max} changes a day, and {left} more today: this call has {n}. It may go on tomorrow, or an"
    " admin may give it a new token."
)


class ChangeLedger:
    """The count of one database (an agent's toolbox holds one). `today`: the org's date, from the injected clock."""

    def __init__(self, db: Database, maximum: int, today: Callable[[], date]):
        self._changes = ChangeRepository(db)
        self.maximum = maximum
        self._today = today

    def spent(self, actor_id: int, token_generation: int) -> int:
        """The changes counted today for this agent and token."""
        return self._changes.count(actor_id, token_generation, self._today())

    def left(self, actor_id: int, token_generation: int) -> int:
        """The changes this agent may still make today."""
        return max(0, self.maximum - self.spent(actor_id, token_generation))

    def take(self, actor_id: int, token_generation: int, count: int) -> None:
        """Inside the call's write transaction: refuses (ToolError, the text without "Nothing was changed.") if `count`
        is more than what is left today, else adds it. Undone with the call if the call fails."""
        if count <= 0:
            return
        today = self._today()
        left = self.maximum - self.spent(actor_id, token_generation)
        if count > left:
            raise ToolError(DAILY_LIMIT.format(max=self.maximum, left=max(left, 0), n=count))
        self._changes.add(actor_id, token_generation, today, count, today - timedelta(days=KEPT_DAYS))
