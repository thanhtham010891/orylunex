"""Barrier 2, the reads of the wiki: the pages of the agent's projects, all of them, whoever wrote them. What a page
names is another thing: a task it mentions is shown only to an agent that sees that task."""

from typing import Any

from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.rights import Rights
from orylunex.assistant.errors import not_found
from orylunex.assistant.features import Features
from orylunex.tasks.models import Task
from orylunex.wiki.models import MAX_PAGES, Excerpt, Page, PageTitle
from orylunex.wiki.tree import Tree

MAX_RELATED = 5
MAX_NAMING = MAX_PAGES
SHOWN_OF_A_CALL = ("title", "text", "tags", "below", "before")


class PageView:
    def __init__(self, features: Features, membership: Membership, rights: Rights):
        self._f = features
        self._m = membership
        self._rights = rights

    def tree(self, project_id: int) -> list[PageTitle]:
        """The pages of a member project, each right after the one it is below."""
        if project_id not in self._m.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        tree = Tree(self._f.wiki.tree(project_id))
        return [tree.pages[i] for top in tree.children(None) for i in tree.branch(top)]

    def search(self, project_id: int, words: str, limit: int) -> tuple[list[Excerpt], int]:
        if project_id not in self._m.projects:
            raise RuntimeError("A member view reads the agent's projects only")
        return self._f.wiki.search(project_id, words, limit)

    def get(self, page_id: int) -> Page:
        """A page of a member project, already checked by the input guard."""
        page = self._f.wiki.get(page_id)
        if page.project_id not in self._m.projects:
            raise not_found("Page", page_id)
        return page

    def waiting(self, page: Page) -> list[dict[str, Any]]:
        """For the PM: what it proposed for a page and a person has not decided yet, as it was given."""
        if not self._m.is_pm(page.project_id):
            return []
        found = [p for p in self._f.proposals.waiting(page.project_id, page.id) if p.call and p.basis]
        return [
            {"proposal": p.id, "trash": True}
            if p.tool == "trash_page"
            else {"proposal": p.id, **{k: v for k, v in (p.call or {}).items() if k in SHOWN_OF_A_CALL}}
            for p in found
            if (p.call or {}).get("page") == page.id or p.tool == "trash_page"
        ]

    def linked(self, number: int) -> list[PageTitle]:
        """The pages the text of a task or page mentions, then the newest of those that mention it."""
        return self._f.wiki.titles(self._f.mentions.pages_within(number, self._m.projects, MAX_NAMING))

    def related(self, task: Task) -> list[PageTitle]:
        """The pages to read for a task: those linked with it, then those of its project that share a tag."""
        found = self.linked(task.stored_id)[:MAX_RELATED]
        if len(found) < MAX_RELATED and task.tags and task.project_id in self._m.projects:
            known = {p.id for p in found}
            tagged = self._f.wiki.sharing_tags(task.project_id or 0, task.tags, MAX_RELATED + len(known))
            found += [p for p in tagged if p.id not in known]
        return found[:MAX_RELATED]

    def tasks_linked(self, page_id: int, limit: int) -> tuple[list[Task], list[Task], int]:
        """The tasks the agent sees that a page mentions, the newest `limit` that mention it, and how many do."""
        seen = self._rights.within(self._m.projects)
        mentions, mentioned_in, total, _ = self._f.mentions.within(page_id, seen, limit)
        return mentions, mentioned_in, total
