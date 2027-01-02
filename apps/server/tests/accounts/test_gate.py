"""The gate: the routes are read from the app itself, so one that a change adds is
checked without anyone listing it here."""

import re

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from signing import KEY_HEADER, SCRIPT_HEADERS, make_app, set_up, sign_in

from orylunex.accounts.gate import SessionGate
from orylunex.web import OPEN_PAGES

OPEN_API = {("POST", "/api/session"), ("POST", "/api/join"), ("POST", "/api/join/check")}
ADMIN_ONLY = {
    ("GET", "/api/backups"),
    ("GET", "/api/orbit/questions"),
    ("GET", "/api/orbit/questions/{question_id}"),
    ("POST", "/api/orbit/questions/{question_id}/answer"),
    ("GET", "/api/agents"),
    ("POST", "/api/agents"),
    ("DELETE", "/api/agents/{agent_id}"),
    ("PUT", "/api/agents/{agent_id}/access"),
    ("POST", "/api/agents/{agent_id}/disable"),
    ("POST", "/api/agents/{agent_id}/enable"),
    ("POST", "/api/agents/{agent_id}/token"),
    ("GET", "/api/people/links"),
    ("POST", "/api/people/links"),
    ("DELETE", "/api/people/links/{link_id}"),
    ("PATCH", "/api/people/{person_id}"),
    ("DELETE", "/api/projects/{project_id}"),
    ("POST", "/api/projects/{project_id}/orbit/start"),
    ("POST", "/api/projects/{project_id}/orbit/restart"),
    ("POST", "/api/projects/{project_id}/orbit/stop"),
    ("POST", "/api/projects/{project_id}/orbit/force-stop"),
    ("POST", "/api/projects/{project_id}/orbit/fetch"),
    ("GET", "/api/projects/{project_id}/orbit/configuration"),
    ("PUT", "/api/projects/{project_id}/orbit/configuration"),
    ("GET", "/api/projects/{project_id}/orbit/log"),
    ("GET", "/api/projects/{project_id}/orbit/log/{run}"),
    ("PUT", "/api/projects/{project_id}/team/limits"),
    ("DELETE", "/api/projects/{project_id}/team/{actor_id}"),
    ("POST", "/api/schedules/timezone"),
    ("PATCH", "/api/settings"),
    ("PUT", "/api/settings/default-statuses"),
    ("PUT", "/api/settings/holidays"),
    ("DELETE", "/api/trash"),
    ("DELETE", "/api/trash/pages/{page_id}"),
    ("DELETE", "/api/trash/schedules/{schedule_id}"),
    ("DELETE", "/api/trash/{task_id}"),
}


@pytest.fixture(autouse=True)
def no_streams(monkeypatch):
    """The walk waits for the whole of each answer, and an open stream has no end: past the gate, `/api/changes` answers
    that too many are open."""
    monkeypatch.setattr("orylunex.core.live.MAX_STREAMS", 0)


def routes_of(app):
    """(method, path) of every route FastAPI serves, the pages of the web UI left out."""
    found = {
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        for method in (getattr(context.original_route, "methods", None) or ())
        if context.path not in OPEN_PAGES
    }
    assert len(found) > 60, "the walk found too few routes"
    return found


def example(path):
    return re.sub(r"\{\w+(:path)?\}", "1", path)


def answered(client, method, path, **headers):
    return client.request(method, example(path), headers=headers)


def refusal(answer):
    """Its status and code; a HEAD has no body."""
    return answer.status_code, answer.json()["code"] if answer.request.method != "HEAD" else "a HEAD"


def expected(method, code):
    return 401, code if method != "HEAD" else "a HEAD"


def unprotected(app, client):
    """The routes, but the open ones, that answer a request without a session with something else than `code`."""
    return {
        (method, path)
        for method, path in routes_of(app) - OPEN_API
        if answered(client, method, path).status_code != 401
    }


def test_before_setup_every_route_asks_for_it(app, static_dir):
    """The pages, their bundles and /inbox answer as they do after."""
    with TestClient(app, headers=SCRIPT_HEADERS, follow_redirects=False) as client:
        for method, path in sorted(routes_of(app) - OPEN_API):
            refused = answered(client, method, path)
            assert refusal(refused) == expected(method, "setup_required"), (method, path)
        for page in OPEN_PAGES:
            assert answered(client, "GET", page).status_code in (200, 307, 308), page
        assert client.get("/assets/app.js").text == "console.log('ok')"
        assert client.get("/no-such-page").status_code == 401
        typed = {"accept": "text/html,*/*"}
        page = client.get("/no-such-page", headers=typed)  # which says so itself, once drawn
        assert (page.status_code, page.text) == (404, (static_dir / "index.html").read_text())
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert client.get("/api/tasks", headers=typed).status_code == 401
        assert client.get("/openapi.json", headers=typed).text == page.text
        assert client.post("/api/session", json={"name": "Me", "password": "whatever it is"}).status_code == 401


def test_without_both_the_cookie_and_the_key_every_route_is_refused(app, admin):
    """Attachments' bytes included; with both, none is."""
    key = admin.headers[KEY_HEADER]
    nothing = TestClient(app, headers=SCRIPT_HEADERS)
    key_only = TestClient(app, headers={**SCRIPT_HEADERS, KEY_HEADER: key})
    cookie_only = TestClient(app, headers=SCRIPT_HEADERS, cookies=dict(admin.cookies))
    walked = sorted(routes_of(app) - OPEN_API)
    assert ("GET", "/api/tasks/{task_id}/attachments/{attachment_id}/content") in walked
    for method, path in walked:
        for client in (nothing, key_only, cookie_only):
            refused = answered(client, method, path)
            assert refusal(refused) == expected(method, "signed_out"), (method, path)
    for method, path in walked:
        if (method, path) != ("DELETE", "/api/session"):  # it would end the session of the walk
            assert answered(admin, method, path).status_code != 401, (method, path)


