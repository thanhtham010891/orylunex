"""Signing in and out, one's own password, and what they are limited to."""

import asyncio
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from signing import ADMIN, CHEAP, KEY_HEADER, PHRASE, SCRIPT_HEADERS, join, make_app, set_up, sign_in
from starlette.datastructures import Headers

from orylunex.accounts import service as account_service
from orylunex.accounts.api import PasswordChecks
from orylunex.accounts.models import PasswordCost
from orylunex.accounts.passwords import hash_password
from orylunex.core.errors import BusyError, TooManyAttemptsError
from orylunex.core.limits import MAX_FAILURES, MAX_IN_FLIGHT, Attempts

NEW = "another long phrase"


WRONG = "not the password"


def attempt(client, name=ADMIN, password=WRONG):
    return client.post("/api/session", json={"name": name, "password": password})


@pytest.fixture
def checks(monkeypatch):
    """The passwords checked, in order."""
    checked = []
    real = account_service.verify_password

    def verify(password, stored):
        checked.append(password)
        return real(password, stored)

    monkeypatch.setattr(account_service, "verify_password", verify)
    return checked


def test_signing_in_gives_a_cookie_and_a_key(visitor):
    """The cookie is not for scripts, and stays on this site."""
    res = attempt(visitor, "  me ", PHRASE)  # a name in any case, spaces around it
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"key", "person", "expires_at"}
    assert body["person"] == {"id": 1, "name": "Me", "access": "admin", "version": 1}
    assert body["expires_at"] == "2026-12-24T09:00:00+00:00"
    cookie = res.headers["set-cookie"]
    name, _, rest = cookie.partition("=")
    assert name.startswith("orylunex_") and len(name) == len("orylunex_") + 12
    assert "HttpOnly" in rest and "SameSite=strict" in rest and "Max-Age=1209600" in rest and "Path=/" in rest
    assert "Secure" not in rest
    visitor.headers[KEY_HEADER] = body["key"]
    assert visitor.get("/api/session").json() == {"person": body["person"], "expires_at": body["expires_at"]}


