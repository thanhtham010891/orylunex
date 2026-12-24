"""The notes that reach a session while it works: one file each, already written as the answer of a hook."""

import json
from pathlib import Path
from typing import Any

from orylunex.core.files import write_private

LONGEST = 9_000
"""Claude Code cuts what a hook adds at 10,000 characters."""
EVENT = "@EVENT@"
"""The hook puts its own event there: it answers after a tool, and after a failed one."""


class Inbox:
    def __init__(self, folder: Path):
        self.folder = folder
        self.last = 0  # the newest event put in

    def put(self, event: int, text: str) -> None:
        """A note, named by its event (0: the runner's own, which says so). It appears whole, by a rename."""
        if len(text) > LONGEST:
            text = text[:LONGEST] + "… (cut: read the rest with `get_task`)"
        answer = json.dumps({"hookSpecificOutput": {"hookEventName": EVENT, "additionalContext": text}})
        draft = self.folder / f"{event:015d}.draft"
        draft.unlink(missing_ok=True)
        write_private(draft, answer.encode())
        draft.replace(self.folder / f"{event:015d}.json")
        self.last = max(self.last, event)

    def add(self, notes: list[dict[str, Any]]) -> None:
        for note in notes:
            if note["event"] > self.last:
                kind = "a person" if note["by_a_person"] else "an agent who answered your question"
                self.put(note["event"], f"A message from {note['who']}, {kind}, on your task:\n{note['text']}")

    def taken(self) -> int:
        """The newest event the session was given; 0 for none."""
        return max((int(p.name.split(".")[0]) for p in self.folder.glob("*.taken")), default=0)
