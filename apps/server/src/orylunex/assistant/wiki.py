"""The tools that read the wiki of a project and, for its PM, write it; and how the other reading tools name its
pages."""

import hashlib
import json
from typing import Annotated, Any

from pydantic import Field, StrictInt, StrictStr, model_validator

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import PageRef, ProjectCode
from orylunex.assistant.access.view import MAX_LINKED, MAX_SESSION_COMMENTS
from orylunex.assistant.comments import comments_view
from orylunex.assistant.inputs import Why
from orylunex.assistant.toolbox import Tool, about
from orylunex.assistant.views import actor_view, attachment_view, brief, compact, local_time
from orylunex.core.errors import InvalidError
from orylunex.core.http import Id, StrictBody
from orylunex.tasks.fields import MAX_TAG_LENGTH, MAX_TAGS
from orylunex.tasks.inputs import Description, Title
from orylunex.wiki.models import PagePatch, PageTitle

MAX_FOUND = 30


class ReadWikiInput(StrictBody):
    page: Annotated[PageRef | None, Field(description="The number of a page, to read it")] = None
    project: Annotated[
        ProjectCode | None, Field(description="Instead of `page`, a project's code: its pages, or those with `text`")
    ] = None
    text: Annotated[
        StrictStr, Field(max_length=100, description="With `project`: words as they stand in the title or the text")
    ] = ""
    comments_offset: Annotated[
        StrictInt, Field(ge=0, le=MAX_SESSION_COMMENTS, description="With `page`: how many comments to skip")
    ] = 0

    @model_validator(mode="after")
    def _one(self) -> "ReadWikiInput":
        if (self.page is None) == (self.project is None):
            raise InvalidError("Give either page or project")
        if self.page is not None and self.text:
            raise InvalidError("text goes with project, not with page")
        return self


Version = Annotated[Id, Field(description="The version of the page you read")]


class WritePageInput(StrictBody):
    project: Annotated[
        ProjectCode | None, Field(description="For a new page: the code of a project where you are the PM")
    ] = None
    page: Annotated[PageRef | None, Field(description="Instead of `project`, the page to change")] = None
    version: Annotated[Version | None, Field(description="With `page`: the version you read")] = None
    title: Title | None = None
    text: Annotated[Description | None, Field(description="Markdown: the whole text, which replaces the old one")] = (
        None
    )
    tags: Annotated[
        list[Annotated[StrictStr, Field(max_length=MAX_TAG_LENGTH)]] | None,
        Field(
            max_length=MAX_TAGS,
            description="All its tags, without spaces, commas or '#'. A task that shares one names the page",
        ),
    ] = None
    below: Annotated[
        PageRef | None, Field(description="The page it goes under; null: the top. Left out, a page stays where it is")
    ] = None
    before: Annotated[
        PageRef | None, Field(description="The page it goes right before. Left out, it goes last under `below`")
    ] = None
    why: Why = None

    @model_validator(mode="after")
    def _one(self) -> "WritePageInput":
        if (self.page is None) == (self.project is None):
            raise InvalidError("Give either page, to change it, or project, for a new page")
        if (self.page is None) != (self.version is None):
            raise InvalidError("version goes with page")
        if self.page is None and self.title is None:
            raise InvalidError("A new page needs a title")
        if self.page is not None and not (self.changes() or self.moves):
            raise InvalidError("Give what changes: title, text, tags, below or before")
        return self

    def changes(self) -> PagePatch:
        given: PagePatch = {}
        if self.title is not None:
            given["title"] = self.title
        if self.text is not None:
            given["text"] = self.text
        if self.tags is not None:
            given["tags"] = self.tags
        return given

    @property
    def moves(self) -> bool:
        return "below" in self.model_fields_set or self.before is not None


class TrashPageInput(StrictBody):
    page: PageRef
    version: Version
    why: Why = None


def page_row(page: PageTitle) -> dict[str, Any]:
    """A page as others name it. `agreed`: a person stands behind what it says."""
    return compact({"id": page.id, "title": page.title, "agreed": page.agreed or None})


def tree_view(pages: list[PageTitle]) -> dict[str, Any] | None:
    """The titles of a wiki, in the order of its tree, with a hash that tells when this list is another one. None: the
    project has no page."""
    if not pages:
        return None
    rows = [page_row(p) | compact({"below": p.parent_id, "empty": p.empty or None}) for p in pages]
    return {"hash": hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16], "pages": rows}


