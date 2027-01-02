"""The tool that reads the wiki of a project, and how the other reading tools name its pages."""

import hashlib
import json
from typing import Annotated, Any

from pydantic import Field, StrictInt, StrictStr, model_validator

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import PageRef, ProjectCode
from orylunex.assistant.access.view import MAX_LINKED, MAX_SESSION_COMMENTS
from orylunex.assistant.comments import comments_view
from orylunex.assistant.toolbox import Tool
from orylunex.assistant.views import actor_view, attachment_view, brief, compact, local_time
from orylunex.core.errors import InvalidError
from orylunex.core.http import StrictBody
from orylunex.wiki.models import PageTitle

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

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "read_wiki",
                "The wiki of a project: how things are now and what was learned, kept in pages. With `page`, one page"
                " in full: its text, its files (`read_attachment` takes the number of the page as `task`), the pages"
                " and the tasks it names or that name it, and its newest comments. With `project`, the titles of all"
                " its pages in the order of their tree (`below`: the page each is under; `empty`: it has no text), or"
                " with `text` too, the pages where those words stand. `agreed`: a person changed it last, or"
                " confirmed it; check any other against what you see before you rely on it. Pages share their numbers"
                " with tasks, but are no work: they have no status and nobody has them.",
                ReadWikiInput,
                self.read_wiki,
            ),
        ]
