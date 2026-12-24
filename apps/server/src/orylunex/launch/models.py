"""What the file of an agent team is written from: the owner's machine and each agent's choices."""

from dataclasses import dataclass
from typing import Literal

Model = Literal["opus", "sonnet"]
"""A choice, not free text: it goes into a command."""
Does = Literal["develop", "review", "test", "plan"]

MAX_AGENTS = 20


@dataclass(frozen=True)
class Machine:
    """The owner's machine, as the dialog's fields above the list give it."""

    repository: str
    base_branch: str
    check_command: str
    mcp_url: str
    setup: str
    merge_status: str


@dataclass(frozen=True)
class FileAgent:
    """One agent of an orbit file, with its new token."""

    public_id: str
    name: str
    does: Does
    model: Model
    token: str
