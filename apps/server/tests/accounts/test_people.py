"""Members, by an admin's link, and what an admin may change of a person."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from signing import KEY_HEADER, PHRASE, SCRIPT_HEADERS, join, sign_in

from orylunex.accounts.repository import PURGE_BATCH
from orylunex.actors.service import MAX_ACTORS

NEW = "another long phrase"
GONE = (409, {"detail": "This link no longer works: ask for a new one.", "code": "link_gone"})


def make_link(admin, **body):
    res = admin.post("/api/people/links", json={"kind": "invite", **body})
    assert res.status_code == 201, res.text
    return res.json()


def secret_of(link):
    path, _, secret = link["url_path"].partition("#")
    assert path == "/join"
    return secret


def use(app, link, name="carol", password=PHRASE):
    client = TestClient(app, headers=SCRIPT_HEADERS)
    res = client.post("/api/join", json={"secret": secret_of(link), "name": name, "password": password})
    return res


def answer(res):
    return res.status_code, res.json()


def me(client):
    return client.get("/api/session").json()["person"]


def change(admin, person, **changes):
    now = next(a for a in admin.get("/api/actors").json() if a["id"] == person["id"])
    return admin.patch(f"/api/people/{person['id']}", json={"version": now["version"], **changes})


def test_an_invite_makes_a_member_once(app, admin):
    link = make_link(admin)
    assert (link["kind"], link["person"], link["expires_at"]) == ("invite", None, "2026-12-17T09:00:00+00:00")
    listed = admin.get("/api/people/links").json()
    assert listed == [{k: v for k, v in link.items() if k != "url_path"}]  # never its secret again
    joined = use(app, link)
    assert joined.status_code == 200, joined.text
    assert joined.json()["person"] | {"id": 0} == {"id": 0, "name": "carol", "access": "member", "version": 1}
    assert admin.get("/api/people/links").json() == []
    assert answer(use(app, link, "dave")) == GONE
    sign_in(TestClient(app, headers=SCRIPT_HEADERS), "carol")


def test_a_link_that_no_longer_works_is_refused_the_same_whatever_the_reason(app, admin, clock):
    """Before the name is looked at, which would tell who is here."""
    second = join(app, admin, "bob")
    assert change(admin, me(second), access="admin").status_code == 200
    by_bob, withdrawn, expired = make_link(second), make_link(admin), make_link(admin)
    assert admin.delete(f"/api/people/links/{withdrawn['id']}").status_code == 204
    assert admin.delete(f"/api/people/links/{withdrawn['id']}").status_code == 404
    assert change(admin, me(second), access="member").status_code == 200
    assert answer(use(app, by_bob, "Me")) == GONE  # its maker is no longer an admin
    assert answer(use(app, withdrawn, "Me")) == GONE
    clock.now += timedelta(days=7)
    assert answer(use(app, expired, "Me")) == GONE
    assert answer(use(app, {"url_path": "/join#never"}, "Me")) == GONE


def test_a_name_taken_or_a_bad_password_leaves_the_link_open(app, admin):
    link = make_link(admin)
    taken = use(app, link, "ME")
    assert answer(taken) == (
        409,
        {"detail": "'ME' is already taken: choose another name.", "code": "actor_name_taken", "name": "ME"},
    )
    assert use(app, link, "two words").status_code == 422
    assert use(app, link, "carol", "short").json()["detail"] == "A password has 12 to 128 characters."
    assert use(app, link, "long-enough-name", "Long-Enough-Name").json()["detail"] == "A password cannot be your name."
    assert use(app, link).status_code == 200


def test_a_member_counts_toward_the_actors(app, admin):
    with app.state.db.transaction() as conn:
        conn.executemany(
            "INSERT INTO actors (name, kind, created_at) VALUES (?, 'agent', 't')",
            [(f"bot-{i}",) for i in range(MAX_ACTORS - 1)],
        )
    refused = use(app, make_link(admin))
    assert (refused.status_code, refused.json()["detail"]) == (422, "There are already 200 actors")


def test_a_reset_link_sets_a_new_password_and_ends_the_sessions(app, admin, member):
    link = make_link(admin, kind="reset", person_id=me(member)["id"])
    assert (link["person"]["name"], link["expires_at"]) == ("bob", "2026-12-11T09:00:00+00:00")
    res = use(app, link, name=None, password=NEW)
    assert (res.status_code, res.json()["person"]["name"]) == (200, "bob")
    assert member.get("/api/session").status_code == 401
    sign_in(member, "bob", NEW)
    assert answer(use(app, link, None)) == GONE


@pytest.mark.parametrize("end", ["a day", "a new password", "disabled", "made an admin", "made an admin and back"])
def test_a_reset_link_ends(app, admin, member, clock, end):
    """A reset link is for an active member: once the person is an admin, the web never sets their password."""
    person = me(member)
    link = make_link(admin, kind="reset", person_id=person["id"])
    if end == "a day":
        clock.now += timedelta(days=1)
    elif end == "a new password":
        assert member.put("/api/session/password", json={"current": PHRASE, "new": NEW}).status_code == 204
    elif end == "disabled":
        assert change(admin, person, disabled=True).status_code == 200
    else:
        assert change(admin, person, access="admin").status_code == 200
        if end == "made an admin and back":
            assert change(admin, person, access="member").status_code == 200
    assert answer(use(app, link, None)) == GONE


@pytest.mark.parametrize("lost", [{"access": "member"}, {"disabled": True}])
def test_the_links_of_an_admin_who_is_no_longer_one_end_for_good(app, admin, lost):
    """A link stops working when its maker is no longer an active admin, and does not work again once they are,
    as nobody could see or withdraw it meanwhile."""
    as_bob = join(app, admin, "bob")
    bob = me(as_bob)
    assert change(admin, bob, access="admin").status_code == 200
    link = make_link(as_bob)
    assert change(admin, bob, **lost).status_code == 200
    back = {"access": "admin"} if "access" in lost else {"disabled": False}
    assert change(admin, bob, **back).status_code == 200
    assert answer(use(app, link, "mallory")) == GONE


def test_a_reset_link_is_for_an_active_member(app, admin, member):
    reset = {"kind": "reset"}
    assert admin.post("/api/people/links", json=reset).status_code == 422
    assert admin.post("/api/people/links", json={**reset, "person_id": 1}).status_code == 422  # an admin
    assert admin.post("/api/people/links", json={**reset, "person_id": 99}).status_code == 404
    assert admin.post("/api/people/links", json={"kind": "invite", "person_id": 1}).status_code == 422
    person = me(member)
    assert change(admin, person, disabled=True).status_code == 200
    assert admin.post("/api/people/links", json={**reset, "person_id": person["id"]}).status_code == 422


def test_disabling_a_person_ends_their_sessions_and_keeps_what_they_did(app, admin, member):
    task = member.post("/api/tasks", json={"title": "Bob's"}).json()
    person = me(member)
    out = change(admin, person, disabled=True).json()
    assert out == {**person, "disabled": True, "version": person["version"] + 1}
    assert member.get("/api/tasks").status_code == 401
    assert admin.get(f"/api/tasks/{task['id']}/history").json()[0]["actor"]["name"] == "bob"
    assert change(admin, person, disabled=False).json()["disabled"] is False
    assert member.get("/api/tasks").status_code == 401  # ended, not suspended
    sign_in(member, "bob")


def test_the_last_active_admin_stays_one(admin, member):
    boss, bob = me(admin), me(member)
    said = {
        "detail": "Me is the last active admin: make another person admin first.",
        "code": "last_admin",
        "name": "Me",
    }
    for changes in ({"disabled": True}, {"access": "member"}):
        assert answer(change(admin, boss, **changes)) == (409, said)
    assert change(admin, bob, access="admin", disabled=True).status_code == 200  # a disabled admin does not count
    assert answer(change(admin, boss, access="member")) == (409, said)
    assert change(admin, bob, disabled=False).status_code == 200
    assert change(admin, boss, access="member").status_code == 200
    assert admin.get("/api/people/links").status_code == 403  # at the next request


def test_a_change_of_a_stale_person_is_refused_with_who_they_are_now(admin, member):
    bob = me(member)
    renamed = admin.patch(f"/api/people/{bob['id']}", json={"version": bob["version"], "name": "robert"})
    assert renamed.json()["name"] == "robert"
    stale = admin.patch(f"/api/people/{bob['id']}", json={"version": bob["version"], "access": "admin"})
    assert (stale.status_code, stale.json()["code"]) == (409, "version_conflict")
    assert stale.json()["current"] == renamed.json()
    taken = change(admin, bob, name="me")
    assert (taken.status_code, taken.json()["code"]) == (409, "actor_name_taken")
    assert me(member)["name"] == "robert"


def test_an_agent_is_not_a_person(admin):
    made = admin.post("/api/agents", json={"name": "dev-bot", "projects": []}).json()
    assert made["token"]
    bot = next(a for a in admin.get("/api/actors").json() if a["name"] == "dev-bot")
    assert set(bot) == {"id", "name", "kind"}
    res = admin.patch(f"/api/people/{bot['id']}", json={"version": 1, "disabled": True})
    assert res.status_code == 404


def test_the_scheduler_deletes_what_expired_in_batches(app, admin, clock, accounts, monkeypatch):
    """Sessions past their end, links a week past theirs."""
    db = app.state.db
    make_link(admin)
    past = clock.now - timedelta(seconds=1)
    accounts._accounts.add_session("old", "k", 1, past, past)
    with db.transaction() as conn:
        conn.executemany(
            "INSERT INTO sessions VALUES (?, 'k', 1, ?, ?)",
            [(f"old{i}", past.isoformat(), past.isoformat()) for i in range(PURGE_BATCH)],
        )
    batches = []
    real = accounts._accounts.purge_sessions
    monkeypatch.setattr(accounts._accounts, "purge_sessions", lambda b: batches.append(real(b)) or batches[-1])
    assert accounts.purge_expired() == PURGE_BATCH + 1
    assert batches == [PURGE_BATCH, 1]
    assert admin.get("/api/session").status_code == 200
    clock.now += timedelta(days=14, seconds=-1)
    assert accounts.purge_expired() == 0
    clock.now += timedelta(seconds=1)
    assert accounts.purge_expired() == 2  # the admin's session, and the link
    assert [db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("sessions", "links")] == [0, 0]


def test_the_scheduler_runs_the_purge(services, clock):
    from orylunex.core.scheduler import Scheduler
    from orylunex.services import register_jobs

    scheduler = Scheduler(0)
    register_jobs(scheduler, services)
    services.accounts._accounts.add_session("old", "k", 1, clock.now, clock.now)
    scheduler.run_pass()
    assert services.accounts._accounts._db.query("SELECT COUNT(*) FROM sessions")[0][0] == 0


@pytest.mark.parametrize(("sends_key", "status"), [(True, 401), (False, 200)], ids=["with its key", "cookie alone"])
def test_joining_ends_the_session_the_browser_held_only_with_its_key(app, admin, member, sends_key, status):
    """A cookie alone does not prove whose it is: it signs nobody out."""
    link = make_link(admin)
    before = TestClient(app, cookies=dict(member.cookies), headers={KEY_HEADER: member.headers[KEY_HEADER]})
    joining = TestClient(app, cookies=dict(member.cookies), headers=SCRIPT_HEADERS)
    if sends_key:
        joining.headers[KEY_HEADER] = member.headers[KEY_HEADER]
    res = joining.post("/api/join", json={"secret": secret_of(link), "name": "carol", "password": PHRASE})
    assert res.status_code == 200, res.text
    assert before.get("/api/session").status_code == status


def test_the_join_page_learns_at_once_whether_its_link_works(app, admin):
    """Before anything is typed, with no session, and saying only what any refusal of a link says."""
    link = make_link(admin)
    page = TestClient(app, headers=SCRIPT_HEADERS)

    def check(secret):
        return page.post("/api/join/check", json={"secret": secret})

    assert check(secret_of(link)).status_code == 204
    assert use(app, link).status_code == 200
    assert answer(check(secret_of(link))) == GONE
    assert answer(check("never")) == GONE
    assert check(secret_of(link) + "x").status_code == 409
    assert page.post("/api/join/check", json={}).status_code == 422
