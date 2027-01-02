"""The rows of pages. Each read says `status = 'none'`, which only pages have: with the project it is an index, so a
project's many tasks are not walked to find its pages."""

import builtins
import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime

from orylunex.contents.models import Content, ContentKind
from orylunex.contents.repository import ContentRepository
from orylunex.core.db import Database
from orylunex.core.repository import Repository, dt, dt_required, id_chunks, inserted_id, iso, scalar_int
from orylunex.core.text import unticked, without_accents
from orylunex.wiki.models import KEPT_BYTES, KEPT_TEXTS, START_READ, ActorRef, Page, PageTitle, TextChange, TrashedPage

_PAGES = (
    "SELECT t.id, t.project_id, t.content_id, t.version, t.created_at, t.updated_at, t.deleted_at,"
    " c.title, c.description, c.tags, w.parent_id, w.trashed_with, w.edited_at, w.confirmed_at,"
    " e.id AS editor_id, e.name AS editor_name, e.kind AS editor_kind,"
    " f.id AS confirmer_id, f.name AS confirmer_name, f.kind AS confirmer_kind"
    " FROM tasks t JOIN wiki_pages w ON w.page_id = t.id JOIN contents c ON c.id = t.content_id"
    " JOIN actors e ON e.id = w.edited_by LEFT JOIN actors f ON f.id = w.confirmed_by WHERE t.status = 'none'"
)
_TITLES_OF_ALL = (
    "SELECT t.id, c.title, w.parent_id, c.description = '' AS empty,"
    " w.confirmed_by IS NOT NULL OR e.kind = 'human' AS agreed"
    " FROM tasks t JOIN wiki_pages w ON w.page_id = t.id JOIN contents c ON c.id = t.content_id"
    " JOIN actors e ON e.id = w.edited_by WHERE t.status = 'none' AND t.deleted_at IS NULL"
)
_TITLES = f"{_TITLES_OF_ALL} AND t.project_id = ?"
# The pages in the trash, from the page `root` of each walk down to those that go where it goes: a page trashed by
# itself has taken its branch along, and one that went along has below it those that went with the same page.
_TOGETHER = (
    "WITH RECURSIVE together(root, id, taken) AS ("
    "SELECT w.page_id, w.page_id, COALESCE(w.trashed_with, w.page_id) FROM wiki_pages w WHERE w.page_id IN ({marks})"
    " UNION SELECT g.root, b.page_id, g.taken FROM together g"
    " CROSS JOIN wiki_pages b ON b.parent_id = g.id AND b.trashed_with = g.taken)"
)


def _actor(row: sqlite3.Row, prefix: str) -> ActorRef:
    return {"id": row[f"{prefix}_id"], "name": row[f"{prefix}_name"], "kind": row[f"{prefix}_kind"]}


def _page(row: sqlite3.Row) -> Page:
    return Page(
        id=row["id"],
        project_id=row["project_id"],
        title=row["title"],
        text=row["description"],
        content_id=row["content_id"],
        tags=json.loads(row["tags"]),
        parent_id=row["parent_id"],
        trashed_with=row["trashed_with"],
        edited_by=_actor(row, "editor"),
        edited_at=dt_required(row["edited_at"]),
        confirmed_by=_actor(row, "confirmer") if row["confirmer_id"] is not None else None,
        confirmed_at=dt(row["confirmed_at"]),
        created_at=dt_required(row["created_at"]),
        updated_at=dt_required(row["updated_at"]),
        deleted_at=dt(row["deleted_at"]),
        version=row["version"],
    )


def _title(row: sqlite3.Row) -> PageTitle:
    return PageTitle(row["id"], row["title"], row["parent_id"], bool(row["agreed"]), bool(row["empty"]))


