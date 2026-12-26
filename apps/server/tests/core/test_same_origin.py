"""Requests from other sites: there are no accounts, so the server
answers only to its own host names (no DNS rebinding) and refuses writes sent by another site's page (no CSRF)."""

import pytest
from signing import make_app, signed_in

EVIL = "https://evil.example"
EVERY_ADDRESS = ".".join(["0"] * 4)  # what --host takes to listen on every network


def trashed_task(client) -> int:
    task = client.post("/api/tasks", json={"title": "Plan"}).json()
    assert client.delete(f"/api/tasks/{task['id']}", params={"version": task["version"]}).status_code == 200
    return task["id"]


@pytest.mark.parametrize(
    "host", ["evil.example", "evil.example:8000", "127.0.0.1.evil.example", "localhost@evil.example"]
)
@pytest.mark.parametrize("path", ["/api/tasks", "/", "/docs"])
def test_another_host_name_is_refused(client, host, path):
    """A page whose name was rebound to this machine's address sends its own name: it reads nothing."""
    response = client.get(path, headers={"Host": host})
    assert (response.status_code, response.json()["code"]) == (400, "unknown_host")
    assert "allowed_hosts in config.toml" in response.json()["detail"]


@pytest.mark.parametrize("host", ["localhost:8000", "LOCALHOST", "127.0.0.1:8000", "[::1]:8000", "localhost."])
def test_the_local_names_are_served(client, host):
    assert client.get("/api/tasks", headers={"Host": host}).status_code == 200


def test_the_listening_address_and_the_allowed_names_are_served(tmp_path, static_dir, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_HOST", "192.168.1.20")
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "tasks.example.lan, Other.lan")
    with signed_in(make_app(tmp_path / "o.db", static_dir=static_dir), base_url="http://localhost") as c:
        for host in ("192.168.1.20:8000", "tasks.example.lan", "other.lan:8443"):
            assert c.get("/api/tasks", headers={"Host": host}).status_code == 200
        assert c.get("/api/tasks", headers={"Host": "192.168.1.21:8000"}).status_code == 400


def test_listening_on_every_address_allows_no_name_by_itself(tmp_path, static_dir, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_HOST", EVERY_ADDRESS)
    monkeypatch.delenv("ORYLUNEX_ALLOWED_HOSTS")
    with signed_in(make_app(tmp_path / "o.db", static_dir=static_dir), base_url="http://localhost") as c:
        assert c.get("/api/tasks", headers={"Host": f"{EVERY_ADDRESS}:8000"}).status_code == 400
        assert c.get("/api/tasks", headers={"Host": "testserver"}).status_code == 400
        assert c.get("/api/tasks", headers={"Host": "localhost:8000"}).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": EVIL},
        {"Origin": "null"},  # a sandboxed frame or a page opened from a file
        {"Origin": "http://testserver.evil.example"},
        {"Origin": "http://testserver:8000"},  # another port is another site's page
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_a_write_from_another_site_is_refused_and_changes_nothing(client, headers):
    task_id = trashed_task(client)
    response = client.post(f"/api/tasks/{task_id}/restore", headers=headers)
    assert (response.status_code, response.json()["code"]) == (403, "cross_site")
    assert client.get(f"/api/tasks/{task_id}").status_code == 404  # still in the trash


def test_a_file_cannot_be_attached_from_another_site(client):
    task = client.post("/api/tasks", json={"title": "Plan"}).json()
    response = client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("notes.txt", b"spam", "text/plain")},
        headers={"Origin": EVIL},
    )
    assert response.status_code == 403
    assert client.get(f"/api/tasks/{task['id']}/attachments").json() == []


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Requested-With": "curl"},  # the command line, scripts
        {"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},  # the web UI
        {"X-Requested-With": "orylunex"},  # the web UI in a browser that sends neither header
        {"Origin": "HTTP://TestServer"},
        {"Sec-Fetch-Site": "none"},  # typed in the address bar
    ],
)
def test_a_write_from_the_app_itself_is_served(client, headers):
    task_id = trashed_task(client)
    assert client.post(f"/api/tasks/{task_id}/restore", headers=headers).status_code == 200


def without_script_header(client):
    """`client` without the header the tests' clients send on every request (tests/conftest.py)."""
    del client.headers["X-Requested-With"]
    return client


def test_a_write_without_origin_nor_a_header_a_page_cannot_send_is_refused(client):
    """An old or odd browser sends neither Origin nor Sec-Fetch-Site: a form of another site's page (a POST without a
    body, an upload), or a "simple" fetch, would pass for a script. Only a request with a header such a page cannot
    send without asking first is served: the JSON type, or `X-Requested-With`."""
    task_id = trashed_task(client)
    bare = without_script_header(client)
    for response in (
        bare.post(f"/api/tasks/{task_id}/restore"),
        bare.post(f"/api/tasks/{task_id}/restore", headers={"Content-Type": "text/plain"}),
        bare.delete(f"/api/trash/{task_id}"),
        bare.post(f"/api/tasks/{task_id}/attachments", files={"file": ("notes.txt", b"spam", "text/plain")}),
    ):
        assert (response.status_code, response.json()["code"]) == (403, "cross_site")
    assert bare.get(f"/api/tasks/{task_id}").status_code == 404  # still in the trash
    assert bare.get("/api/trash").json()[0]["id"] == task_id


def test_a_json_write_without_origin_is_served(client):
    response = without_script_header(client).post("/api/tasks", json={"title": "Plan"})
    assert response.status_code == 201


def test_a_read_from_another_site_is_served(client):
    """The browser keeps the answer from the other site's page (no CORS headers): reading is not a risk."""
    response = client.get("/api/tasks", headers={"Origin": EVIL, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded"])
def test_a_json_write_without_its_json_type_is_refused(client, content_type):
    """The type another site's form or script can send without asking first (a "simple" request): even with no Origin
    and no Sec-Fetch-Site, as from an old browser, the body is not read as JSON, so nothing is written."""
    headers = {"Content-Type": content_type} if content_type else {}
    response = client.post("/api/tasks", content=b'{"title": "Spam"}', headers=headers)
    assert response.status_code == 422
    assert client.get("/api/tasks").json() == []
