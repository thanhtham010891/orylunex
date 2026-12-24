"""A request whose body comes late: the gate let it in by its headers, and its person lost their rights before the rest
arrived. It is judged by what they may do once the whole of it is there."""

import asyncio
import json

import pytest
from signing import KEY_HEADER, SCRIPT_HEADERS, sign_in

from orylunex.accounts.service import AdminOnlyError
from orylunex.actors.models import Access, actor_ref
from orylunex.core.acting import acting

SIGNED_OUT, ADMIN_ONLY = (401, "signed_out"), (403, "admin_only")


def held(app, client, method, path, body, before_the_body, content_type="application/json"):
    """Sends the request straight to the ASGI app: `before_the_body` runs once the app asks for the body, so after the
    gate. Returns its status and code."""
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    sent = {
        **SCRIPT_HEADERS,
        "Host": "testserver",
        "Cookie": "; ".join(f"{name}={value}" for name, value in client.cookies.items()),
        KEY_HEADER: client.headers[KEY_HEADER],
        "Content-Type": content_type,
        "Content-Length": str(len(content)),
    }
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(name.lower().encode(), value.encode()) for name, value in sent.items()],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    waiting, status, answer = [content], 0, b""

    async def receive():
        if not waiting:
            return {"type": "http.disconnect"}
        await asyncio.to_thread(before_the_body)
        return {"type": "http.request", "body": waiting.pop(), "more_body": False}

    async def send(message):
        nonlocal status, answer
        if message["type"] == "http.response.start":
            status = message["status"]
        else:
            answer += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    assert not waiting, "the app never asked for the body"
    return status, json.loads(answer).get("code")


@pytest.fixture
def change(admin):
    """Changes bob, as the admin; returns him."""

    def change(**fields):
        bob = next(a for a in admin.get("/api/actors").json() if a["name"] == "bob")
        if fields:
            answer = admin.patch(f"/api/people/{bob['id']}", json={"version": bob["version"], **fields})
            assert answer.status_code == 200, answer.text
            return answer.json()
        return bob

    return change


LOSES = [({"access": "member"}, ADMIN_ONLY), ({"disabled": True}, SIGNED_OUT)]


@pytest.mark.parametrize(("loses", "refused"), LOSES)
def test_an_admin_no_more_cannot_finish_a_change_of_the_settings(app, admin, member, change, loses, refused):
    change(access="admin")
    settings = admin.get("/api/settings").json()
    body = {"version": settings["version"], "trash_retention_days": 7}
    assert held(app, member, "PATCH", "/api/settings", body, lambda: change(**loses)) == refused
    assert admin.get("/api/settings").json() == settings


@pytest.mark.parametrize(("loses", "refused"), LOSES)
def test_an_admin_no_more_cannot_make_themselves_one_again(app, member, change, loses, refused):
    bob = change(access="admin")
    # The version he will have once changed: he can guess it.
    body = {"version": bob["version"] + 1, "access": "admin", "disabled": False}
    after = []
    path = f"/api/people/{bob['id']}"
    assert held(app, member, "PATCH", path, body, lambda: after.append(change(**loses))) == refused
    assert (change()["access"], change()["disabled"]) == (after[0]["access"], after[0]["disabled"])


def test_a_disabled_member_cannot_finish_a_change(app, admin, member, change):
    task = admin.post("/api/tasks", json={"title": "Plan"}).json()
    files = f"/api/tasks/{task['id']}/attachments"
    form = (
        b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\nhello\r\n--b--\r\n"
    )
    for path, body, kind in (
        ("/api/tasks", {"title": "Late"}, "application/json"),
        (files, form, "multipart/form-data; boundary=b"),
    ):
        assert held(app, member, "POST", path, body, lambda: change(disabled=True), kind) == SIGNED_OUT, path
        change(disabled=False)
        sign_in(member, "bob")
    assert [t["title"] for t in admin.get("/api/tasks").json()] == ["Plan"]
    assert admin.get(files).json() == []


def test_a_late_body_of_someone_who_kept_their_rights_is_served(app, member, change):
    assert held(app, member, "POST", "/api/tasks", {"title": "Slow"}, lambda: None)[0] == 201
    change(access="admin")
    assert held(app, member, "POST", "/api/people/links", {"kind": "invite"}, lambda: None)[0] == 201


@pytest.mark.parametrize("loses", [{"access": "member"}, {"disabled": True}])
def test_a_change_of_a_person_checks_the_admin_in_the_transaction_that_writes(accounts, member, change, loses):
    """The last instant, between the route's check and the write: the rights they gave back to themselves would stay."""
    change(access="admin")
    bob = accounts.person(change()["id"])
    change(**loses)
    version = change()["version"]
    with acting(actor_ref(bob)), pytest.raises(AdminOnlyError):
        accounts.update_person(bob.id, version, access=Access.ADMIN, disabled=False)
    # The command line acts as nobody.
    assert accounts.update_person(bob.id, version, access=Access.ADMIN, disabled=False).access == Access.ADMIN
