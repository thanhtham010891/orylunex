"""How many changes the agents of a project made today: counted in the database, per project and org day, so that every
process, agent and session shares one count; and how many each session made in all."""

from collections.abc import Callable, Mapping
from datetime import date, timedelta

from orylunex.assistant.errors import ToolError
from orylunex.assistant.repository import ChangeRepository
from orylunex.core.db import Database

DEFAULT_MAX_CHANGES = 1_000
"""Items the agents of one project may change per org day (`orylunex mcp --max-changes`): tasks created, changed,
claimed, released or trashed, dependencies, comments, questions, answers, files, reports, proposals. Dry runs and
refused calls do not count, nor does a proposal once more when it runs."""
MAX_PER_SESSION = 200
"""Those of one session of a runner, of any day."""
KEPT_DAYS = 7
"""Counts older than this many days are deleted: only today's is read."""

DAILY_LIMIT = (
    "The agents of {code} may make {max} changes a day, and {left} more today: this call has {n}. They may go on"
    " tomorrow."
)
SESSION_LIMIT = "This session may make {max} changes, and {left} more: this call has {n}. Stop when none is left."


class ChangeLedger:
    """The counts one caller spends from (its toolbox holds one). `today`: the org's date, from the injected clock.
    `session`: the id of the session its token is for, if it is one's."""

    def __init__(self, db: Database, maximum: int, today: Callable[[], date], session: int | None = None):
        self._changes = ChangeRepository(db)
        self.maximum = maximum
        self._today = today
        self._session = session

    def left(self, project_id: int) -> int:
        """The changes the agents of a project may still make today."""
        return max(0, self.maximum - self._changes.count(project_id, self._today()))

    def take(self, counts: Mapping[int, int], code_of: Callable[[int], str]) -> None:
        """Inside the call's write transaction: refuses (ToolError, the text without "Nothing was changed.") if a
        project's count, or their sum for a session, is more than what is left, else adds them. Undone with the call
        if the call fails."""
        today, total = self._today(), sum(counts.values())
        if self._session is not None and total:
            left = max(0, MAX_PER_SESSION - self._changes.of_session(self._session))
            if total > left:
                raise ToolError(SESSION_LIMIT.format(max=MAX_PER_SESSION, left=left, n=total))
            self._changes.add_to_session(self._session, total)
        for project_id, count in sorted(counts.items()):
            left = self.left(project_id)
            if count > left:
                raise ToolError(DAILY_LIMIT.format(code=code_of(project_id), max=self.maximum, left=left, n=count))
            if count:
                self._changes.add(project_id, today, count, today - timedelta(days=KEPT_DAYS))