def test_a_route_left_open_fails_the_walk(tmp_path, static_dir, monkeypatch):
    """The walk itself works: a route the gate lets through is found."""
    real = SessionGate.is_open
    monkeypatch.setattr(SessionGate, "is_open", lambda *a: a[2] == "/api/planted" or real(*a))
    app = make_app(tmp_path / "org.db", static_dir=static_dir, files_dir=tmp_path / "files")

    @app.get("/api/planted")
    def planted():
        return {}

    app.router.routes.insert(0, app.router.routes.pop())  # before the web UI's own routes
    with TestClient(app, headers=SCRIPT_HEADERS) as client:
        assert unprotected(app, client) == {("GET", "/api/planted")}


def test_a_member_is_refused_what_only_an_admin_does(app, member):
    """Exactly the routes written above: one closed or opened by accident fails."""
    refused = set()
    for method, path in sorted(routes_of(app) - OPEN_API - {("DELETE", "/api/session")}):
        answer = answered(member, method, path)
        if answer.status_code == 403:
            assert answer.json() == {"detail": "Only an admin can do this.", "code": "admin_only"}
            refused.add((method, path))
    assert refused == ADMIN_ONLY


def test_what_a_member_is_refused_changes_nothing(admin, member):
    """With valid requests, which an admin's session would carry out."""
    settings = admin.get("/api/settings").json()
    project = admin.post("/api/projects", json={"name": "Shop"}).json()
    task = admin.post("/api/tasks", json={"title": "Old"}).json()
    rule = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "timezone": "UTC"}
    schedule = admin.post("/api/schedules", json={"title": "Report", "rule": rule}).json()
    kept = admin.post("/api/schedules", json={"title": "Backup", "rule": rule}).json()
    for path in (f"/api/tasks/{task['id']}?version=1", f"/api/schedules/{schedule['id']}"):
        assert admin.delete(path).status_code == 200
    version = settings["version"]
    statuses = [{k: s[k] for k in ("name", "color", "category")} for s in settings["default_statuses"]]
    holidays = [{"date": "2027-01-01", "name": "New Year"}]
    for method, path, body in (
        ("PATCH", "/api/settings", {"version": version, "trash_retention_days": 7}),
        ("PUT", "/api/settings/holidays", {"version": version, "holidays": holidays}),
        ("PUT", "/api/settings/default-statuses", {"version": version, "statuses": statuses[::-1]}),
        ("POST", "/api/schedules/timezone", {"from": "UTC", "to": "Asia/Tokyo"}),
        ("DELETE", f"/api/projects/{project['id']}", None),
        ("DELETE", f"/api/trash/{task['id']}", None),
        ("DELETE", f"/api/trash/schedules/{schedule['id']}", None),
        ("DELETE", "/api/trash/pages/1", None),
        ("DELETE", "/api/trash", None),
    ):
        assert refusal(member.request(method, path, json=body)) == (403, "admin_only"), (method, path)
    assert admin.get("/api/settings").json() == settings
    assert admin.get(f"/api/projects/{project['id']}").json() == project
    assert [t["id"] for t in admin.get("/api/trash").json()] == [task["id"]]
    assert [t["id"] for t in admin.get("/api/trash/schedules").json()] == [schedule["id"]]
    assert admin.get(f"/api/schedules/{kept['id']}").json()["rule"]["timezone"] == "UTC"


def test_a_member_reads_the_settings_and_restores_from_the_trash(member):
    assert member.get("/api/settings").json()["timezone"] == "UTC"
    task = member.post("/api/tasks", json={"title": "Mine"}).json()
    assert member.delete(f"/api/tasks/{task['id']}", params={"version": 1}).status_code == 200
    assert [t["id"] for t in member.get("/api/trash").json()] == [task["id"]]
    assert member.post(f"/api/tasks/{task['id']}/restore").status_code == 200
    assert member.get("/api/trash").json() == []


def test_a_websocket_is_closed(app, admin):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect), admin.websocket_connect("/api/tasks"):
        pass


def test_two_databases_keep_their_sessions_apart_in_one_browser(tmp_path, static_dir):
    """A browser sends the cookies of one host to each of its ports."""
    apps = [make_app(tmp_path / n / "o.db", static_dir=static_dir, files_dir=tmp_path / n) for n in ("a", "b")]
    with TestClient(apps[0]) as one, TestClient(apps[1]) as two:
        for app in apps:
            set_up(app)
        sign_in(one)
        two.cookies = one.cookies  # one jar, as in a browser
        sign_in(two)
        assert len(set(one.cookies.keys()) | set(two.cookies.keys())) == 2
        both = {**dict(one.cookies), **dict(two.cookies)}
        for client, app in ((one, apps[0]), (two, apps[1])):
            browser = TestClient(app, cookies=both, headers={KEY_HEADER: client.headers[KEY_HEADER]})
            assert browser.get("/api/session").status_code == 200


def test_the_api_route_class_is_the_one_walked(app):
    """The walk reads FastAPI's flattened routes: were they to go, it would find nothing."""
    assert any(isinstance(c.original_route, APIRoute) for c in iter_route_contexts(app.routes))
