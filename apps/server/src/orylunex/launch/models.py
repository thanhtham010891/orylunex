"""What the orbit file of a team is written from: the owner's machine, and the lead with its model."""

from dataclasses import dataclass
from typing import Literal

Model = Literal["opus", "sonnet"]
"""A choice, not free text: it goes into a command."""


@dataclass(frozen=True)
class Machine:
    """The owner's machine, as the dialog's fields give it."""

    repository: str
    base_branch: str
    check_command: str
    mcp_url: str
    setup: str
    claude_config_dir: str = ""


@dataclass(frozen=True)
class FileLead:
    """The PM of the project, with its new token."""

    public_id: str
    model: Model
    token: str
