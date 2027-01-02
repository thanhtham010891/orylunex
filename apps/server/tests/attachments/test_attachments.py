import pytest

from orylunex.attachments.checks import (
    MAX_ATTACHMENTS_PER_TASK,
    MAX_FILENAME_LENGTH,
    MAX_PARSED_JSON,
    FileTooLargeError,
    SizeLimits,
    UnsupportedFileError,
    clean_filename,
    detect_content_type,
)
from orylunex.attachments.repository import AttachmentRepository
from orylunex.attachments.service import (
    MIN_FREE_DISK_BYTES,
    AttachmentNotFoundError,
    AttachmentService,
    StorageFullError,
)
from orylunex.attachments.storage import FileStore
from orylunex.tasks.lookup import TaskNotFoundError
from orylunex.tasks.numbers import NumberRepository


def stored_keys(store):
    return {path.name for path in store.root.iterdir()} if store.root.is_dir() else set()


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 8
PDF = b"%PDF-1.7\n%..."


@pytest.fixture
def store(tmp_path):
    return FileStore(tmp_path / "files")


@pytest.fixture
def attachments(db, store, repo, event_repo, clock):
    return AttachmentService(
        AttachmentRepository(db),
        store,
        repo,
        NumberRepository(db),
        event_repo,
        clock=clock,
        page_changed=lambda _p, _at: 1,
    )


# ---------------- file names ----------------


@pytest.mark.parametrize(
    "raw, clean",
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\notes.md", "notes.md"),
        ("  spaced name.txt  ", "spaced name.txt"),
        ("evil\u202egnp.txt", "evilgnp.txt"),  # right-to-left override removed
        ("tab\tand\nnewline.txt", "tabandnewline.txt"),
        ("Cafe\u0301.txt", "Café.txt"),  # NFC
        ("ảnh chụp.png", "ảnh chụp.png"),
    ],
)
def test_clean_filename(raw, clean):
    assert clean_filename(raw) == clean


@pytest.mark.parametrize("raw", ["", "   ", "../", "..", "a/b/", "\u202e"])
def test_clean_filename_rejects_empty(raw):
    with pytest.raises(ValueError):
        clean_filename(raw)


def test_clean_filename_length_limit():
    assert clean_filename("a" * (MAX_FILENAME_LENGTH - 4) + ".txt")
    with pytest.raises(ValueError):
        clean_filename("a" * MAX_FILENAME_LENGTH + ".txt")


# ---------------- content detection ----------------


@pytest.mark.parametrize(
    "name, data, expected",
    [
        ("a.png", PNG, "image/png"),
        ("a.JPG", JPEG, "image/jpeg"),
        ("a.jpeg", JPEG, "image/jpeg"),
        ("a.gif", GIF, "image/gif"),
        ("a.webp", WEBP, "image/webp"),
        ("a.pdf", PDF, "application/pdf"),
        ("a.txt", "Xin chào\n".encode(), "text/plain"),
        ("a.txt", b"\xef\xbb\xbfwith BOM", "text/plain"),
        ("a.md", b"# Title", "text/markdown"),
        ("a.csv", b"a,b\r\n1,2", "text/csv"),
        ("a.json", b'{"ok": true}', "application/json"),
    ],
)
def test_detects_allowed_types(name, data, expected):
    assert detect_content_type(name, data) == expected


@pytest.mark.parametrize(
    "name, data",
    [
        ("a.exe", b"MZ..."),
        ("a.svg", b"<svg onload=alert(1)>"),
        ("a.html", b"<script>"),
        ("noextension", b"text"),
        ("a.png", JPEG),  # wrong magic bytes
        ("a.png", b"<html>"),  # text disguised as an image
        ("a.pdf", b"not a pdf"),
        ("a.txt", PNG),  # image disguised as text
        ("a.txt", b"\xff\xfe\x00bad"),  # not UTF-8
        ("a.txt", b"bin\x00ary"),  # NUL byte
        ("a.json", b"{not json"),
        ("a.json", b"[" * 200_000),  # nested deeper than the parser can go
        ("a.png.exe", PNG),
    ],
)
def test_rejects_unsupported_or_mismatched(name, data):
    with pytest.raises(UnsupportedFileError):
        detect_content_type(name, data)