def test_the_cookie_is_secure_when_the_setting_says_so(tmp_path, static_dir, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_SECURE_COOKIES", "1")
    app = make_app(tmp_path / "o.db", static_dir=static_dir, files_dir=tmp_path / "files")
    with TestClient(app, base_url="https://testserver", headers=SCRIPT_HEADERS) as client:
        set_up(app)
        assert "Secure" in attempt(client, password=PHRASE).headers["set-cookie"]
        sign_in(client)
        assert "Secure" in client.delete("/api/session").headers["set-cookie"]


def test_every_refused_sign_in_looks_the_same_and_costs_one_check(app, admin, visitor, checks):
    """Neither the answer nor the work tells whether a name exists."""
    admin.post("/api/agents", json={"name": "dev-bot", "projects": []})
    bob = join(app, admin, "bob").get("/api/session").json()["person"]
    disabled = admin.patch(f"/api/people/{bob['id']}", json={"version": bob["version"], "disabled": True})
    assert disabled.status_code == 200, disabled.text
    checks.clear()
    answers = [
        attempt(visitor, name, password)
        for name, password in ((ADMIN, "wrong"), ("nobody", "wrong"), ("dev-bot", "wrong"), ("bob", PHRASE))
    ]
    assert {(a.status_code, a.content) for a in answers} == {
        (401, b'{"detail":"The name or the password is wrong.","code":"sign_in_failed"}')
    }
    assert len({frozenset((k, v) for k, v in a.headers.items() if k != "date") for a in answers}) == 1
    assert len(checks) == 4


def test_a_session_lasts_14_days(app, admin, clock):
    """From signing in, whatever it does meanwhile."""
    clock.now += timedelta(days=14, seconds=-1)
    assert admin.get("/api/session").status_code == 200
    clock.now += timedelta(seconds=2)
    assert admin.get("/api/session").json()["code"] == "signed_out"


def test_signing_out_ends_the_session_and_clears_the_cookie(app, admin):
    kept = dict(admin.cookies)
    res = admin.delete("/api/session")
    assert res.status_code == 204
    assert "Max-Age=0" in res.headers["set-cookie"]
    assert not dict(admin.cookies)
    replayed = TestClient(app, cookies=kept, headers={KEY_HEADER: admin.headers[KEY_HEADER]})
    assert replayed.get("/api/session").status_code == 401


def test_signing_in_ends_the_session_of_the_old_cookie_only_when_it_succeeds(app, admin):
    old = TestClient(app, cookies=dict(admin.cookies), headers={KEY_HEADER: admin.headers[KEY_HEADER]})
    assert attempt(admin).status_code == 401
    assert old.get("/api/session").status_code == 200
    sign_in(admin)
    assert old.get("/api/session").status_code == 401
    assert admin.get("/api/session").status_code == 200


def test_the_cookie_of_another_person_does_not_sign_them_out(app, admin):
    """Whoever holds a cookie of someone else, without its key, cannot end their session by signing in with it."""
    join(app, admin, "bob")
    signing_in = TestClient(app, cookies=dict(admin.cookies), headers=SCRIPT_HEADERS)
    assert attempt(signing_in, "bob", PHRASE).status_code == 200
    assert admin.get("/api/session").status_code == 200


def test_signing_in_ends_the_session_of_another_person_whose_cookie_and_key_the_browser_held(app, admin, member):
    """Both secrets are what signing out asks for: the session would stay open with nobody left to end it."""
    before = TestClient(app, cookies=dict(member.cookies), headers={KEY_HEADER: member.headers[KEY_HEADER]})
    assert attempt(member, ADMIN, WRONG).status_code == 401
    assert before.get("/api/session").status_code == 200
    sign_in(member)
    assert before.get("/api/session").status_code == 401
    assert admin.get("/api/session").status_code == 200


def test_changing_one_s_password_keeps_this_session_and_ends_the_others(app, admin, visitor):
    sign_in(visitor)
    refused = admin.put("/api/session/password", json={"current": "not it", "new": NEW})
    assert (refused.status_code, refused.json()) == (
        409,
        {"detail": "The current password is wrong.", "code": "wrong_password"},
    )
    assert admin.put("/api/session/password", json={"current": PHRASE, "new": NEW}).status_code == 204
    assert admin.get("/api/session").status_code == 200
    assert visitor.get("/api/session").status_code == 401
    assert attempt(visitor, password=PHRASE).status_code == 401
    sign_in(visitor, password=NEW)


@pytest.mark.parametrize(
    ("password", "said"),
    [
        ("x" * 11, "A password has 12 to 128 characters."),
        ("x" * 129, "A password has 12 to 128 characters."),
        ("ALICE-IN-WONDERLAND", "A password cannot be your name."),
    ],
)
def test_the_rules_of_a_password(admin, password, said):
    me = admin.get("/api/session").json()["person"]
    renamed = admin.patch(f"/api/people/{me['id']}", json={"version": me["version"], "name": "alice-in-wonderland"})
    assert renamed.status_code == 200, renamed.text
    res = admin.put("/api/session/password", json={"current": PHRASE, "new": password})
    assert (res.status_code, res.json()["detail"]) == (422, said)
    for fits in ("x" * 12, "x" * 128):
        assert admin.put("/api/session/password", json={"current": PHRASE, "new": fits}).status_code == 204
        assert admin.put("/api/session/password", json={"current": fits, "new": PHRASE}).status_code == 204


def test_a_password_typed_on_another_system_is_the_same_password(admin, visitor):
    """Vietnamese letters come composed from one keyboard and decomposed from another."""
    composed, decomposed = (unicodedata.normalize(form, "mật khẩu của tôi") for form in ("NFC", "NFD"))
    assert composed != decomposed
    assert admin.put("/api/session/password", json={"current": PHRASE, "new": composed}).status_code == 204
    sign_in(visitor, password=decomposed)


def test_a_hash_of_another_cost_is_made_anew_at_sign_in(app, visitor):
    old = hash_password(PHRASE, PasswordCost(log2_n=5))
    with app.state.db.transaction() as conn:
        conn.execute("UPDATE credentials SET password_hash = ?", (old,))
    sign_in(visitor)
    stored = app.state.db.query("SELECT password_hash FROM credentials")[0][0]
    assert stored.startswith(f"scrypt${CHEAP.log2_n}$8$1$")
    sign_in(visitor)


# ---------------- limits ----------------


def wrong_link(client):
    return client.post("/api/join", json={"secret": "invite-none", "name": "eve", "password": PHRASE})


def test_the_eleventh_attempt_in_a_minute_is_refused_unchecked(admin, visitor, checks):
    """One count for signing in, joining and changing one's password; a success does not count."""
    for _ in range(3):
        assert attempt(visitor, password=PHRASE).status_code == 200
    codes = [attempt(visitor).status_code for _ in range(5)]
    codes += [wrong_link(visitor).status_code for _ in range(4)]
    codes.append(admin.put("/api/session/password", json={"current": "wrong", "new": NEW}).status_code)
    assert codes == [401] * 5 + [409] * 5
    checks.clear()
    refusals = (
        attempt(visitor, password=PHRASE),
        wrong_link(visitor),
        admin.put("/api/session/password", json={"current": PHRASE, "new": NEW}),
    )
    for refused in refusals:
        assert (refused.status_code, refused.headers["retry-after"], refused.json()) == (
            429,
            "60",
            {
                "detail": "Too many attempts from this address: wait a minute, then try again.",
                "code": "too_many_attempts",
            },
        )
    assert checks == []
    assert admin.get("/api/session").status_code == 200  # whoever is signed in goes on


@pytest.fixture
def held(monkeypatch):
    """Password checks that wait until `release` is set; `started` counts them."""

    class Held:
        release = threading.Event()
        started = threading.Semaphore(0)
        count = 0

    real = account_service.verify_password

    def verify(password, stored):
        Held.count += 1
        Held.started.release()
        Held.release.wait(10)
        return real(password, stored)

    Held.release.clear()
    monkeypatch.setattr(account_service, "verify_password", verify)
    yield Held
    Held.release.set()


def test_a_burst_from_one_address_gets_two_checks_at_a_time(app, admin, held):
    """The third at once is told to come back, however often it tries, and a signed-in request is answered meanwhile.
    The attempts refused so checked no password and do not count: eight of the ten are left once the two are done."""
    with ThreadPoolExecutor(2) as threads:
        first = [threads.submit(attempt, TestClient(app, headers=SCRIPT_HEADERS)) for _ in range(2)]
        assert all(held.started.acquire(timeout=10) for _ in range(2))
        client = TestClient(app, headers=SCRIPT_HEADERS)
        burst = [attempt(client) for _ in range(MAX_FAILURES + 1)]
        assert admin.get("/api/tasks").status_code == 200
        held.release.set()
        assert [f.result().status_code for f in first] == [401, 401]
    assert {r.status_code for r in burst} == {503}
    assert burst[0].json() == {
        "detail": "Orylunex is checking other passwords: try again in a moment.",
        "code": "busy",
    }
    assert burst[0].headers["retry-after"] == "2"
    assert held.count == 2
    assert [attempt(client).status_code for _ in range(9)] == [401] * 8 + [429]


def test_the_process_checks_four_passwords_at_once_at_most():
    """From any addresses; a place given back is free again."""
    attempts = Attempts()
    for host in ("10.0.0.1", "10.0.0.1", "10.0.0.2", "10.0.0.3"):
        attempts.begin(host)
    with pytest.raises(BusyError):
        attempts.begin("10.0.0.4")
    attempts.end("10.0.0.2", forget=False)
    attempts.begin("10.0.0.4")
    assert MAX_IN_FLIGHT == 4


def test_an_address_starts_again_after_a_minute():
    now = [0.0]
    attempts = Attempts(clock=lambda: now[0])
    # One machine has a whole /64 of IPv6 addresses; an IPv4 one may come written as IPv6.
    for i in range(MAX_FAILURES):
        host = f"2001:db8::{i:x}"
        attempts.begin(host)
        attempts.end(host, forget=False)
    with pytest.raises(TooManyAttemptsError):
        attempts.begin("2001:db8::ffff")
    attempts.begin("2001:db8:0:1::1")
    attempts.end("2001:db8:0:1::1", forget=False)
    now[0] = 60.0
    attempts.begin("2001:db8::ffff")


def test_passwords_names_and_secrets_are_in_no_log_line(app, admin, visitor, caplog):
    caplog.set_level("DEBUG")
    link = admin.post("/api/people/links", json={"kind": "invite"}).json()
    secret = link["url_path"].split("#")[1]
    attempt(visitor, "mallory", "guessed password")
    visitor.post("/api/join", json={"secret": secret, "name": "carol", "password": PHRASE})
    assert caplog.records
    for hidden in ("mallory", "guessed password", secret, "carol", PHRASE, admin.headers[KEY_HEADER]):
        assert hidden not in caplog.text


def test_an_attempt_given_up_on_before_its_check_starts_gives_its_place_back():
    """A request cancelled while its check waits for a thread never runs the check, and must not keep its place
    until the server restarts."""
    checks = PasswordChecks()
    checks._pool = ThreadPoolExecutor(1)  # one thread: the second check waits for it
    request = SimpleNamespace(client=SimpleNamespace(host="10.0.0.9"), headers=Headers())
    release = threading.Event()

    async def run() -> None:
        first = asyncio.create_task(checks.run(request, lambda: release.wait(10)))
        second = asyncio.create_task(checks.run(request, lambda: True))
        await asyncio.sleep(0.05)  # both have their place; the second waits for the thread
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        release.set()
        await first

    try:
        asyncio.run(run())
        # Both places of the address are free again.
        checks._attempts.begin("10.0.0.9")
        checks._attempts.begin("10.0.0.9")
    finally:
        checks.close()


# ---------------- behind a proxy ----------------


@pytest.mark.parametrize(
    ("peer", "forwarded", "trusted", "counted"),
    [
        ("127.0.0.1", ["203.0.113.9"], None, "127.0.0.1"),  # no proxy trusted: no header believed
        ("10.0.0.5", ["203.0.113.9"], "127.0.0.1", "10.0.0.5"),  # not from the proxy: its header is the client's own
        ("127.0.0.1", ["6.6.6.6, 203.0.113.9"], "127.0.0.1", "203.0.113.9"),  # the client wrote what comes first
        (
            "127.0.0.1",
            ["6.6.6.6", "203.0.113.9"],
            "127.0.0.1",
            "203.0.113.9",
        ),  # in two headers: the last is the proxy's
        ("::ffff:127.0.0.1", [" 2001:db8::1 "], "127.0.0.1", "2001:db8::1"),
        ("127.0.0.1", [], "127.0.0.1", "127.0.0.1"),  # the proxy added none
        ("127.0.0.1", ["unknown"], "127.0.0.1", "127.0.0.1"),
        ("127.0.0.1", ["203.0.113.9, "], "127.0.0.1", "127.0.0.1"),  # nothing after the last comma: not an address
        ("127.0.0.1", ["203.0.113.9:5555"], "127.0.0.1", "127.0.0.1"),  # with a port: not an address either
        (None, ["203.0.113.9"], "127.0.0.1", "unknown"),
    ],
)
def test_attempts_count_for_the_address_the_trusted_proxy_adds_last(peer, forwarded, trusted, counted):
    from orylunex.core.limits import client_address

    assert client_address(peer, forwarded, trusted) == counted


def test_behind_a_trusted_proxy_one_client_past_its_attempts_leaves_the_others_signing_in(monkeypatch, tmp_path, clock):
    """Every request comes from the proxy: without trusting it, ten wrong passwords of anyone would refuse everyone."""
    monkeypatch.setenv("ORYLUNEX_TRUSTED_PROXY", "127.0.0.1")
    app = make_app(tmp_path / "o.db", clock=clock)

    def through_proxy(client_ip):
        return TestClient(app, headers={**SCRIPT_HEADERS, "X-Forwarded-For": client_ip}, client=("127.0.0.1", 50000))

    with through_proxy("203.0.113.9") as attacker:  # runs the app; the colleague's client shares it
        set_up(app)
        codes = [attempt(attacker).status_code for _ in range(MAX_FAILURES + 1)]
        assert codes[-1] == 429
        assert attempt(through_proxy("198.51.100.7"), password=PHRASE).status_code == 200


def test_a_client_that_is_not_the_trusted_proxy_cannot_choose_its_address(monkeypatch, tmp_path, clock):
    """A header of its own, new at every attempt, from a client the proxy does not stand for: counted for its peer."""
    monkeypatch.setenv("ORYLUNEX_TRUSTED_PROXY", "127.0.0.1")
    app = make_app(tmp_path / "o.db", clock=clock)
    with TestClient(app, headers=SCRIPT_HEADERS, client=("10.0.0.5", 50000)) as client:
        set_up(app)
        wrong = {"name": ADMIN, "password": WRONG}
        codes = [
            client.post("/api/session", json=wrong, headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code
            for i in range(MAX_FAILURES + 1)
        ]
        assert codes[-1] == 429


def test_the_trusted_proxy_is_one_ip_address(monkeypatch):
    from orylunex import config

    monkeypatch.setenv("ORYLUNEX_TRUSTED_PROXY", " ::1 ")
    assert config.trusted_proxy() == "::1"
    monkeypatch.setenv("ORYLUNEX_TRUSTED_PROXY", "proxy.local")
    with pytest.raises(ValueError, match="ORYLUNEX_TRUSTED_PROXY"):
        config.trusted_proxy()


def test_every_loopback_address_counts_as_one():
    """On Linux a local program chooses among 127.0.0.0/8: each must not have attempts of its own."""
    attempts = Attempts()
    addresses = ["127.0.0.1", "127.0.0.2", "127.9.9.9", "::1", "::ffff:127.0.0.3"]
    for i in range(MAX_FAILURES):
        attempts.begin(addresses[i % len(addresses)])
        attempts.end(addresses[i % len(addresses)], forget=False)
    for address in addresses:
        with pytest.raises(TooManyAttemptsError):
            attempts.begin(address)
    attempts.begin("192.168.1.2")
