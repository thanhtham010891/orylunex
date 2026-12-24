import sqlite3
import threading

import pytest
from signing import make_app, signed_in

from orylunex import config
from orylunex.attachments.api import content_disposition
from orylunex.attachments.checks import MAX_ATTACHMENT_SIZE
from orylunex.attachments.storage import FileStore
from orylunex.schedules.repository import ScheduleRepository

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def upload(client, task_id, name="notes.txt", data=b"hello", content_type="text/plain"):
    return client.post(f"/api/tasks/{task_id}/attachments", files={"file": (name, data, content_type)})


def test_upload_list_download_delete(client, files_dir, add_task):
    task = add_task(client)
    res = upload(client, task["id"], "Báo cáo Q4.txt", "Xin chào".encode())

    assert res.status_code == 201
    item = res.json()
    assert item["filename"] == "Báo cáo Q4.txt"
    assert item["content_type"] == "text/plain"
    assert "storage_key" not in item
    assert client.get(f"/api/tasks/{task['id']}").json()["attachments"] == 1
    assert [a["id"] for a in client.get(f"/api/tasks/{task['id']}/attachments").json()] == [item["id"]]

    content = client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content")
    assert content.content == "Xin chào".encode()
    assert content.headers["content-type"] == "text/plain; charset=utf-8"
    assert content.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in content.headers["content-security-policy"]
    # A page of another site cannot load it (e.g. as an image, to learn whether it exists).
    assert content.headers["cross-origin-resource-policy"] == "same-origin"
    disposition = content.headers["content-disposition"]
    assert disposition == "attachment; filename=\"B_o c_o Q4.txt\"; filename*=UTF-8''B%C3%A1o%20c%C3%A1o%20Q4.txt"

    assert client.delete(f"/api/tasks/{task['id']}/attachments/{item['id']}").status_code == 204
    assert list(files_dir.iterdir()) == []


def test_a_download_is_kept_by_no_cache(client, add_task):
    """A file's bytes do not stay in the disk cache of a shared machine, as the JSON answers do not."""
    task = add_task(client)
    item = upload(client, task["id"]).json()
    content = client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content")
    assert content.headers["cache-control"] == "private, no-store"


def test_a_download_is_sent_from_the_file_as_it_is_read(client, monkeypatch, add_task):
    """The bytes go from the file to the client a part at a time: they are never all read into memory at once."""
    task = add_task(client)
    item = upload(client, task["id"], "shot.png", PNG, "image/png").json()

    def whole_file(*_args):
        raise AssertionError("the whole file was read into memory")

    monkeypatch.setattr(FileStore, "read", whole_file)
    content = client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content")
    assert (content.status_code, content.content) == (200, PNG)
    assert content.headers["content-type"] == "image/png"
    assert content.headers["content-length"] == str(len(PNG))


def test_a_download_whose_file_is_missing_is_404(client, files_dir, add_task):
    task = add_task(client)
    item = upload(client, task["id"]).json()
    for path in files_dir.iterdir():
        path.unlink()
    assert client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content").status_code == 404


def test_content_disposition_escapes_quotes_and_backslashes():
    header = content_disposition("attachment", 'a"b\\c;d.txt')
    assert header == "attachment; filename=\"a_b_c;d.txt\"; filename*=UTF-8''a%22b%5Cc%3Bd.txt"


def test_images_are_inline_unless_download(client, add_task):
    task = add_task(client)
    item = upload(client, task["id"], "shot.png", PNG, "image/png").json()
    url = f"/api/tasks/{task['id']}/attachments/{item['id']}/content"

    assert client.get(url).headers["content-disposition"].startswith("inline;")
    assert client.get(url, params={"download": "true"}).headers["content-disposition"].startswith("attachment;")
    assert client.get(url, params={"download": "1"}).status_code == 422


def test_client_content_type_is_ignored(client, add_task):
    task = add_task(client)
    item = upload(client, task["id"], "page.txt", b"<script>alert(1)</script>", "text/html").json()
    assert item["content_type"] == "text/plain"


@pytest.mark.parametrize(
    "name, data, status",
    [
        ("virus.exe", b"MZ", 415),
        ("image.svg", b"<svg/>", 415),
        ("fake.png", b"<html>", 415),
        ("empty.txt", b"", 422),
        ("..", b"x", 422),
    ],
)
def test_upload_rejections(client, name, data, status, add_task):
    task = add_task(client)
    assert upload(client, task["id"], name, data).status_code == status


def test_upload_too_large_is_413(client, files_dir, add_task):
    task = add_task(client)
    res = upload(client, task["id"], "big.txt", b"x" * (MAX_ATTACHMENT_SIZE + 1))
    assert res.status_code == 413
    assert not files_dir.exists() or list(files_dir.iterdir()) == []


def test_upload_past_the_total_limit_is_413(tmp_path, static_dir, files_dir, monkeypatch, add_task):
    monkeypatch.setenv("ORYLUNEX_MAX_FILES_MB", "1")
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir, files_dir=files_dir)
    with signed_in(app, headers={"X-Requested-With": "test"}) as limited:
        task = add_task(limited)
        assert upload(limited, task["id"], "a.txt", b"x" * 700_000).status_code == 201
        res = upload(limited, task["id"], "b.txt", b"x" * 400_000)
        assert res.status_code == 413
        assert "at most 1 MB" in res.json()["detail"]
        assert len(list(files_dir.iterdir())) == 1


