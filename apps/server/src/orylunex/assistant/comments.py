"""The comments of a task or of a page of a wiki, as an answer shows them."""

from typing import Any

from orylunex.actors.models import ActorKind
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.views import MAX_COMMENT_SHOWN, comment_view
from orylunex.history.models import TaskEvent

COMMENTS = 5
COMMENT_CHARACTERS = 40_000
"""How much of the comments of a task one answer holds, but for a single longer one: longer answers are cut. To a
session of one task they are its only memory."""


def _whole(comment: TaskEvent, own: bool) -> bool:
    """Whether a comment is read in full: those of people, and all of the calling session's own task."""
    return own or (comment.actor or {}).get("kind") == ActorKind.HUMAN


def comments_view(view: MemberView, number: int, start: int, *, own: bool) -> dict[str, Any]:
    """The comments to show from `start` on, as many as fit in COMMENT_CHARACTERS, how many are left out after them, and
    where the next ones start. The newest ones, COMMENTS at most; for the session of the task (`own`) all, those of
    people first."""
    found, total = view.session_comments(number) if own else view.comments(number, start + COMMENTS)
    shown: list[TaskEvent] = []
    characters = 0
    for event in found[start:]:
        length = len(str(event.changes.get("body", "")))
        characters += length if _whole(event, own) else min(length, MAX_COMMENT_SHOWN)
        if shown and characters > COMMENT_CHARACTERS:
            break
        shown.append(event)
    left = max(0, total - start - len(shown))
    zone = view.timezone()
    return {
        "comments": [comment_view(e, zone, whole=_whole(e, own)) for e in shown],
        "comments_left_out": left or None,
        "comments_next_offset": start + len(shown) if left and shown else None,
    }
