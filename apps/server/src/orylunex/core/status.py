"""Status categories, shared by tasks and the statuses of projects.

A project names and splits these categories into its own statuses; every rule of the app (blocking, completion,
critical path, overdue) works on the category only.
"""

from typing import Literal

# In workflow order. `missed` and `skipped` are system statuses of runs: no project status belongs to them.
CATEGORIES = ("open", "in_progress", "pending", "done")
StatusCategory = Literal["open", "in_progress", "pending", "done"]

# Categories of work that is not finished: it can be overdue, it blocks the tasks waiting for it.
UNFINISHED = ("open", "in_progress", "pending")

# The ends of work: the Done category, and the two system statuses that end a run.
FINISHED = ("done", "missed", "skipped")

# The status of a page of a wiki, which is a row of `tasks` but no work (migration 37): nothing else has it.
PAGE_STATUS = "none"
NO_PAGE = f"<> '{PAGE_STATUS}'"
"""SQL: what the status of a row of `tasks` is compared with to leave out the pages (`t.status {NO_PAGE}`). The status
and not the type, as the index of a project's tasks holds it."""

# UNFINISHED as an SQL list of literals (fixed text, so SQLite can match the partial index of unfinished tasks).
UNFINISHED_SQL = "(" + ", ".join(f"'{s}'" for s in UNFINISHED) + ")"
