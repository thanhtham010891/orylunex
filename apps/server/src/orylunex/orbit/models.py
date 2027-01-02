from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from orylunex.core.acting import EventActor


@dataclass(frozen=True)
class OrbitConfiguration:
    """The text of a project's `orbit.toml`, as an admin wrote it. Version 0: there is none yet."""

    project_id: int
    text: str = ""
    version: int = 0
    updated_at: datetime | None = None
    updated_by: EventActor | None = None


@dataclass(frozen=True)
class Orbit:
    """What was wanted last of a project's orbit, and not whether it runs: that is known by the program that manages
    the orbits."""

    project_id: int
    copy: str
    """Which copy of the repository is this project's: a random name, also in the copy's folder."""
    wanted: bool
    text: str
    """The configuration it was started with: a change holds from the next start."""
    text_version: int
    reason: str
    """Why it is off though no admin stopped it, as a code: of the runner, of its keeper, or `restored`, once a backup
    was put back. Empty when an admin did."""
    about: dict[str, Any] = field(default_factory=dict)
    changed_at: datetime | None = None
    changed_by: EventActor | None = None


@dataclass(frozen=True)
class OrbitQuestion:
    """Something an admin allows or refuses before a project's team uses it."""

    id: int
    project_id: int
    key: str
    """Names the content (runner/owner.py): an answer holds for it alone. What is before a colon is the kind."""
    title: str
    tasks: list[int]
    """Those that wait for the answer."""
    waits: bool
    """Refused, a task cannot go on as it is; else the team goes on without."""
    state: str
    """`open`, `allowed`, `refused` or `withdrawn`."""
    asked_at: datetime
    closed_at: datetime | None = None
    closed_by: EventActor | None = None

    @property
    def kind(self) -> str:
        return self.key.partition(":")[0] if ":" in self.key else "file"
