"""Headers that limit what a page of this server, or a file it serves, can do in a browser (api.md)."""

import base64
import hashlib

import pytest
from signing import make_app, signed_in

THEME = "\n      (function () { document.documentElement.dataset.theme = 'dark'; })();\n    "


@pytest.fixture
def client(tmp_path, static_dir):
    (static_dir / "index.html").write_text(
        f"<!doctype html><html><head><script>{THEME}</script>"
        '<script type="module" crossorigin src="/assets/app.js"></script></head><body></body></html>'
    )
    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir)) as c:
        yield c


@pytest.mark.parametrize("path", ["/", "/tasks/1", "/api/tasks", "/assets/app.js", "/api/nothing-here"])
def test_every_answer_is_sniffed_by_nobody_and_kept_to_this_site(client, path):
    headers = client.get(path).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cross-origin-resource-policy"] == "same-origin"


@pytest.mark.parametrize("path", ["/", "/tasks/1"])
def test_the_page_runs_only_its_own_scripts(client, path):
    digest = base64.b64encode(hashlib.sha256(THEME.encode()).digest()).decode()
    policy = client.get(path).headers["content-security-policy"]
    assert policy == (
        "default-src 'self'; "
        f"script-src 'self' 'sha256-{digest}'; "
        "style-src 'self'; "
        "img-src 'self' data: blob:; "
        "media-src 'self' blob:; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    )


@pytest.mark.parametrize(
    ("request_args", "status"),
    [
        ({"method": "GET", "url": "/api/tasks", "headers": {"Host": "evil.example"}}, 400),
        (
            {
                "method": "POST",
                "url": "/api/tasks",
                "json": {"title": "Spam"},
                "headers": {"Origin": "https://evil.ex"},
            },
            403,
        ),
        (
            {
                "method": "POST",
                "url": "/api/tasks",
                "content": b"{}",
                "headers": {"Content-Type": "application/json", "Content-Length": str(2 * 1024 * 1024)},
            },
            413,
        ),
    ],
)
def test_a_refusal_before_the_routes_carries_the_same_headers(client, request_args, status):
    """The host name, the other site and the size of the body are refused before any route: those answers are guarded
    like every other one."""
    response = client.request(**request_args)
    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(("secure", "expected"), [("1", "max-age=31536000"), ("0", None), ("", None)])
def test_browsers_are_kept_to_https_only_where_the_setting_says_it_is_served_so(
    tmp_path, static_dir, monkeypatch, secure, expected
):
    """Without HTTPS in front, the header would lock people out of a server that has none."""
    monkeypatch.setenv("ORYLUNEX_SECURE_COOKIES", secure)
    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir), base_url="https://testserver") as c:
        for answer in (c.get("/api/tasks"), c.get("/api/tasks", headers={"Host": "evil.example"})):
            assert answer.headers.get("strict-transport-security") == expected