class Wiki:
    def __init__(self, access: Access):
        self._a = access

    def read_wiki(self, data: ReadWikiInput) -> dict[str, Any]:
        if data.page is not None:
            return self._page(data.page, data.comments_offset)
        project_id, pages = self._a.resolved.project(data.project or ""), self._a.view.pages
        code = self._a.membership.code_of(project_id)
        if not data.text.strip():
            return compact({"project": code, "wiki": tree_view(pages.tree(project_id))})
        found, total = pages.search(project_id, data.text, MAX_FOUND)
        rows = [page_row(f.page) | compact({"excerpt": f.text}) for f in found]
        return {"project": code, "pages": rows} | compact({"pages_left_out": total - len(rows) or None})

    def _page(self, page_id: int, comments_offset: int) -> dict[str, Any]:
        view = self._a.view
        zone, page = view.timezone(), view.pages.get(page_id)
        linked = view.pages.linked(page_id)
        mentions, mentioned_in, total = view.pages.tasks_linked(page_id, MAX_LINKED)
        return compact(
            {
                "page": compact(
                    {
                        "id": page.id,
                        "title": page.title,
                        "project": view.membership.code_of(page.project_id or 0),
                        "version": page.version,
                        "tags": page.tags,
                        "below": page.parent_id,
                        "text": page.text,
                        "edited_by": actor_view(page.edited_by),
                        "edited_at": local_time(page.edited_at, zone),
                        "agreed": page.agreed or None,
                        "confirmed_by": actor_view(page.confirmed_by),
                    }
                ),
                "waiting": view.pages.waiting(page),
                "pages": [page_row(p) for p in linked[:MAX_LINKED]],
                "pages_left_out": max(0, len(linked) - MAX_LINKED) or None,
                "mentions": [brief(t) for t in mentions[:MAX_LINKED]],
                "mentions_left_out": max(0, len(mentions) - MAX_LINKED) or None,
                "mentioned_in": [brief(t) for t in mentioned_in],
                "mentioned_in_left_out": max(0, total - len(mentioned_in)) or None,
                "attachments": [attachment_view(a, zone) for a in view.attachments(page_id)],
                **comments_view(view, page_id, comments_offset, own=False),
            }
        )

    def _place(self, data: WritePageInput) -> tuple[int | None, int | None]:
        """Below which page, and right before which one: alone, `before` says both."""
        if data.before is not None and "below" not in data.model_fields_set:
            return self._a.view.pages.get(data.before).parent_id, data.before
        return data.below, data.before

    def write_page(self, data: WritePageInput) -> dict[str, Any]:
        writes, place = self._a.writes.pages, self._place(data) if data.moves else None
        if data.page is None:
            project_id, (below, before) = self._a.resolved.project(data.project or ""), place or (None, None)
            page = writes.add(project_id, data.title or "", data.text or "", data.tags or [], below, before)
        else:
            with about(f"page {data.page}"):
                page = writes.change(data.page, data.version or 0, data.changes(), place)
        row = {"id": page.id, "title": page.title, "version": page.version, "below": page.parent_id}
        return {"page": compact(row | {"agreed": page.agreed or None})}

    def trash_page(self, data: TrashPageInput) -> dict[str, Any]:
        with about(f"page {data.page}"):
            gone = self._a.writes.pages.trash(data.page, data.version)
        return {"trashed": gone, "can_be_restored_for_days": self._a.view.trash_retention_days()}

    def writing_tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "write_page",
                "As the PM of a project: make a page of its wiki, or change the title, the text, the tags or the place"
                " of one. Only what you give is changed. A page that a person stands behind (`agreed`) changes once a"
                " person agreed: say `why`. Until then it reads as before, and `read_wiki` shows you what waits. Write"
                " one subject a page, short and as it is now; what the Brief, a task or the code says already is not"
                " repeated there.",
                WritePageInput,
                self.write_page,
                writes=True,
                destructive=True,
                changes=lambda _data: 1,
            ),
            Tool(
                "trash_page",
                "As the PM of a project: move a page of its wiki to the trash, with all pages below it. It waits until"
                " a person agreed when one stands behind any of them (`agreed`): say `why`. People can restore them,"
                " until the number of days in the answer has passed.",
                TrashPageInput,
                self.trash_page,
                writes=True,
                destructive=True,
                changes=lambda _data: 1,
            ),
        ]

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "read_wiki",
                "The wiki of a project: how things are now and what was learned, kept in pages. With `page`, one page"
                " in full: its text, its files (`read_attachment` takes the number of the page as `task`), the pages"
                " and the tasks it names or that name it, its newest comments and, for the PM, what it proposed for the"
                " page and waits for a person (`waiting`). With `project`, the titles of all"
                " its pages in the order of their tree (`below`: the page each is under; `empty`: it has no text), or"
                " with `text` too, the pages where those words stand. `agreed`: a person changed it last, or"
                " confirmed it; check any other against what you see before you rely on it. Pages share their numbers"
                " with tasks, but are no work: they have no status and nobody has them.",
                ReadWikiInput,
                self.read_wiki,
            ),
        ]
