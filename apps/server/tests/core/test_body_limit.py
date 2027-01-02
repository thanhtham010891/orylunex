"""Limits no client can pass: the size of a request body, and showing the
server's pages in a frame."""

import asyncio
import json

import pytest
from signing import make_app, session_headers

from orylunex.attachments.api import max_upload_bytes
from orylunex.attachments.checks import SizeLimits
from orylunex.core.middleware import MAX_BODY_BYTES
from orylunex.tasks.fields import MAX_DESCRIPTION_LENGTH


def oversized_task() -> bytes:
    return json.dumps({"title": "Plan", "description": "x" * MAX_BODY_BYTES}).encode()


def test_a_body_over_the_limit_is_refused_before_it_is_read(client):
    response = client.post("/api/tasks", content=oversized_task(), headers={"Content-Type": "application/json"})
    assert (response.status_code, response.json()) == (413, {"detail": "The request body is too large"})
    assert client.get("/api/tasks").json() == []


def test_a_body_without_a_length_is_counted_as_it_arrives(client):
    body = oversized_task()
    chunks = (body[i : i + 64 * 1024] for i in range(0, len(body), 64 * 1024))
    response = client.post("/api/tasks", content=chunks, headers={"Content-Type": "application/json"})
    assert "content-length" not in response.request.headers
    assert (response.status_code, response.json()) == (413, {"detail": "The request body is too large"})
    assert client.get("/api/tasks").json() == []


def test_a_length_that_is_not_a_number_is_refused(client):
    response = client.post(
        "/api/tasks", content=b"{}", headers={"Content-Type": "application/json", "Content-Length": "-1"}
    )
    assert response.status_code == 413


def test_the_longest_description_fits_under_the_limit(client):
    """Each emoji takes 4 bytes in UTF-8, and 12 as JSON escapes: the longest description still fits."""
    body = {"title": "Plan", "description": "\U0001f600" * MAX_DESCRIPTION_LENGTH}
    assert client.post("/api/tasks", json=body).status_code == 201


def test_an_upload_keeps_its_own_larger_limit(client):
    task = client.post("/api/tasks", json={"title": "Plan"}).json()
    data = b"%PDF-1.4\n" + b"0" * (SizeLimits.file - 1024)
    response = client.post(f"/api/tasks/{task['id']}/attachments", files={"file": ("big.pdf", data, "application/pdf")})
    assert len(data) > MAX_BODY_BYTES
    assert response.status_code == 201, response.text


def send_upload(app, headers: list[tuple[bytes, bytes]], chunks: int) -> tuple[int, int]:
    """POST a multipart upload of a file of `chunks` chunks of 64 KiB straight to the ASGI `app`, a chunk at each
    `receive`, as a server reads a body sent with `Transfer-Encoding: chunked`. Returns the status of the answer and
    how many bytes of the body the app read."""
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="big.txt"\r\nContent-Type: text/plain\r\n\r\n'
    parts = [head, *[b"x" * 64 * 1024] * chunks, b"\r\n--b--\r\n"]
    read = 0
    status = 0

    async def receive():
        nonlocal read
        if not parts:
            return {"type": "http.disconnect"}
        body = parts.pop(0)
        read += len(body)
        return {"type": "http.request", "body": body, "more_body": bool(parts)}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/tasks/1/attachments",
        "raw_path": b"/api/tasks/1/attachments",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"localhost"),
            (b"content-type", b"multipart/form-data; boundary=b"),
            *session_headers(app),
            *headers,
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("localhost", 8000),
    }
    asyncio.run(app(scope, receive, send))
    return status, read


@pytest.mark.parametrize(
    "headers",
    [
        # h11 takes the chunks and ignores the length: the length said nothing of what was sent.
        [(b"content-length", b"1000"), (b"transfer-encoding", b"chunked"), (b"x-requested-with", b"test")],
        [(b"transfer-encoding", b"chunked"), (b"x-requested-with", b"test")],
    ],
)
def test_an_upload_over_its_limit_is_refused_as_it_arrives(tmp_path, static_dir, headers):
    """The bytes received are counted, whatever the request says of its length: the body is refused once it passes the
    limit of an upload, before the rest of it is read (and written to a temporary file)."""
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir)
    try:
        status, read = send_upload(app, headers, chunks=1000)  # 62 MiB
    finally:
        app.state.db.close()
    assert status in (411, 413)
    assert read <= max_upload_bytes(SizeLimits()) + 64 * 1024


def test_an_upload_that_lies_about_its_length_is_refused_with_413(tmp_path, static_dir):
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir)
    headers = [(b"content-length", b"1000"), (b"transfer-encoding", b"chunked"), (b"x-requested-with", b"test")]
    try:
        assert send_upload(app, headers, chunks=1000)[0] == 413
    finally:
        app.state.db.close()


@pytest.mark.parametrize("path", ["/api/tasks", "/api/nothing-here"])
def test_no_answer_can_be_shown_in_a_frame(client, path):
    headers = client.get(path).headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"


def test_a_policy_that_is_set_keeps_its_directives(client):
    task = client.post("/api/tasks", json={"title": "Plan"}).json()
    upload = client.post(
        f"/api/tasks/{task['id']}/attachments", files={"file": ("a.txt", b"hello", "text/plain")}
    ).json()
    response = client.get(f"/api/tasks/{task['id']}/attachments/{upload['id']}/content")
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox; frame-ancestors 'none'"
    assert response.headers.get_list("content-security-policy") == [response.headers["content-security-policy"]]
