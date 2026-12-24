"""What a browser downloads and keeps: bundles are kept for
good, the page that names them is checked each time, and answers are compressed, except attachments."""

import pytest
from signing import make_app, signed_in

BUNDLE = "console.log('a long enough bundle');\n" * 5000  # over the 64 kB the server reads at a time


@pytest.fixture
def client(tmp_path, static_dir):
    (static_dir / "assets" / "big-1a2b3c.js").write_text(BUNDLE)
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir, files_dir=tmp_path / "files")
    with signed_in(app, headers={"X-Requested-With": "test"}) as test_client:
        yield test_client


def test_a_bundle_is_kept_for_good_and_compressed(client):
    res = client.get("/assets/big-1a2b3c.js")
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in res.headers["vary"]
    assert res.text == BUNDLE
    again = client.get("/assets/big-1a2b3c.js", headers={"If-None-Match": res.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == res.headers["cache-control"]


def test_a_missing_bundle_is_not_remembered(client):
    """An old tab can ask for a bundle that an update removed; the answer must not outlive the update."""
    res = client.get("/assets/gone-1a2b3c.js")
    assert res.status_code == 404
    assert "cache-control" not in res.headers


def test_the_page_is_checked_on_every_visit(client):
    for path in ("/", "/tasks/1"):
        assert client.get(path).headers["cache-control"] == "no-cache"


def test_json_is_compressed_above_one_kilobyte(client):
    small = client.get("/api/stats")
    assert "content-encoding" not in small.headers
    for n in range(5):
        client.post("/api/tasks", json={"title": f"Task {n}", "description": "Long text. " * 50})
    plain = client.get("/api/tasks", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    packed = client.get("/api/tasks")
    assert packed.headers["content-encoding"] == "gzip"
    assert packed.headers["x-total-count"] == "5"
    assert int(packed.headers["content-length"]) < len(plain.content) / 2
    assert packed.json() == plain.json()


def test_an_attachment_is_sent_as_stored(client):
    task = client.post("/api/tasks", json={"title": "Task"}).json()
    data = b"a line of text\n" * 1000
    files = {"file": ("notes.txt", data, "text/plain")}
    item = client.post(f"/api/tasks/{task['id']}/attachments", files=files).json()
    res = client.get(f"/api/tasks/{task['id']}/attachments/{item['id']}/content")
    assert "content-encoding" not in res.headers
    assert res.headers["content-length"] == str(len(data))
    assert res.headers["cache-control"] == "private, no-store"
    assert res.content == data


def test_api_answers_are_not_kept_by_the_browser(client):
    """Task text must not stay in a shared machine's disk cache; a file download keeps its own rule (above)."""
    client.post("/api/tasks", json={"title": "Private"})
    for path in ("/api/tasks", "/api/tasks/1", "/api/trash", "/api/tasks/999"):
        assert client.get(path).headers["cache-control"] == "no-store", path