def test_upload_requires_multipart_with_one_file_field(client, add_task):
    task = add_task(client)
    url = f"/api/tasks/{task['id']}/attachments"

    assert client.post(url, json={"file": "x"}).status_code == 415
    assert client.post(url, files={"other": ("a.txt", b"x")}).status_code == 422
    assert client.post(url, files={"file": ("a.txt", b"x")}, data={"note": "hi"}).status_code == 422
    two = [("file", ("a.txt", b"x")), ("file", ("b.txt", b"y"))]
    assert client.post(url, files=two).status_code == 422
    assert client.post(url, data={"file": "not a file"}).status_code == 415  # urlencoded, not multipart
    assert client.post(url, files={"file": (None, "not a file")}).status_code == 422  # text field


def test_attachments_of_trashed_task_are_404(client, add_task):
    task = add_task(client)
    item = upload(client, task["id"]).json()
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert client.get(f"/api/tasks/{task['id']}/attachments").status_code == 404
    assert client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content").status_code == 404
    assert upload(client, task["id"]).status_code == 404


def test_attachment_of_other_task_is_404(client, add_task):
    a, b = add_task(client), add_task(client)
    item = upload(client, a["id"]).json()
    assert client.get(f"/api/tasks/{b['id']}/attachments/{item['id']}").status_code == 404


def test_purging_task_deletes_its_files(client, files_dir, add_task):
    task = add_task(client)
    upload(client, task["id"])
    assert len(list(files_dir.iterdir())) == 1

    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    # Already in the trash: 404, file kept.
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    assert len(list(files_dir.iterdir())) == 1
    assert client.delete(f"/api/trash/{task['id']}").status_code == 204
    assert list(files_dir.iterdir()) == []


def test_empty_trash_deletes_files(client, files_dir, add_task):
    task = add_task(client)
    upload(client, task["id"])
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})
    client.delete("/api/trash")
    assert list(files_dir.iterdir()) == []


def test_files_go_with_the_batches_done_before_a_failure(client, files_dir, add_task, monkeypatch):
    """The rows are gone for good: their files do not wait for the next start or pass of the scheduler."""
    task = add_task(client)
    upload(client, task["id"])
    client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]})

    def fail(*_args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ScheduleRepository, "delete_trashed", fail)
    assert client.delete("/api/trash").status_code == 503
    assert list(files_dir.iterdir()) == []


def other_request_finishes_while(client, slow_method, monkeypatch, start_slow):
    """Make `FileStore.<slow_method>` wait until released, start the slow request with `start_slow`, and check that
    another request finishes meanwhile (no file I/O under the
    request lock). Returns the slow request's response."""
    entered, release = threading.Event(), threading.Event()
    real = getattr(FileStore, slow_method)

    def slow(self, *args):
        entered.set()
        release.wait(10)
        return real(self, *args)

    monkeypatch.setattr(FileStore, slow_method, slow)
    result = {}
    slow_thread = threading.Thread(target=lambda: result.update(slow=start_slow()))
    slow_thread.start()
    try:
        assert entered.wait(10)
        other = threading.Thread(target=lambda: result.update(other=client.post("/api/tasks", json={"title": "B"})))
        other.start()
        other.join(5)
        assert not other.is_alive(), "a request waited for the file I/O of another"
        assert result["other"].status_code == 201
    finally:
        release.set()
        slow_thread.join(10)
    return result["slow"]


def test_a_slow_download_does_not_hold_up_other_requests(client, monkeypatch, add_task):
    task = add_task(client)
    item = upload(client, task["id"]).json()
    url = f"/api/tasks/{task['id']}/attachments/{item['id']}/content"
    res = other_request_finishes_while(client, "file", monkeypatch, lambda: client.get(url))
    assert (res.status_code, res.content) == (200, b"hello")


def test_a_slow_upload_does_not_hold_up_other_requests(client, monkeypatch, add_task):
    task = add_task(client)
    res = other_request_finishes_while(client, "save", monkeypatch, lambda: upload(client, task["id"]))
    assert res.status_code == 201
    assert [a["filename"] for a in client.get(f"/api/tasks/{task['id']}/attachments").json()] == ["notes.txt"]


def test_upload_to_a_missing_task_leaves_no_file(client, files_dir):
    assert upload(client, 999).status_code == 404
    assert list(files_dir.iterdir()) == []


@pytest.mark.parametrize(("value", "expected"), [("", 10 * 1024**3), ("0", None), ("5", 5 * 1024**2)])
def test_max_files_setting(monkeypatch, value, expected):
    monkeypatch.setenv("ORYLUNEX_MAX_FILES_MB", value)
    assert config.max_files_bytes() == expected


@pytest.mark.parametrize("value", ["-1", "ten"])
def test_max_files_setting_rejects_bad_values(monkeypatch, value):
    monkeypatch.setenv("ORYLUNEX_MAX_FILES_MB", value)
    with pytest.raises(ValueError, match="ORYLUNEX_MAX_FILES_MB"):
        config.max_files_bytes()
