"""HTTP routes of the wiki. A page is made, read and changed here; its comments, files and history are at the routes of
tasks, by its number."""

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from fastapi.params import Depends as DependsParam

from orylunex.core.http import (
    MAX_OFFSET,
    MAX_PAGE_SIZE,
    Guard,
    Id,
    PathId,
    ResponseModel,
    StrictBody,
    VersionedBody,
    allow_query,
)
from orylunex.tasks.inputs import Description, Tags, Title
from orylunex.tasks.serializer import ActorRefOut
from orylunex.wiki.models import Excerpt, Page, PageTitle, TrashedPage
from orylunex.wiki.service import WikiService

MAX_QUERY_LENGTH = 100
MAX_FOUND = 50


class PlaceIn(StrictBody):
    """Where a page goes: below `parent_id` (null: at the top of the tree), right `before` or `after` a page there, or
    last without them."""

    parent_id: Id | None = None
    before: Id | None = None
    after: Id | None = None


class PageCreate(PlaceIn):
    title: Title
    text: Description = ""
    tags: Tags = []


class PageUpdate(VersionedBody):
    """Only fields sent are changed. Refused with 409 if `version` is not the current version."""

    _non_nullable = ("title", "text", "tags")

    title: Title | None = None
    text: Description | None = None
    tags: Tags | None = None


class VersionIn(StrictBody):
    """Refused with 409 if `version` is not the current version: what was read is no longer what the page says."""

    version: Id


class RestoreIn(StrictBody):
    """`project_id`: where a page goes whose project was deleted; any other goes back to its own."""

    project_id: Id | None = None


class PageTitleOut(ResponseModel):
    """A page in the tree. `agreed`: a person stands behind its text. `empty`: it has none."""

    id: int
    title: str
    parent_id: int | None
    agreed: bool
    empty: bool


class ExcerptOut(PageTitleOut):
    """A page in a list, with a line of its text (`excerpt`, at most 160 characters and its ellipses): the one the
    words of a search stand in, or the first. Markdown, without what starts the line."""

    excerpt: str


class PageOut(ResponseModel):
    """One page. `edited_by`, `edited_at`: who changed its title, text, tags or files last. `confirmed_by`: the person
    who agreed to what an agent wrote. `agreed`: a person wrote it last, or confirmed it. `old_texts`: the entries of
    its history whose old text can still be read. `below`: the pages right below this one, in their order.
    `trashed_with`: the page whose trashing took this one along."""

    id: int
    project_id: int | None
    parent_id: int | None
    title: str
    text: str
    tags: list[str]
    edited_by: ActorRefOut
    edited_at: str
    confirmed_by: ActorRefOut | None
    confirmed_at: str | None
    agreed: bool
    old_texts: list[int]
    below: list[ExcerptOut]
    created_at: str
    updated_at: str
    deleted_at: str | None
    trashed_with: int | None
    version: int


class TextChangeOut(ResponseModel):
    """What one change did to the text of a page, or several when those between kept none. `text`: the one it replaced,
    as it was, to restore it. `before` and `after`: to compare, with every box unticked, as ticking is no change of the
    text."""

    text: str
    before: str
    after: str


class TrashedPageOut(ResponseModel):
    """A page in the trash. `pages`: how many are restored, or deleted for good, with it, itself included.
    `trashed_with`: the page whose trashing took it along; null when it was trashed by itself."""

    id: int
    title: str
    project_id: int | None
    deleted_at: str
    purge_at: str | None
    trashed_with: int | None
    pages: int


def _title(page: PageTitle) -> dict[str, Any]:
    return {
        "id": page.id,
        "title": page.title,
        "parent_id": page.parent_id,
        "agreed": page.agreed,
        "empty": page.empty,
    }


def _excerpt(found: Excerpt) -> dict[str, Any]:
    return {**_title(found.page), "excerpt": found.text}


def page_out(wiki: WikiService, page: Page) -> dict[str, Any]:
    def text(at: datetime | None) -> str | None:
        return at.isoformat() if at else None

    return {
        "id": page.id,
        "project_id": page.project_id,
        "parent_id": page.parent_id,
        "title": page.title,
        "text": page.text,
        "tags": page.tags,
        "edited_by": page.edited_by,
        "edited_at": text(page.edited_at),
        "confirmed_by": page.confirmed_by,
        "confirmed_at": text(page.confirmed_at),
        "agreed": page.agreed,
        "old_texts": wiki.kept_texts(page.id),
        "below": [_excerpt(p) for p in wiki.below(page.id)],
        "created_at": text(page.created_at),
        "updated_at": text(page.updated_at),
        "deleted_at": text(page.deleted_at),
        "trashed_with": page.trashed_with,
        "version": page.version,
    }