# ---------------- store ----------------


def test_store_round_trip(store):
    key = store.save(b"data")
    assert len(key) == 32
    assert store.read(key) == b"data"
    assert stored_keys(store) == {key}
    store.delete(key)
    assert stored_keys(store) == set()


@pytest.mark.parametrize("key", ["../secret", "a" * 31, "A" * 32, "x" * 32, ""])
def test_store_rejects_invalid_keys(store, key):
    with pytest.raises(ValueError):
        store.read(key)


# ---------------- service ----------------


def test_add_list_read_delete(service, attachments, store):
    task = service.add("With files")
    added = attachments.add(task.id, "../photo.png", PNG)

    assert (added.filename, added.content_type, added.size) == ("photo.png", "image/png", len(PNG))
    assert len(added.sha256) == 64
    assert [a.id for a in attachments.list(task.id)] == [added.id]
    assert attachments.read(task.id, added.id)[1] == PNG
    assert attachments.counts([task.id]) == {task.id: 1}

    attachments.delete(task.id, added.id)
    assert attachments.list(task.id) == []
    assert stored_keys(store) == set()


def test_attachment_belongs_to_its_task(service, attachments):
    a, b = service.add("A"), service.add("B")
    item = attachments.add(a.id, "a.txt", b"x")
    with pytest.raises(AttachmentNotFoundError):
        attachments.get(b.id, item.id)
    with pytest.raises(AttachmentNotFoundError):
        attachments.delete(b.id, item.id)


def test_size_limits(service, attachments, store):
    task = service.add("A")
    with pytest.raises(ValueError, match="empty"):
        attachments.add(task.id, "a.txt", b"")
    with pytest.raises(FileTooLargeError):
        attachments.add(task.id, "a.txt", b"x" * (SizeLimits.file + 1))
    assert attachments.add(task.id, "a.txt", b"x" * SizeLimits.file).size == SizeLimits.file
    assert len(stored_keys(store)) == 1


def test_count_limit(service, attachments):
    task = service.add("A")
    for i in range(MAX_ATTACHMENTS_PER_TASK):
        attachments.add(task.id, f"{i}.txt", b"x")
    with pytest.raises(ValueError, match="at most"):
        attachments.add(task.id, "more.txt", b"x")


def test_rejected_upload_leaves_no_file(service, attachments, store):
    task = service.add("A")
    with pytest.raises(UnsupportedFileError):
        attachments.add(task.id, "a.png", b"fake")
    assert stored_keys(store) == set()


def test_trashed_task_attachments_are_hidden(service, attachments):
    task = service.add("A")
    item = attachments.add(task.id, "a.txt", b"x")
    service.delete(task.id)
    with pytest.raises(TaskNotFoundError):
        attachments.list(task.id)
    with pytest.raises(TaskNotFoundError):
        attachments.read(task.id, item.id)
    service.restore(task.id)
    assert attachments.read(task.id, item.id)[1] == b"x"


def test_a_purge_deletes_its_own_files_without_listing_the_folder(service, attachments, store, monkeypatch):
    """Rows deleted by a cascade leave their keys behind (migration 3): only those files go, the folder is not
    listed, however many files it holds."""
    keep, gone = service.add("Keep"), service.add("Gone")
    attachments.add(keep.id, "k.txt", b"k")
    attachments.add(gone.id, "g1.txt", b"g")
    attachments.add(gone.id, "g2.txt", b"g")
    service.delete(gone.id)
    service.purge(gone.id)

    def listed(*_args, **_kwargs):
        raise AssertionError("the folder was listed")

    monkeypatch.setattr(type(store.root), "iterdir", listed)
    assert attachments.remove_deleted() == 2
    monkeypatch.undo()
    assert len(stored_keys(store)) == 1
    assert attachments.list(keep.id)[0].filename == "k.txt"
    assert attachments.remove_deleted() == 0  # nothing is left to delete


