"""Task text lives in `contents`: one row per task, removed with the task, never shown by the API."""

import sqlite3
from datetime import UTC, datetime
from itertools import product

import pytest

from orylunex.contents.models import Content, ContentKind
from orylunex.contents.repository import ContentRepository

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def contents(db):
    return ContentRepository(db)


def content_rows(db) -> int:
    return db.query("SELECT COUNT(*) FROM contents")[0][0]


def test_each_task_has_its_own_content(service, db):
    a = service.add("A", tags=["x"], description="- [ ] Step")
    b = service.add("B")

    assert a.content_id and b.content_id and a.content_id != b.content_id
    row = db.query("SELECT kind, title, description, tags FROM contents WHERE id = ?", (a.content_id,))[0]
    assert dict(row) == {
        "kind": "task",
        "title": "A",
        "description": "- [ ] Step",
        "tags": '["x"]',
    }


def test_content_ids_are_random_128_bit(service):
    ids = {service.add(f"T{i}").content_id for i in range(20)}
    assert len(ids) == 20
    assert all(len(i) == 22 for i in ids)


def test_editing_a_task_rewrites_its_content_in_place(service, db):
    task = service.add("A")
    service.update(task.id, title="B", description="Text")

    assert service.get(task.id).content_id == task.content_id
    assert content_rows(db) == 1
    assert db.query("SELECT title, description FROM contents")[0][:] == ("B", "Text")


def test_status_change_keeps_the_content_untouched(service, db):
    task = service.add("A")
    before = db.query("SELECT * FROM contents")[0][:]
    service.complete(task.id)
    assert db.query("SELECT * FROM contents")[0][:] == before


def test_trash_keeps_content_and_purge_removes_it(service, db):
    keep = service.add("Keep")
    gone = service.add("Gone")
    service.delete(gone.id)
    assert content_rows(db) == 2

    service.purge(gone.id)

    assert content_rows(db) == 1
    assert service.get(keep.id).title == "Keep"


def test_emptying_the_trash_removes_content(service, db):
    for title in ("A", "B"):
        service.delete(service.add(title).id)
    service.empty_trash()
    assert content_rows(db) == 0


def test_template_content_is_never_edited(contents):
    template = contents.add(Content(id=None, kind=ContentKind.TEMPLATE, title="Report", created_at=NOW))
    with pytest.raises(LookupError):
        contents.update(Content(id=template.id, kind=ContentKind.TASK, title="Changed"))
    with pytest.raises(LookupError):
        contents.update(Content(id="missing", kind=ContentKind.TASK, title="Changed"))
    assert contents.get(template.id).title == "Report"


@pytest.fixture
def written(db):
    """The parts of a text written since the last `clear()`: columns named by an UPDATE, tables of what is derived."""
    parts: set[str] = set()
    with db.transaction() as conn:
        conn.create_function("note_written", 1, parts.add)
        for column in ("title", "title_key", "description", "search_text", "tags"):
            conn.execute(
                f"CREATE TEMP TRIGGER wrote_{column} AFTER UPDATE OF {column} ON main.contents"
                f" BEGIN SELECT note_written('{column}'); END"
            )
        for table in ("content_mentions", "content_tags"):
            for event in ("INSERT", "DELETE"):
                conn.execute(
                    f"CREATE TEMP TRIGGER wrote_{table}_{event} AFTER {event} ON main.{table}"
                    f" BEGIN SELECT note_written('{table}'); END"
                )
    return parts


@pytest.mark.parametrize(
    ("changes", "parts"),
    [
        ({"title": "B"}, {"title", "title_key", "search_text"}),
        ({"description": "See #2"}, {"description", "search_text", "content_mentions"}),
        ({"tags": ["y"]}, {"tags", "content_tags"}),
        ({"title": "B", "tags": ["y"]}, {"title", "title_key", "search_text", "tags", "content_tags"}),
        ({"title": "A", "description": "See #1", "tags": ["x"], "priority": "high"}, set()),
    ],
)
def test_a_change_writes_only_its_part_of_the_text(service, written, changes, parts):
    """A new tag must not rewrite a long description, nor read its mentions again."""
    task = service.add("A", description="See #1", tags=["x"])
    written.clear()
    service.update(task.id, **changes)
    assert written == parts


