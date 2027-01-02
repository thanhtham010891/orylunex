"""The shape of a project's tree: what is below a page, how deep, and where a page may go."""

from collections.abc import Iterable

from orylunex.wiki.models import PageTitle


class Tree:
    """The active pages of one project, in their order (PageRepository.tree)."""

    def __init__(self, pages: Iterable[PageTitle]):
        self.pages = {p.id: p for p in pages}
        self._below: dict[int | None, list[int]] = {}
        for page in self.pages.values():
            self._below.setdefault(page.parent_id, []).append(page.id)

    def children(self, parent_id: int | None) -> list[int]:
        """The pages right below a page (None: at the top), in their order."""
        return list(self._below.get(parent_id, ()))

    def branch(self, page_id: int) -> list[int]:
        """A page and all pages below it, each after its parent."""
        found = [page_id]
        for above in found:
            found += self._below.get(above, ())
        return found

    def path(self, page_id: int | None) -> list[int]:
        """A page and those above it, from it to the top; nothing for None."""
        found: list[int] = []
        while page_id is not None:
            found.append(page_id)
            page_id = self.pages[page_id].parent_id
        return found

    def level(self, page_id: int | None) -> int:
        """1 for a page at the top; 0 for the top itself."""
        return len(self.path(page_id))


def height(below: dict[int, int | None]) -> int:
    """How many levels the pages `below` ({page: its parent}) take. A parent that is not among them is the top."""
    deepest = 0
    for page in below:
        levels, above = 0, page if page in below else None
        while above is not None:
            levels += 1
            above = below[above] if below[above] in below else None
        deepest = max(deepest, levels)
    return deepest
