from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_QUESTION_LENGTH = 2_000
MAX_ANSWER_LENGTH = 10_000


@dataclass(frozen=True)
class Question:
    """A question about a task, with the agent that asked it ({"id", "name", "kind"}; None: an assistant without a
    name) and the title of its task. `answer` is None while it waits. `recipient`: the agent it was sent to, its PM
    then ({"id", "name", "kind"}; None: the people); `answered_by`: who answered it (None: no answer yet);
    `escalated_at`: when it was passed on to the people, or the PM's tenure ended;
    `task_attachments`: how many files its task has."""

    id: int
    task_id: int
    task_title: str
    asked_by: dict[str, Any] | None
    question: str
    asked_at: datetime
    answer: str | None = None
    answered_at: datetime | None = None
    recipient: dict[str, Any] | None = None
    answered_by: dict[str, Any] | None = None
    escalated_at: datetime | None = None
    project_id: int | None = None
    task_attachments: int = 0

    @property
    def recipient_id(self) -> int | None:
        return self.recipient["id"] if self.recipient else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task": {"id": self.task_id, "title": self.task_title, "attachments": self.task_attachments},
            "asked_by": self.asked_by,
            "question": self.question,
            "asked_at": self.asked_at.isoformat(),
            "answer": self.answer,
            "answered_at": self.answered_at.isoformat() if self.answered_at else None,
            "asked_first": self.recipient,
            "answered_by": self.answered_by,
        }
