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
    """Why it stopped by itself, a code of runner/managed.py; empty when an admin stopped it."""
    about: dict[str, Any] = field(default_factory=dict)
    changed_at: datetime | None = None
    changed_by: EventActor | None = None
