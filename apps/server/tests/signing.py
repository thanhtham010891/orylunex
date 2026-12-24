"""Signing in, for the tests that serve the app: the admin is set up on its database, then signs in as a browser does.
No setting turns sign-in off; only what a password check costs is lowered, through `create_app`."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from orylunex.accounts.models import PasswordCost
from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.repository import ActorRepository
from orylunex.app import create_app
from orylunex.core.clock import utcnow
from orylunex.core.db import Database

CHEAP = PasswordCost(log2_n=4)
ADMIN = "Me"  # the name of the person a new database has
PHRASE = "correct horse battery"
KEY_HEADER = "X-Orylunex-Key"
# What a script sends so that the server serves its writes without an Origin (core/http.py, SameOrigin).
SCRIPT_HEADERS = {"X-Requested-With": "test"}


def make_app(*args: Any, **kwargs: Any) -> FastAPI:
    """The app, whose password checks cost nearly nothing."""
    return create_app(*args, password_cost=CHEAP, **kwargs)


def accounts_of(db: Database, clock: Any = utcnow) -> AccountService:
    return AccountService(AccountRepository(db), ActorRepository(db), clock=clock, cost=CHEAP)


def set_up(app: FastAPI, name: str = ADMIN) -> None:
    accounts = accounts_of(app.state.db)
    if not accounts.is_set_up():
        accounts.setup(name, PHRASE)


def sign_in(client: TestClient, name: str = ADMIN, password: str = PHRASE) -> dict[str, Any]:
    """Signs the client in: it keeps the cookie, and sends the key from now on."""
    answer = client.post("/api/session", json={"name": name, "password": password})
    assert answer.status_code == 200, answer.text
    signed: dict[str, Any] = answer.json()
    client.headers[KEY_HEADER] = signed["key"]
    return signed


@contextmanager
def signed_in(app: FastAPI, **options: Any) -> Iterator[TestClient]:
    """The app served to the admin, signed in; `options` are TestClient's."""
    with TestClient(app, **options) as client:
        set_up(app)
        sign_in(client)
        yield client


def session_headers(app: FastAPI) -> list[tuple[bytes, bytes]]:
    """What a request of the signed-in admin carries, for a test that speaks ASGI itself."""
    set_up(app)
    client = TestClient(app)
    sign_in(client)
    cookies = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
    return [(b"cookie", cookies.encode()), (KEY_HEADER.lower().encode(), client.headers[KEY_HEADER].encode())]


def join(app: FastAPI, admin: TestClient, name: str, **options: Any) -> TestClient:
    """A client signed in as a new member, who opened an invite link of the admin."""
    link = admin.post("/api/people/links", json={"kind": "invite"}).json()
    client = TestClient(app, headers=SCRIPT_HEADERS, **options)
    secret = link["url_path"].split("#")[1]
    answer = client.post("/api/join", json={"secret": secret, "name": name, "password": PHRASE})
    assert answer.status_code == 200, answer.text
    client.headers[KEY_HEADER] = answer.json()["key"]
    return client