class PageRepository(Repository):
    def __init__(self, db: Database):
        super().__init__(db)
        self._contents = ContentRepository(db)

    def get(self, page_id: int) -> Page | None:
        """A page by its number, whether active or in the trash."""
        rows = self._db.query(f"{_PAGES} AND t.id = ?", (page_id,))
        return _page(rows[0]) if rows else None

    def tree(self, project_id: int) -> builtins.list[PageTitle]:
        """The active pages of a project, those of one parent in their order."""
        return [_title(r) for r in self._db.query(f"{_TITLES} ORDER BY w.position, t.id", (project_id,))]

    def search(self, project_id: int, word: str, limit: int) -> builtins.list[PageTitle]:
        """The active pages of a project with `word` (folded as the texts are) in their title or text, those with it in
        the title first. Without accents, `word` is found with any."""
        if without_accents(word) == word:
            return self._search_plain(project_id, word, limit)
        rows = self._db.query(
            f"{_TITLES} AND instr(c.search_text, ?) > 0"
            " ORDER BY instr(substr(c.search_text, 1, instr(c.search_text, char(10))), ?) = 0, c.title_key, t.id"
            " LIMIT ?",
            (project_id, word, word, limit),
        )
        return [_title(r) for r in rows]

    def _search_plain(self, project_id: int, word: str, limit: int) -> builtins.list[PageTitle]:
        """In Python, as the texts are kept with their accents: a wiki has at most MAX_PAGES."""
        rows = self._db.query(
            "SELECT t.id, c.title_key, c.search_text FROM tasks t JOIN contents c ON c.id = t.content_id"
            " WHERE t.status = 'none' AND t.deleted_at IS NULL AND t.project_id = ?",
            (project_id,),
        )
        found = []
        for row in rows:
            title, _, text = without_accents(row["search_text"]).partition("\n")
            if word in title or word in text:
                found.append((word not in title, row["title_key"], row["id"]))
        return self.titles([page_id for _, _, page_id in sorted(found)[:limit]])

    def titles(self, page_ids: Iterable[int]) -> builtins.list[PageTitle]:
        """The active pages among `page_ids`, in the order given, each once."""
        ids = list(dict.fromkeys(page_ids))
        found: dict[int, PageTitle] = {}
        for marks, chunk in id_chunks(ids):
            rows = self._db.query(f"{_TITLES_OF_ALL} AND t.id IN ({marks})", chunk)
            found.update({r["id"]: _title(r) for r in rows})
        return [found[i] for i in ids if i in found]

    def places(self, page_ids: Iterable[int]) -> dict[int, int]:
        """{page: its project} of the active pages among `page_ids`."""
        found: dict[int, int] = {}
        for marks, chunk in id_chunks(page_ids):
            rows = self._db.query(
                f"SELECT id, project_id FROM tasks WHERE id IN ({marks}) AND status = 'none' AND deleted_at IS NULL",
                chunk,
            )
            found.update({r["id"]: r["project_id"] for r in rows})
        return found

    def sharing_tags(self, project_id: int, tags: Sequence[str], limit: int) -> builtins.list[PageTitle]:
        """The active pages of a project with any of these tags, those that share the most first."""
        shared = "(SELECT COUNT(*) FROM content_tags g WHERE g.content_id = t.content_id AND g.tag_key IN ({marks}))"
        shared = shared.format(marks=", ".join("?" * len(tags)))
        rows = self._db.query(
            f"{_TITLES} AND {shared} > 0 ORDER BY {shared} DESC, t.id LIMIT ?", (project_id, *tags, *tags, limit)
        )
        return [_title(r) for r in rows]

    def texts(self, page_ids: Iterable[int]) -> dict[int, str]:
        """{page: its text} of the active pages among `page_ids`."""
        found: dict[int, str] = {}
        for marks, chunk in id_chunks(page_ids):
            rows = self._db.query(
                "SELECT t.id, c.description FROM tasks t JOIN contents c ON c.id = t.content_id"
                f" WHERE t.status = 'none' AND t.deleted_at IS NULL AND t.id IN ({marks})",
                chunk,
            )
            found.update({r["id"]: r["description"] for r in rows})
        return found

    def below(self, page_id: int) -> builtins.list[tuple[PageTitle, str]]:
        """The active pages right below one, in their order, each with the start of its text."""
        rows = self._db.query(
            f"{_TITLES_OF_ALL.replace('SELECT ', f'SELECT substr(c.description, 1, {START_READ}) AS start, ', 1)}"
            " AND w.parent_id = ? ORDER BY w.position, t.id",
            (page_id,),
        )
        return [(_title(r), r["start"]) for r in rows]

    def count(self, project_id: int) -> int:
        """The active pages of a project."""
        return scalar_int(
            self._db.query(
                "SELECT COUNT(*) FROM tasks WHERE project_id = ? AND status = 'none' AND deleted_at IS NULL",
                (project_id,),
            )
        )

    def add(self, project_id: int, title: str, text: str, tags: builtins.list[str], editor: int, now: datetime) -> int:
        """A new page at the top of the tree, without a place among the others yet. Returns its number."""
        content = self._contents.add(
            Content(id=None, kind=ContentKind.TASK, title=title, description=text, tags=tags, created_at=now)
        )
        with self._db.transaction() as conn:
            number = inserted_id(
                conn.execute(
                    "INSERT INTO tasks (type, status, project_id, content_id, created_at, updated_at)"
                    " VALUES ('page', 'none', ?, ?, ?, ?)",
                    (project_id, content.id, iso(now), iso(now)),
                )
            )
            conn.execute(
                "INSERT INTO wiki_pages (page_id, position, edited_by, edited_at) VALUES (?, 0, ?, ?)",
                (number, editor, iso(now)),
            )
        return number

    def write(self, page: Page, now: datetime) -> None:
        """The title, text and tags of a page."""
        self._contents.update(
            Content(
                id=page.content_id, kind=ContentKind.TASK, title=page.title, description=page.text, tags=list(page.tags)
            )
        )
        self.raise_version([page.id], now)

    def raise_version(self, page_ids: Sequence[int], now: datetime) -> None:
        with self._db.transaction() as conn:
            for marks, chunk in id_chunks(page_ids):
                conn.execute(
                    f"UPDATE tasks SET updated_at = ?, version = version + 1 WHERE status = 'none' AND id IN ({marks})",
                    (iso(now), *chunk),
                )

    def edited(self, page_id: int, editor: int, now: datetime) -> None:
        """Somebody changed the page: what a person confirmed before is not what it says now."""
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE wiki_pages SET edited_by = ?, edited_at = ?, confirmed_by = NULL, confirmed_at = NULL"
                " WHERE page_id = ?",
                (editor, iso(now), page_id),
            )

    def confirm(self, page_id: int, person: int | None, now: datetime | None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE wiki_pages SET confirmed_by = ?, confirmed_at = ? WHERE page_id = ?",
                (person, iso(now), page_id),
            )

    def place(self, parent_id: int | None, in_order: Sequence[int]) -> None:
        """The pages below `parent_id` (None: the top of the tree), in their order."""
        with self._db.transaction() as conn:
            conn.executemany(
                "UPDATE wiki_pages SET parent_id = ?, position = ? WHERE page_id = ?",
                [(parent_id, n, page_id) for n, page_id in enumerate(in_order)],
            )

    # ---------------- old texts ----------------

    def keep_text(self, page_id: int, event_id: int, text: str) -> None:
        """The text that a change replaced; of the page, only the newest texts stay."""
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO wiki_old_texts (event_id, page_id, text) VALUES (?, ?, ?)", (event_id, page_id, text)
            )
            conn.execute(
                "DELETE FROM wiki_old_texts WHERE event_id IN (SELECT event_id FROM (SELECT event_id,"
                " ROW_NUMBER() OVER newest AS n, SUM(length(CAST(text AS BLOB))) OVER newest AS bytes"
                " FROM wiki_old_texts WHERE page_id = ? WINDOW newest AS (ORDER BY event_id DESC))"
                " WHERE n > ? OR (n > 1 AND bytes > ?))",
                (page_id, KEPT_TEXTS, KEPT_BYTES),
            )

    def kept_texts(self, page_id: int) -> builtins.list[int]:
        """The changes whose old text can still be read, the newest first."""
        rows = self._db.query(
            "SELECT event_id FROM wiki_old_texts WHERE page_id = ? ORDER BY event_id DESC", (page_id,)
        )
        return [r[0] for r in rows]

    def text_change(self, page: Page, event_id: int) -> TextChange | None:
        """What one change did to the text. Each change keeps the text it replaced, so the text after it is the one the
        next change replaced, or today's."""
        rows = self._db.query(
            "SELECT text FROM wiki_old_texts WHERE page_id = ? AND event_id >= ? ORDER BY event_id LIMIT 2",
            (page.id, event_id),
        )
        first = self._db.query("SELECT 1 FROM wiki_old_texts WHERE page_id = ? AND event_id = ?", (page.id, event_id))
        if not first:
            return None
        text, after = rows[0]["text"], rows[1]["text"] if len(rows) > 1 else page.text
        return TextChange(text, before=unticked(text), after=unticked(after))

    # ---------------- trash ----------------

    def trash_pages(self, page_ids: Sequence[int], with_page: int, now: datetime) -> None:
        """Puts the active pages `page_ids` in the trash, each but `with_page` as gone along with it."""
        with self._db.transaction() as conn:
            for marks, chunk in id_chunks(page_ids):
                conn.execute(
                    "UPDATE tasks SET deleted_at = ?, updated_at = ?, version = version + 1"
                    f" WHERE status = 'none' AND id IN ({marks})",
                    (iso(now), iso(now), *chunk),
                )
                conn.execute(
                    f"UPDATE wiki_pages SET trashed_with = NULLIF(?, page_id) WHERE page_id IN ({marks})",
                    (with_page, *chunk),
                )

    def together(self, page_id: int) -> builtins.list[int]:
        """The pages that come back, or go for good, with a page of the trash, itself included."""
        return [r[0] for r in self._db.query(f"{_TOGETHER.format(marks='?')} SELECT id FROM together", (page_id,))]

    def bring_back(self, page_ids: Sequence[int], project_id: int, now: datetime) -> None:
        with self._db.transaction() as conn:
            for marks, chunk in id_chunks(page_ids):
                conn.execute(
                    "UPDATE tasks SET deleted_at = NULL, project_id = ?, updated_at = ?, version = version + 1"
                    f" WHERE status = 'none' AND id IN ({marks})",
                    (project_id, iso(now), *chunk),
                )
                conn.execute(f"UPDATE wiki_pages SET trashed_with = NULL WHERE page_id IN ({marks})", chunk)

    def trash(self, since: datetime, limit: int, offset: int) -> builtins.list[TrashedPage]:
        """The pages in the trash since `since`, the last trashed first, and of one branch the page that took the others
        along first."""
        rows = self._db.query(
            "SELECT t.id, t.project_id, t.deleted_at, c.title, w.trashed_with FROM tasks t"
            " JOIN wiki_pages w ON w.page_id = t.id JOIN contents c ON c.id = t.content_id"
            " WHERE t.deleted_at >= ? AND t.status = 'none'"
            " ORDER BY t.deleted_at DESC, COALESCE(w.trashed_with, t.id) DESC, w.trashed_with IS NOT NULL, t.id"
            " LIMIT ? OFFSET ?",
            (iso(since), limit, offset),
        )
        sizes: dict[int, int] = {}
        for marks, chunk in id_chunks(r["id"] for r in rows):
            walked = f"{_TOGETHER.format(marks=marks)} SELECT root, COUNT(*) FROM together GROUP BY root"
            sizes.update({r[0]: r[1] for r in self._db.query(walked, chunk)})
        return [
            TrashedPage(
                r["id"], r["title"], r["project_id"], dt_required(r["deleted_at"]), r["trashed_with"], sizes[r["id"]]
            )
            for r in rows
        ]

    def trash_count(self, since: datetime) -> int:
        return scalar_int(
            self._db.query("SELECT COUNT(*) FROM tasks WHERE deleted_at >= ? AND status = 'none'", (iso(since),))
        )

    def trashed_before(self, before: datetime, limit: int) -> builtins.list[int]:
        """Up to `limit` pages trashed before `before`, first those that did not go along with another."""
        rows = self._db.query(
            "SELECT t.id FROM tasks t JOIN wiki_pages w ON w.page_id = t.id"
            " WHERE t.deleted_at < ? AND t.status = 'none' ORDER BY w.trashed_with IS NOT NULL, t.id LIMIT ?",
            (iso(before), limit),
        )
        return [r[0] for r in rows]

    def delete(self, page_ids: Sequence[int]) -> None:
        """Deletes pages for good, with what belongs to them."""
        with self._db.transaction() as conn:
            released: list[str] = []
            for marks, chunk in id_chunks(page_ids):
                released += [
                    r[0]
                    for r in conn.execute(
                        f"SELECT content_id FROM tasks WHERE status = 'none' AND id IN ({marks})", chunk
                    )
                ]
                conn.execute(f"DELETE FROM tasks WHERE status = 'none' AND id IN ({marks})", chunk)
            self._contents.remove_unreferenced(released)
