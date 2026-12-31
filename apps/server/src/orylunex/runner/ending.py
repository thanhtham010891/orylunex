"""Why a team ends by itself."""

from typing import Any


class TeamEndsError(Exception):
    """The team cannot start, or go on, whatever it tries: why, in words, and a fixed `kind` for the web app.
    `about`: what it needs a decision on. No InvalidError: that is a ValueError, which only makes a task stuck."""

    def __init__(self, why: str, kind: str = "unknown", **about: Any):
        super().__init__(why)
        self.kind, self.about = kind, about