def router(
    wiki: WikiService, guarded: Guard, admin: Sequence[DependsParam], after_purge: Callable[[], object]
) -> APIRouter:
    """`admin`: the checks of the routes that delete for good; `after_purge` runs after them."""
    api = APIRouter(prefix="/api")

    def one(action: Callable[[], Page]) -> dict[str, Any]:
        return guarded(lambda: page_out(wiki, action()))

    @api.get("/projects/{project_id}/wiki", response_model=list[PageTitleOut], dependencies=allow_query())
    def read_tree(project_id: PathId) -> list[dict[str, Any]]:
        """Every page of the project (at most 200), without its text, those of one parent in their order."""
        return guarded(lambda: [_title(p) for p in wiki.tree(project_id)])

    @api.get("/projects/{project_id}/wiki/search", response_model=list[ExcerptOut], dependencies=allow_query("q"))
    def search_pages(
        response: Response, project_id: PathId, q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY_LENGTH)]
    ) -> list[dict[str, Any]]:
        """The first 50 pages of the project with `q` in their title or text, those with it in the title first. Any
        case, and words typed without accents are found with any. `X-Total-Count`: how many there are."""

        def run() -> list[dict[str, Any]]:
            found, total = wiki.search(project_id, q, MAX_FOUND)
            response.headers["X-Total-Count"] = str(total)
            return [_excerpt(p) for p in found]

        return guarded(run)

    @api.post("/projects/{project_id}/wiki", status_code=201, response_model=PageOut, dependencies=allow_query())
    def create_page(project_id: PathId, body: PageCreate) -> dict[str, Any]:
        return one(
            lambda: wiki.add(
                project_id, body.title, body.text, body.tags, body.parent_id, before=body.before, after=body.after
            )
        )

    @api.get("/wiki/{page_id}", response_model=PageOut, dependencies=allow_query())
    def read_page(page_id: PathId) -> dict[str, Any]:
        return one(lambda: wiki.get(page_id))

    @api.patch("/wiki/{page_id}", response_model=PageOut, dependencies=allow_query())
    def update_page(page_id: PathId, body: PageUpdate) -> dict[str, Any]:
        changes = body.changes()
        return one(lambda: wiki.update(page_id, expected_version=body.version, **changes))

    @api.put("/wiki/{page_id}/place", response_model=PageOut, dependencies=allow_query())
    def move_page(page_id: PathId, body: PlaceIn) -> dict[str, Any]:
        """Move a page with what is below it. Its version stays: the last move wins."""
        return one(lambda: wiki.move(page_id, body.parent_id, before=body.before, after=body.after))

    @api.put("/wiki/{page_id}/confirmation", response_model=PageOut, dependencies=allow_query())
    def confirm_page(page_id: PathId, body: VersionIn) -> dict[str, Any]:
        """The signed-in person stands behind what an agent wrote."""
        return one(lambda: wiki.confirm(page_id, body.version))

    @api.delete("/wiki/{page_id}/confirmation", response_model=PageOut, dependencies=allow_query())
    def take_back_confirmation(page_id: PathId) -> dict[str, Any]:
        return one(lambda: wiki.take_back(page_id))

    @api.get("/wiki/{page_id}/texts/{event_id}", response_model=TextChangeOut, dependencies=allow_query())
    def read_old_text(page_id: PathId, event_id: PathId) -> dict[str, Any]:
        """What one change of the text, an entry of the history of the page, replaced, and what it left."""

        def run() -> dict[str, Any]:
            change = wiki.text_change(page_id, event_id)
            return {"text": change.text, "before": change.before, "after": change.after}

        return guarded(run)

    @api.delete("/wiki/{page_id}", response_model=PageOut, dependencies=allow_query("version"))
    def delete_page(
        page_id: PathId,
        version: Annotated[int, Query(ge=1, description="The version the deletion is based on: 409 if outdated")],
    ) -> dict[str, Any]:
        """Move a page to the trash, with all pages below it. Returns the trashed page (use it to offer undo)."""
        return one(lambda: wiki.delete(page_id, expected_version=version))

    @api.post("/wiki/{page_id}/restore", response_model=PageOut, dependencies=allow_query())
    def restore_page(page_id: PathId, body: RestoreIn) -> dict[str, Any]:
        """Bring a page back from the trash, with the pages that went along with it."""
        return one(lambda: wiki.restore(page_id, body.project_id))

    @api.get("/trash/pages", response_model=list[TrashedPageOut], dependencies=allow_query("limit", "offset"))
    def list_trashed_pages(
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """The pages in the trash, most recently deleted first, one page; the total is in `X-Total-Count`."""

        def row(page: TrashedPage) -> dict[str, Any]:
            purge_at = wiki.purge_at(page.deleted_at)
            return {
                "id": page.id,
                "title": page.title,
                "project_id": page.project_id,
                "deleted_at": page.deleted_at.isoformat(),
                "purge_at": purge_at.isoformat() if purge_at else None,
                "trashed_with": page.trashed_with,
                "pages": page.pages,
            }

        def run() -> list[dict[str, Any]]:
            response.headers["X-Total-Count"] = str(wiki.trash_count())
            return [row(p) for p in wiki.trash(limit, offset)]

        return guarded(run)

    @api.delete("/trash/pages/{page_id}", status_code=204, dependencies=[*admin, *allow_query()])
    def purge_page(page_id: PathId) -> Response:
        """Delete a page for good, with the pages that went along with it."""
        guarded(lambda: wiki.purge(page_id))
        guarded(after_purge)  # deletes files: after the lock
        return Response(status_code=204)

    return api
