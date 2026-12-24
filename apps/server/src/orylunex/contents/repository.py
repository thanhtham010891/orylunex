import json
import sqlite3
from collections.abc import Iterable
from dataclasses import replace

from orylunex.contents.models import Content, ContentKind, new_content_id
from orylunex.core.repository import MAX_IDS_PER_QUERY, Repository, dt, iso
from orylunex.core.text import mentioned_ids, search_key


def dump_tags(tags: list[str]) -> str:
    return json.dumps(tags, ensure_ascii=False)


def search_text(content: Content) -> str:
    """What a keyword search reads: the title and the description, folded as the search words are (migration 2)."""
    return f"{search_key(content.title)}\n{search_key(content.description)}"


def row_to_content(row: sqlite3.Row) -> Content:
    return Content(
        id=row["id"],
        kind=ContentKind(row["kind"]),
        title=row["title"],
        description=row["description"],
        tags=json.loads(row["tags"]),
        created_at=dt(row["created_at"]),
    )


def save_mentions(conn: sqlite3.Connection, content_id: str, mentioned: list[int]) -> None:
    """Write the tasks a text mentions (migration 4), in the transaction that writes the text."""
    conn.execute("DELETE FROM content_mentions WHERE content_id = ?", (content_id,))
    conn.executemany(
        "INSERT INTO content_mentions (content_id, task_id) VALUES (?, ?)",
        [(content_id, task_id) for task_id in mentioned],
    )


def save_tags(conn: sqlite3.Connection, content_id: str, tags: list[str]) -> None:
    """Write the tags of a text as the tag filter compares them (migration 19), in the transaction that writes it."""
    conn.execute("DELETE FROM content_tags WHERE content_id = ?", (content_id,))
    conn.executemany(
        "INSERT OR IGNORE INTO content_tags (tag_key, content_id) VALUES (?, ?)",
        [(search_key(tag), content_id) for tag in tags],
    )


class ContentRepository(Repository):
    """Rows of `contents`. A row is kept while a task or a schedule refers to it."""

    def get(self, content_id: str) -> Content | None:
        rows = self._db.query(
            "SELECT id, kind, title, description, tags, created_at FROM contents WHERE id = ?",
            (content_id,),
        )
        return row_to_content(rows[0]) if rows else None

    def add(self, content: Content) -> Content:
        """Insert a row; a new random id is chosen when `content.id` is None."""
        content_id = content.id or new_content_id()
        saved = replace(content, id=content_id)
        mentioned = mentioned_ids(saved.description)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO contents (id, kind, title, description, tags, created_at, search_text, title_key)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    saved.id,
                    saved.kind.value,
                    saved.title,
                    saved.description,
                    dump_tags(saved.tags),
                    iso(saved.created_at),
                    search_text(saved),
                    saved.title.casefold(),
                ),
            )
            save_mentions(conn, content_id, mentioned)
            save_tags(conn, content_id, saved.tags)
        return saved

    def update(self, content: Content) -> None:
        """Write what changed in the text of a `task` row, with what is derived from it: a new tag does not rewrite a
        long description or its mentions. Template rows are versions: they are never edited."""
        with self._db.transaction() as conn:
            stored = self.get(content.id) if content.id is not None else None
            if content.id is None or stored is None or stored.kind != ContentKind.TASK:
                raise LookupError(f"Content {content.id} is not an editable task content")
            title_changed = content.title != stored.title
            description_changed = content.description != stored.description
            tags_changed = content.tags != stored.tags
            columns: dict[str, str] = {}
            if title_changed:
                columns |= {"title": content.title, "title_key": content.title.casefold()}
            if description_changed:
                columns["description"] = content.description
            if title_changed or description_changed:
                columns["search_text"] = search_text(content)
            if tags_changed:
                columns["tags"] = dump_tags(content.tags)
            if not columns:
                return
            assignments = ", ".join(f"{name} = ?" for name in columns)  # the names above, never a caller's
            conn.execute(f"UPDATE contents SET {assignments} WHERE id = ?", (*columns.values(), content.id))
            if description_changed:
                save_mentions(conn, content.id, mentioned_ids(content.description))
            if tags_changed:
                save_tags(conn, content.id, content.tags)

    def remove_unreferenced(self, candidates: Iterable[str]) -> int:
        """Delete those of `candidates` (the contents of rows just deleted or moved off them) that no task and no
        schedule refers to any more. Returns how many were deleted. Only the candidates are looked at: the
        clean-up of one deletion never scans every content."""
        deleted = 0
        unique = sorted(set(candidates))
        with self._db.transaction() as conn:
            for start in range(0, len(unique), MAX_IDS_PER_QUERY):
                chunk = unique[start : start + MAX_IDS_PER_QUERY]
                cur = conn.execute(
                    f"DELETE FROM contents WHERE id IN ({', '.join('?' * len(chunk))})"
                    " AND NOT EXISTS (SELECT 1 FROM tasks WHERE content_id = contents.id)"
                    " AND NOT EXISTS (SELECT 1 FROM schedules WHERE content_id = contents.id)",
                    chunk,
                )
                deleted += cur.rowcount
        return deleted
