"""What must hold for the pages of every wiki, whatever was done to them: the tables refuse only a part of it."""

from orylunex.core.db import Database
from orylunex.wiki.models import KEPT_BYTES, KEPT_TEXTS, MAX_LEVELS, MAX_PAGES


def check_wiki(db: Database) -> None:
    """Reads the tables as they are, and fails on a page that breaks a rule."""
    pages = {
        r["id"]: r
        for r in db.query(
            "SELECT t.id, t.project_id, t.deleted_at, t.type, w.page_id, w.parent_id, w.trashed_with, f.kind"
            " FROM tasks t LEFT JOIN wiki_pages w ON w.page_id = t.id LEFT JOIN actors f ON f.id = w.confirmed_by"
            " WHERE t.type = 'page' OR w.page_id IS NOT NULL"
        )
    }
    per_project: dict[int, int] = {}
    for number, page in pages.items():
        assert page["type"] == "page", f"task {number} has a row of a page"
        assert page["page_id"] is not None, f"page {number} has no row of its own"
        assert page["kind"] in (None, "human"), f"page {number} was confirmed by an agent"
        levels, above = 1, page["parent_id"]
        while above is not None:
            levels += 1
            assert levels <= MAX_LEVELS or page["deleted_at"], f"page {number} is at level {levels}"
            assert levels <= len(pages), f"page {number} is above itself"
            above = pages[above]["parent_id"]
        if page["deleted_at"] is None:
            assert page["project_id"] is not None, f"page {number} is active without a project"
            assert page["trashed_with"] is None, f"page {number} is active, and still gone along with another"
            per_project[page["project_id"]] = per_project.get(page["project_id"], 0) + 1
            parent = pages.get(page["parent_id"])
            if parent is not None:
                assert parent["deleted_at"] is None, f"page {number} hangs on one in the trash"
                assert parent["project_id"] == page["project_id"], f"page {number} hangs on one of another project"
        elif page["trashed_with"] is not None:
            top = pages[page["trashed_with"]]
            assert top["deleted_at"] is not None, f"page {number} went along with one that is not in the trash"
            assert top["trashed_with"] is None, f"page {number} went along with one that went along itself"
    assert all(n <= MAX_PAGES for n in per_project.values())
    for page_id, kept, size in db.query(
        "SELECT page_id, COUNT(*), SUM(length(CAST(text AS BLOB))) FROM wiki_old_texts GROUP BY page_id"
    ):
        assert kept <= KEPT_TEXTS, f"page {page_id} keeps {kept} old texts"
        assert kept == 1 or size <= KEPT_BYTES, f"page {page_id} keeps {size} bytes of old texts"