def test_deleting_one_attachment_leaves_nothing_to_delete_later(service, attachments, store):
    task = service.add("T")
    item = attachments.add(task.id, "a.txt", b"a")
    attachments.delete(task.id, item.id)
    assert stored_keys(store) == set()
    assert attachments.remove_deleted() == 0


def test_a_deletion_stopped_before_its_file_went_is_finished_later(service, attachments, store, monkeypatch):
    task = service.add("T")
    item = attachments.add(task.id, "a.txt", b"a")
    monkeypatch.setattr(store, "delete", lambda key: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        attachments.delete(task.id, item.id)
    monkeypatch.undo()
    assert store.file(item.storage_key).is_file()
    assert attachments.remove_deleted() == 1
    assert stored_keys(store) == set()


def test_missing_file_on_disk_is_not_found(service, attachments, store):
    task = service.add("A")
    item = attachments.add(task.id, "a.txt", b"x")
    store.delete(item.storage_key)
    with pytest.raises(AttachmentNotFoundError):
        attachments.read(task.id, item.id)


def test_attachment_events_without_version_bump(service, attachments, queries):
    task = service.add("A")
    item = attachments.add(task.id, "notes.md", b"# hi")
    attachments.delete(task.id, item.id)

    events, _ = queries.history(task.id)
    assert [(e.type, e.changes) for e in reversed(events)][1:] == [
        ("attachment_added", {"filename": "notes.md", "size": 4}),
        ("attachment_deleted", {"filename": "notes.md", "size": 4}),
    ]
    assert service.get(task.id).version == 1


def test_failed_attach_deletes_its_file_and_forgets_it(service, attachments, store):
    task = service.add("A")
    service.delete(task.id)
    stored = attachments.store("a.txt", b"x")
    with pytest.raises(TaskNotFoundError):
        attachments.attach(task.id, stored)
    assert stored_keys(store) == set()


def test_deleting_a_missing_row_says_so(db):
    assert AttachmentRepository(db).delete(999) is False


# ---------------- storage limits ----------------


def test_files_past_the_total_limit_are_refused_and_not_kept(db, store, repo, event_repo, clock, service):
    limited = AttachmentService(
        AttachmentRepository(db),
        store,
        repo,
        NumberRepository(db),
        event_repo,
        clock,
        10,
        page_changed=lambda _p, _at: 1,
    )
    task = service.add("T")
    limited.add(task.id, "a.txt", b"x" * 6)
    with pytest.raises(StorageFullError, match="at most 10 bytes"):
        limited.add(task.id, "b.txt", b"x" * 5)
    assert len(stored_keys(store)) == 1  # the refused file is not left behind
    limited.add(task.id, "c.txt", b"x" * 4)  # up to the limit itself


def test_a_file_that_would_fill_the_disk_is_refused(attachments, service, store, monkeypatch):
    task = service.add("T")
    free = MIN_FREE_DISK_BYTES + 3
    monkeypatch.setattr("orylunex.attachments.service.disk_free", lambda _path: free)
    attachments.add(task.id, "a.txt", b"x" * 3)
    with pytest.raises(StorageFullError, match="disk"):
        attachments.add(task.id, "b.txt", b"x" * 4)
    assert len(stored_keys(store)) == 1


def test_json_too_large_to_parse_is_taken_as_text():
    """Parsing holds everything else up, for seconds."""
    large = b"[" + b" " * MAX_PARSED_JSON
    assert detect_content_type("a.json", large) == "application/json"
    with pytest.raises(UnsupportedFileError, match="not valid JSON"):
        detect_content_type("a.json", large[:-1])
