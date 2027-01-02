"""The rules of the wiki: the tree of each project, who stands behind a page, the texts that were replaced and the
trash."""

import builtins
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any, Unpack, get_type_hints

from orylunex.actors.models import ActorKind
from orylunex.actors.repository import ActorRepository
from orylunex.core.acting import current
from orylunex.core.clock import Clock
from orylunex.core.errors import ForbiddenError, InvalidError, NotFoundError
from orylunex.core.patch import check_fields, expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_optional, clean_required, only_ticks, search_key
from orylunex.core.trash import Retention, purge_in_batches
from orylunex.history.repository import EventRepository
from orylunex.tasks.fields import MAX_DESCRIPTION_LENGTH, MAX_TITLE_LENGTH, clean_tags
from orylunex.wiki.excerpts import around, first_line
from orylunex.wiki.models import (
    MAX_LEVELS,
    MAX_PAGES,
    ActorRef,
    Excerpt,
    Page,
    PagePatch,
    PageTitle,
    TextChange,
    TrashedPage,
    page_ref,
)
from orylunex.wiki.repository import PageRepository
from orylunex.wiki.tree import Tree, height

PURGED_AT_ONCE = 100
"""After how many pages a transaction that empties the trash ends."""
Changed = Callable[[int, int, Collection[str]], None]
"""Called with a project, a page of it, and what of it changed: title, description (its text), tags, place, files, or
below (what is right below it)."""
Trashed = Callable[[int, Sequence[int]], None]
"""Called with a project and the pages of it that go to the trash."""
PAGE_UPDATABLE_FIELDS = frozenset(get_type_hints(PagePatch))


class PageNotFoundError(NotFoundError):
    pass