def test_a_bulk_change_of_tags_writes_only_the_tags(services, written):
    tasks = [services.tasks.add(f"T{i}", description="See #1") for i in range(3)]
    written.clear()
    services.bulk_tasks.update([(t.id, t.version) for t in tasks], {}, add_tags=["new"])
    assert written == {"tags", "content_tags"}


def test_what_is_derived_from_a_text_follows_each_change(contents, db):
    """Whatever parts change together, the stored row is the one a new text of the same words would have."""

    def stored(content_id: str) -> tuple[object, ...]:
        row = db.query(
            "SELECT title, description, tags, search_text, title_key FROM contents WHERE id = ?", (content_id,)
        )[0]
        mentions = db.query("SELECT task_id FROM content_mentions WHERE content_id = ? ORDER BY 1", (content_id,))
        tags = db.query("SELECT tag_key FROM content_tags WHERE content_id = ? ORDER BY 1", (content_id,))
        return (*row, [r[0] for r in mentions], [r[0] for r in tags])

    values = list(product(("Ôn thi", "Straße"), ("See #1", "#2 and `#3`"), (["Web"], ["Home", "web"])))
    edited = contents.add(Content(None, ContentKind.TASK, "T", created_at=NOW)).id
    for before, after in product(values, values):
        for title, description, tags in (before, after):
            contents.update(Content(edited, ContentKind.TASK, title, description, tags, NOW))
        title, description, tags = after
        fresh = contents.add(Content(None, ContentKind.TASK, title, description, tags, NOW)).id
        assert stored(edited) == stored(fresh)


def test_remove_unreferenced_keeps_content_in_use(contents, service, db):
    task = service.add("Used")
    orphan = contents.add(Content(id=None, kind=ContentKind.TEMPLATE, title="Orphan", created_at=NOW))
    other = contents.add(Content(id=None, kind=ContentKind.TEMPLATE, title="Not a candidate", created_at=NOW))

    assert contents.remove_unreferenced([orphan.id, task.content_id]) == 1
    assert contents.get(task.content_id).title == "Used"
    assert contents.get(orphan.id) is None
    assert contents.get(other.id) is not None  # only the candidates are looked at


def test_remove_unreferenced_works_in_chunks(contents, monkeypatch):
    from orylunex.contents import repository

    monkeypatch.setattr(repository, "MAX_IDS_PER_QUERY", 2)
    orphans = [
        contents.add(Content(id=None, kind=ContentKind.TEMPLATE, title=f"O{i}", created_at=NOW)) for i in range(5)
    ]
    assert contents.remove_unreferenced(o.id for o in orphans) == 5


def test_content_in_use_cannot_be_deleted(service, db):
    task = service.add("A")
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as conn:
        conn.execute("DELETE FROM contents WHERE id = ?", (task.content_id,))


def test_the_tag_keys_are_folded_whatever_the_caller_passed(contents, db):
    """A text copied as it was stored (a run forked from an older template) may carry a tag in another case, or with an
    accent of two code points: its key is the one the tag filter compares, written again when the text changes."""
    saved = contents.add(Content(None, ContentKind.TASK, "T", "", ["Cafe\u0301", "WEB", "web"], NOW))
    keys = [r[0] for r in db.query("SELECT tag_key FROM content_tags WHERE content_id = ? ORDER BY 1", (saved.id,))]
    assert keys == ["café", "web"]
    contents.update(Content(saved.id, ContentKind.TASK, "T", "", ["Home"], NOW))
    keys = [r[0] for r in db.query("SELECT tag_key FROM content_tags WHERE content_id = ?", (saved.id,))]
    assert keys == ["home"]
