from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_TITLE_LENGTH = 100
MAX_BODY_LENGTH = 20_000
MAX_REPORTS_A_DAY = 20


@dataclass(frozen=True)
class Report:
    """A report to the people about a project, by the agent that posted it ({"id", "name", "kind"}; None: an agent
    since deleted). Kept as it was posted: nobody edits it."""

    id: int
    project_id: int
    author: dict[str, Any] | None
    title: str
    body: str
    created_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "author": self.author,
            "title": self.title,
            "body": self.body,
            "created_at": self.created_at.isoformat(),
        }
