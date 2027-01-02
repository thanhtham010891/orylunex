"""Barrier 2, the writes of the wiki: what the PM of a project does with its pages. Whether a person has to agree first
is the gate's to say (gate.py), from what is noted here."""

from orylunex.assistant.access.effects import Effects
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.features import Features
from orylunex.wiki.models import Page, PagePatch
from orylunex.wiki.tree import Tree


class PageWrites:
    """On projects and pages the input guard resolved, where this agent is the PM: teammates have no tool for this.
    `replaying`: as in MemberWrites."""

    def __init__(self, features: Features, view: MemberView, effects: Effects, *, replaying: bool):
        self._f = features
        self._view = view
        self._effects = effects
        self._replaying = replaying

    def _page(self, page_id: int) -> tuple[Page, int]:
        """A page of a member project whose agents are not paused, and that project."""
        page = self._view.pages.get(page_id)
        self._view.membership.check_not_paused(page.project_id)
        return page, page.project_id or 0

    def add(
        self, project_id: int, title: str, text: str, tags: list[str], below: int | None, before: int | None
    ) -> Page:
        self._view.membership.check_not_paused(project_id)
        made = self._f.wiki.add(project_id, title, text, tags, below, before=before)
        self._effects.page_written(project_id, None, made)
        return made

    def change(
        self, page_id: int, version: int, changes: PagePatch, place: tuple[int | None, int | None] | None
    ) -> Page:
        """`place`: below which page it goes, and right before which one there; None: it stays. With other changes, the
        page above it named again is no wish for another order."""
        page, project_id = self._page(page_id)
        # A page that is only moved too, by who has read it as it is now: its title as it was checks the version.
        written: PagePatch = changes or {"title": page.title}
        after = self._f.wiki.update(page_id, None if self._replaying else version, **written)
        if place is not None:
            below, before = place
            if not changes or before is not None or below != page.parent_id:
                after = self._f.wiki.move(page_id, below, before=before)
        self._effects.page_written(project_id, page, after, place)
        return after

    def trash(self, page_id: int, version: int) -> int:
        """Puts a page in the trash with all below it; returns how many pages that are."""
        _, project_id = self._page(page_id)
        tree = Tree(self._f.wiki.tree(project_id))
        top, *below = tree.branch(page_id)
        gone = [tree.pages[i] for i in (top, *sorted(below))]  # whatever their order in the tree is when it runs
        self._f.wiki.delete(page_id, None if self._replaying else version)
        self._effects.pages_trashed(project_id, gone)
        return len(gone)
