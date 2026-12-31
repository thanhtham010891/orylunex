from dataclasses import dataclass
from datetime import datetime

from orylunex.core.acting import EventActor


@dataclass(frozen=True)
class OrbitConfiguration:
    """The text of a project's `orbit.toml`, as an admin wrote it. Version 0: there is none yet."""

    project_id: int
    text: str = ""
    version: int = 0
    updated_at: datetime | None = None
    updated_by: EventActor | None = None