class WikiService:
    """Pages of the projects. Who writes is whoever the events are recorded for (history/repository.py)."""

    def __init__(
        self,
        pages: PageRepository,
        events: EventRepository,
        actors: ActorRepository,
        *,
        clock: Clock,
        trash_retention_days: Callable[[], int],
        project_exists: Callable[[int], bool],
        change_hooks: Sequence[Changed] = (),
        trash_hooks: Sequence[Trashed] = (),
    ):
        """The hooks are called in the transaction of the change."""
        self._pages = pages
        self._unit = pages.atomic  # the transaction of each write (unit_of_work)
        self._events = events
        self._actors = actors
        self._clock = clock
        self._trash = Retention(trash_retention_days, clock)
        self._project_exists = project_exists
        self._change_hooks = change_hooks
        self._trash_hooks = trash_hooks

    # ---------------- reads ----------------

    def get(self, page_id: int) -> Page:
        """An active page. Pages in the trash are treated as not found."""
        page = self._pages.get(page_id)
        if page is None or page.in_trash:
            raise PageNotFoundError(f"Page {page_id} not found")
        return page

    def tree(self, project_id: int) -> list[PageTitle]:
        """The pages of a project, those of one parent in their order."""
        self._check_project(project_id)
        return self._pages.tree(project_id)

    def search(self, project_id: int, words: str, limit: int) -> tuple[list[Excerpt], int]:
        """The first `limit` pages of a project with these words, as written, in their title or text, each with the
        line they stand in; and how many there are."""
        self._check_project(project_id)
        key = search_key(words.strip())
        found = self._pages.search(project_id, key, MAX_PAGES) if key else []
        texts = self._pages.texts([p.id for p in found[:limit]])
        return [Excerpt(p, around(texts.get(p.id, ""), key)) for p in found[:limit]], len(found)

    def below(self, page_id: int) -> builtins.list[Excerpt]:
        """The pages right below one, each with the first line of its text."""
        return [Excerpt(page, first_line(start)) for page, start in self._pages.below(page_id)]

    def titles(self, page_ids: builtins.list[int]) -> builtins.list[PageTitle]:
        """The active pages among `page_ids`, in that order."""
        return self._pages.titles(page_ids)

    def places(self, page_ids: Iterable[int]) -> dict[int, int]:
        """{page id: project id} of the active pages among `page_ids`."""
        return self._pages.places(page_ids)

    def sharing_tags(self, project_id: int, tags: Sequence[str], limit: int) -> builtins.list[PageTitle]:
        """The pages of a project with any of these tags, those that share the most first."""
        return self._pages.sharing_tags(project_id, tags, limit)

    def kept_texts(self, page_id: int) -> list[int]:
        """The changes of a page whose old text can still be read, the newest first."""
        return self._pages.kept_texts(page_id)

    def text_change(self, page_id: int, event_id: int) -> TextChange:
        """What one change did to the text of a page."""
        with self._pages.snapshot():
            change = self._pages.text_change(self.get(page_id), event_id)
        if change is None:
            raise NotFoundError(f"Page {page_id} keeps no old text of the change {event_id}")
        return change

    def _check_project(self, project_id: int) -> None:
        if not self._project_exists(project_id):
            raise NotFoundError(f"Project {project_id} not found")

    # ---------------- writes ----------------

    def _editor(self) -> int:
        """Who is writing; what has no author is the first admin's, as in the history."""
        found = self._events.actor_id
        if found is None and not self._events.by_an_assistant:
            found = self._actors.first_admin_id()
        if found is None:
            raise RuntimeError("Nobody is there to write a page")
        return found

    def _agreeing(self) -> ActorRef | None:
        """The person who agreed to what an agent writes now: who is acting while its proposal runs."""
        now = current() if self._events.by_an_assistant else None
        return None if now is None or now.actor is None or now.actor["kind"] != ActorKind.HUMAN else now.actor

    def _said(self, changes: dict[str, Any]) -> dict[str, Any]:
        """What the history says of a change, with who agreed to it."""
        agreed_by = self._agreeing()
        return changes if agreed_by is None else {**changes, "agreed_by": agreed_by}

    def _changed(self, project_id: int, page_id: int, what: Collection[str]) -> None:
        for hook in self._change_hooks:
            hook(project_id, page_id, what)

    def _expect(self, page_id: int, expected_version: int | None) -> Page:
        page = self.get(page_id)
        expect_version(page, expected_version, f"Page {page_id}")
        return page

    def _check_room(self, project_id: int, more: int) -> None:
        if self._pages.count(project_id) + more > MAX_PAGES:
            raise InvalidError(f"A wiki has room for {MAX_PAGES} pages")

    @unit_of_work
    def add(
        self,
        project_id: int,
        title: str,
        text: str = "",
        tags: list[str] | None = None,
        parent_id: int | None = None,
        before: int | None = None,
        after: int | None = None,
    ) -> Page:
        """A new page below `parent_id` (None: at the top), right `before` or `after` one there, or the last."""
        self._check_project(project_id)
        title = clean_required(title, "Title", MAX_TITLE_LENGTH)
        text = clean_optional(text, "Text", MAX_DESCRIPTION_LENGTH)
        tags = clean_tags(tags or [], what="page")
        self._check_room(project_id, 1)
        now = self._clock()
        page_id = self._pages.add(project_id, title, text, tags, self._editor(), now)
        self._place(Tree(self._pages.tree(project_id)), page_id, parent_id, before, after)
        self._events.add(page_id, "created", {"title": title}, now)
        page = self.get(page_id)
        if page.parent_id is not None:
            self._changed(project_id, page.parent_id, {"below"})
        return page

    @unit_of_work
    def update(self, /, page_id: int, expected_version: int | None = None, **changes: Unpack[PagePatch]) -> Page:
        """Changes the title, text or tags of a page; refused with VersionConflictError if it has changed since. An
        update that changes nothing is a no-op. Ticking a box is not writing: whoever stood behind the page still does,
        and no old text is kept."""
        check_fields(changes, PAGE_UPDATABLE_FIELDS)
        page = self._expect(page_id, expected_version)
        cleaned = changes.copy()
        if "title" in cleaned:
            cleaned["title"] = clean_required(cleaned["title"], "Title", MAX_TITLE_LENGTH)
        if "text" in cleaned:
            cleaned["text"] = clean_optional(cleaned["text"], "Text", MAX_DESCRIPTION_LENGTH)
        if "tags" in cleaned:
            cleaned["tags"] = clean_tags(cleaned["tags"], what="page")
        updated = replace(page, **cleaned)
        if updated == page:
            return page
        now = self._clock()
        ticked = only_ticks(page.text, updated.text)
        diff: dict[str, Any] = {
            name: {"from": getattr(page, name), "to": getattr(updated, name)}
            for name in ("title", "tags")
            if getattr(page, name) != getattr(updated, name)
        }
        written = bool(diff) or not ticked
        if updated.text != page.text:
            diff["text"] = {"from": len(page.text), "to": len(updated.text), **({"ticked": True} if ticked else {})}
        self._pages.write(updated, now)
        event = self._events.add(page_id, "updated", self._said(diff), now)
        if not ticked and event.id is not None:
            self._pages.keep_text(page_id, event.id, page.text)
        if written:
            self._pages.edited(page_id, self._editor(), now)
            agreed_by = self._agreeing()
            # Who agrees to another title of a text nobody stands behind has not read that text.
            if agreed_by is not None and (page.agreed or "text" in diff):
                self._pages.confirm(page_id, agreed_by["id"], now)
        self._changed(self._project(page), page_id, {"description" if name == "text" else name for name in diff})
        return self.get(page_id)

    def files_changed(self, page_id: int, now: datetime) -> int:
        """A file was added to a page or deleted, in the transaction that did it: an edit as any other. Returns the
        version of the page."""
        self._pages.raise_version([page_id], now)
        self._pages.edited(page_id, self._editor(), now)
        page = self.get(page_id)
        self._changed(self._project(page), page_id, {"files"})
        return page.version

    @unit_of_work
    def confirm(self, page_id: int, expected_version: int | None) -> Page:
        """The person who asks stands behind what the page says in the version they read. Nothing changes if somebody
        does already."""
        page = self._expect(page_id, expected_version)
        person = self._person()
        if page.agreed:
            return page
        now = self._clock()
        self._pages.confirm(page_id, person, now)
        self._events.add(page_id, "confirmed", {}, now)
        self._changed(self._project(page), page_id, {"confirmed"})
        return self.get(page_id)

    @unit_of_work
    def take_back(self, page_id: int) -> Page:
        """Nobody confirms the page any more."""
        page = self.get(page_id)
        self._person()
        if page.confirmed_by is None:
            return page
        self._pages.confirm(page_id, None, None)
        self._events.add(page_id, "confirmation_removed", {}, self._clock())
        return self.get(page_id)

    def _person(self) -> int:
        actor_id = self._editor()
        actor = self._actors.get(actor_id)
        if actor is None or actor.kind != ActorKind.HUMAN:
            raise ForbiddenError("Only a person can confirm a page")
        return actor_id

    @unit_of_work
    def move(self, page_id: int, parent_id: int | None, before: int | None = None, after: int | None = None) -> Page:
        """Puts a page, with what is below it, below `parent_id` (None: at the top), right `before` or `after` a page
        there, or last. A place is not part of the text: the version stays, and the last move wins."""
        page = self.get(page_id)
        tree = Tree(self._pages.tree(self._project(page)))
        self._place(tree, page_id, parent_id, before, after)
        if parent_id != page.parent_id:
            places = {
                side: None if at is None else {"id": at, "title": tree.pages[at].title}
                for side, at in (("from", page.parent_id), ("to", parent_id))
            }
            self._events.add(page_id, "moved", self._said({"parent": places}), self._clock())
            self._changed(self._project(page), page_id, {"place"})
            if parent_id is not None:
                self._changed(self._project(page), parent_id, {"below"})
        return self.get(page_id)

    @staticmethod
    def _project(page: Page) -> int:
        if page.project_id is None:
            raise RuntimeError(f"Page {page.id} is active without a project")
        return page.project_id

    def _place(
        self, tree: Tree, page_id: int, parent_id: int | None, before: int | None = None, after: int | None = None
    ) -> None:
        if parent_id is not None and parent_id not in tree.pages:
            raise InvalidError("The page above the new place is no longer there. Try again.")
        branch = tree.branch(page_id)
        if parent_id in branch:
            raise InvalidError("A page cannot be put below itself")
        if tree.level(parent_id) + height({i: tree.pages[i].parent_id for i in branch}) > MAX_LEVELS:
            raise InvalidError(f"A wiki has at most {MAX_LEVELS} levels")
        siblings = [i for i in tree.children(parent_id) if i != page_id]
        anchor = after if before is None else before
        if before is not None and after is not None:
            raise InvalidError("Give either before or after")
        if anchor is None:
            at = len(siblings)
        elif anchor in siblings:
            at = siblings.index(anchor) + (before is None)
        else:
            raise InvalidError("The page next to the new place is no longer there. Try again.")
        self._pages.place(parent_id, [*siblings[:at], page_id, *siblings[at:]])

    # ---------------- trash ----------------

    @unit_of_work
    def delete(self, page_id: int, expected_version: int | None = None) -> Page:
        """Moves a page to the trash, with all pages below it."""
        page = self._expect(page_id, expected_version)
        branch = Tree(self._pages.tree(self._project(page))).branch(page_id)
        self._trash_branch(page_ref(page), branch, self._said({}), self._clock())
        for hook in self._trash_hooks:
            hook(self._project(page), branch)
        return self._stored(page_id)

    def _trash_branch(self, top: dict[str, Any], branch: Sequence[int], why: dict[str, Any], now: datetime) -> None:
        self._pages.trash_pages(branch, top["id"], now)
        self._events.add(top["id"], "trashed", why, now)
        self._events.add_to_tasks([i for i in branch if i != top["id"]], "trashed", {**why, "with": top}, now)

    def project_deleted(self, project_id: int, project: dict[str, Any] | None, now: datetime) -> None:
        """Before a project is deleted, in the same transaction: its pages go to the trash, each branch as one."""
        tree = Tree(self._pages.tree(project_id))
        for page_id in tree.children(None):
            top = {"id": page_id, "title": tree.pages[page_id].title}
            self._trash_branch(top, tree.branch(page_id), {"reason": "project_deleted", "project": project}, now)

    def _stored(self, page_id: int) -> Page:
        page = self._pages.get(page_id)
        if page is None:
            raise PageNotFoundError(f"Page {page_id} not found")
        return page

    def _trashed(self, page_id: int) -> Page:
        page = self._pages.get(page_id)
        if page is None or not self._trash.holds(page.deleted_at):
            raise PageNotFoundError(f"Page {page_id} is not in the trash")
        return page

    @unit_of_work
    def restore(self, page_id: int, project_id: int | None = None) -> Page:
        """Brings back a page with the pages that went along with it, to where it was; at the top of the tree when that
        place is gone. `project_id`: where to, for a page whose project was deleted."""
        page = self._trashed(page_id)
        to = self._destination(page, project_id)
        together = self._pages.together(page_id)
        self._check_room(to, len(together))
        now = self._clock()
        before = Tree(self._pages.tree(to))
        self._pages.bring_back(together, to, now)
        back = Tree(self._pages.tree(to)).pages
        levels = height({i: back[i].parent_id for i in together})
        kept = (
            page.project_id is not None
            if page.parent_id is None
            else page.parent_id in before.pages and before.level(page.parent_id) + levels <= MAX_LEVELS
        )
        if not kept:
            self._pages.place(None, [*before.children(None), page_id])
        self._events.add(page_id, "restored", {}, now)
        others = [i for i in together if i != page_id]
        self._events.add_to_tasks(others, "restored", {"with": page_ref(page)}, now)
        back_again = self.get(page_id)
        if back_again.parent_id is not None:
            self._changed(to, back_again.parent_id, {"below"})
        return back_again

    def _destination(self, page: Page, project_id: int | None) -> int:
        if page.project_id is not None:
            if project_id not in (None, page.project_id):
                raise InvalidError("A page cannot leave its project")
            return page.project_id
        if project_id is None:
            raise InvalidError("The project of this page was deleted: choose the project to restore it to")
        self._check_project(project_id)
        return project_id

    @unit_of_work
    def purge(self, page_id: int) -> None:
        """Deletes a page of the trash for good, with the pages that went along with it."""
        self._trashed(page_id)
        self._pages.delete(self._pages.together(page_id))

    def empty_trash(self, before: datetime) -> int:
        """Deletes for good what was trashed before `before`: each page with what belongs to it in one transaction,
        which others may share."""

        def delete() -> int:
            gone = 0
            for page_id in self._pages.trashed_before(before, PURGED_AT_ONCE):
                together = self._pages.together(page_id)  # none: it went with one before
                self._pages.delete(together)
                gone += len(together)
                if gone >= PURGED_AT_ONCE:
                    break
            return gone

        return purge_in_batches(self._unit, delete)

    def purge_expired(self) -> int:
        return self.empty_trash(self._trash.since())

    def trash(self, limit: int, offset: int = 0) -> builtins.list[TrashedPage]:
        """The pages in the trash, the last trashed first."""
        return self._pages.trash(self._trash.since(), limit, offset)

    def trash_count(self) -> int:
        return self._pages.trash_count(self._trash.since())

    def purge_at(self, deleted_at: datetime) -> datetime | None:
        """When what was trashed at this moment is deleted for good."""
        return self._trash.purge_at(deleted_at)
