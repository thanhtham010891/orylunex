"""The fields of a task, and of the template of a schedule: their limits and how a value is checked and cleaned
before it is stored."""

from datetime import date, time

from orylunex.core.errors import InvalidError
from orylunex.core.text import search_key
from orylunex.tasks.models import Task, TaskType

MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 50000
MAX_TAGS = 10
MAX_TAG_LENGTH = 30


def clean_tags(tags: list[str], *, removing: bool = False, what: str = "task") -> list[str]:
    """Tags as stored. Tags to remove may be digits only, as one may have been stored before that was refused."""
    cleaned = sorted({search_key(t.strip()) for t in tags if t.strip()})
    if len(cleaned) > MAX_TAGS:
        raise InvalidError(f"A {what} can have at most {MAX_TAGS} tags")
    for tag in cleaned:
        if len(tag) > MAX_TAG_LENGTH:
            raise InvalidError(f"Tags must be at most {MAX_TAG_LENGTH} characters")
        if any(ch.isspace() or ch in ",#" for ch in tag):
            raise InvalidError("Tags must not contain spaces, commas or '#'")
        if tag.isdigit() and not removing:
            raise InvalidError("A tag must not be only digits: #12 names task 12")
    return cleaned


def check_stays_in_project(current: int | None, new: int | None, what: str) -> None:
    """A task or schedule may join a project from Home, never leave one."""
    if current is not None and new != current:
        raise InvalidError(f"A {what} cannot leave its project")


def check_dates(
    start: date | None, due: date | None, start_time: time | None = None, due_time: time | None = None
) -> None:
    """A time of day needs its date; a task ends after it starts."""
    if start_time is not None and start is None:
        raise InvalidError("start_time needs a start_date")
    if due_time is not None and due is None:
        raise InvalidError("due_time needs a due date")
    if start is not None and due is not None:
        if start > due:
            raise InvalidError("start_date must be on or before the due date")
        if start == due and start_time is not None and due_time is not None and start_time >= due_time:
            raise InvalidError("start_time must be before due_time on the same day")


def check_type_rules(task: Task) -> None:
    """Fields a type requires or forbids."""
    if task.type == TaskType.MILESTONE:
        if task.due is None:
            raise InvalidError("A milestone needs a due date")
        if task.start_date is not None:
            raise InvalidError("A milestone is a point in time: it has no start date")
