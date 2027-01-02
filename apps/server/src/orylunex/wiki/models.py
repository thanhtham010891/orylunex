"""A page is a row of `tasks` (it has a number, a text, comments, files and a history) with a type and a status no work
has. In the code it is no Task: what lists or counts work cannot pick one up."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypedDict

from orylunex.actors.models import ActorKind

MAX_LEVELS = 4
MAX_PAGES = 200
"""The pages of one project, those in the trash left out."""
KEPT_TEXTS = 20
"""The old texts kept of each page, the newest ones, at most KEPT_BYTES of them, but always the newest."""
KEPT_BYTES = 500_000

EXCERPT = 160
"""The most characters of a page's text that a list shows."""
START_READ = 1_000
"""How much of a text is read to show its first line."""

ActorRef = dict[str, Any]


class PagePatch(TypedDict, total=False):
    """What an edit of a page may change: only the fields given are."""

    title: str
    text: str
    tags: list[str]


@dataclass(frozen=True)
class PageTitle:
    """A page as the tree shows it. `agreed`: a person stands behind its text."""

    id: int
    title: str
    parent_id: int | None
    agreed: bool
    empty: bool


@dataclass(frozen=True)
class Page:
    """One page. `edited_by`: who last changed its title, text, tags or files. `confirmed_by`: the person who agreed to
    what an agent wrote. `trashed_with`: the page whose trashing took this one along."""

    id: int
    project_id: int | None
    title: str
    text: str
    content_id: str
    edited_by: ActorRef
    edited_at: datetime
    created_at: datetime
    updated_at: datetime
    tags: list[str] = field(default_factory=list)
    parent_id: int | None = None
    confirmed_by: ActorRef | None = None
    confirmed_at: datetime | None = None
    trashed_with: int | None = None
    deleted_at: datetime | None = None
    version: int = 1

    @property
    def in_trash(self) -> bool:
        return self.deleted_at is not None

    @property
    def agreed(self) -> bool:
        """A person stands behind this text: one wrote it last, or confirmed it."""
        return self.confirmed_by is not None or self.edited_by["kind"] == ActorKind.HUMAN


@dataclass(frozen=True)
class Excerpt:
    """A page in a list, with a line of its text: the one that was looked for, or the first."""

    page: PageTitle
    text: str


@dataclass(frozen=True)
class TrashedPage:
    """A page in the trash, with how many pages go where it goes, itself included."""

    id: int
    title: str
    project_id: int | None
    deleted_at: datetime
    trashed_with: int | None
    pages: int


@dataclass(frozen=True)
class TextChange:
    """What one change did to the text of a page, or several when those between kept none. `text`: the one it replaced.
    `before`, `after`: to compare, with every box unticked, or a tick would show as part of another change."""

    text: str
    before: str
    after: str


def page_ref(page: Page) -> dict[str, Any]:
    """How a page is named in an event."""
    return {"id": page.id, "title": page.title}
