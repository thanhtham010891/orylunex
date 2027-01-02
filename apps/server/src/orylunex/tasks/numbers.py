"""What a number names. Tasks and the pages of the wikis share their numbers, and what hangs on a number (comments,
files, the history) is the same for both."""

import json
from collections.abc import Iterable
from dataclasses import dataclass

from orylunex.core.repository import Repository
from orylunex.tasks.lookup import TaskNotFoundError


@dataclass(frozen=True)
class Numbered:
    """A task, or a page (`is_page`), by its number."""

    id: int
    title: str
    project_id: int | None
    is_page: bool
    in_trash: bool


class NumberRepository(Repository):
    def many(self, numbers: Iterable[int]) -> dict[int, Numbered]:
        """What those of `numbers` name that name anything, in the trash too."""
        rows = self._db.query(
            "SELECT t.id, c.title, t.project_id, t.status = 'none' AS is_page, t.deleted_at IS NOT NULL AS in_trash"
            " FROM tasks t JOIN contents c ON c.id = t.content_id WHERE t.id IN (SELECT value FROM json_each(?))"
            " ORDER BY t.id",
            (json.dumps(list(numbers)),),
        )
        return {
            r["id"]: Numbered(r["id"], r["title"], r["project_id"], bool(r["is_page"]), bool(r["in_trash"]))
            for r in rows
        }

    def active(self, number: int) -> Numbered:
        """The active task or page of this number. What is in the trash is treated as not found."""
        found = self.many([number]).get(number)
        if found is None or found.in_trash:
            raise TaskNotFoundError(f"Task {number} not found")
        return found
