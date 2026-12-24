"""The gate of the web app: one ASGI middleware decides, before any route runs, whether a request has a session.
A new route is protected without anyone remembering to; those that need no session are a short list."""

import sqlite3
from collections.abc import Callable, Iterable

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
from starlette.routing import compile_path
from starlette.types import ASGIApp, Receive, Scope, Send

from orylunex.accounts.models import Session
from orylunex.accounts.service import AccountService, AdminOnlyError
from orylunex.actors.models import Access, actor_ref
from orylunex.core.acting import acting
from orylunex.core.busy import is_busy
from orylunex.core.errors import BusyError, UnauthorizedError
from orylunex.core.http import refused

KEY_HEADER = "x-orylunex-key"


class SignedOutError(UnauthorizedError):
    code = "signed_out"

    def __init__(self) -> None:
        super().__init__("Sign in to go on")


class SetupRequiredError(UnauthorizedError):
    code = "setup_required"

    def __init__(self) -> None:
        super().__init__("Orylunex has no admin yet: run orylunex account setup on the machine where it runs")


# What needs no session besides the pages of the web UI, which app.py gives: (method, path). `GET /api/session` is not
# here: without a session it answers what the gate does, and nothing else.
OPEN_ROUTES = (
    ("POST", "/api/session"),
    ("POST", "/api/join"),
    ("POST", "/api/join/check"),
    ("GET", "/assets/{path:path}"),
    ("HEAD", "/assets/{path:path}"),
)


class SessionGate:
    """Refuses with 401 every request without both the cookie and the sign-in key of an open session, but those of the
    open routes: `setup_required` while no person has a password, else `signed_out`. A request with them runs as its
    person (core/acting.py), who is in `request.state.session`. It decides by the headers: `read_session_again` is for
    once the body is there."""

    def __init__(self, app: ASGIApp, accounts: AccountService, pages: Iterable[str], not_found: Callable[[], Response]):
        """`pages`: the paths of the web UI's HTML shell, open to GET. `not_found`: the shell for an address typed
        wrong, which says so. It holds no data."""
        self.not_found = not_found
        self.app = app
        self.accounts = accounts
        self.cookie = accounts.cookie_name()
        self.open = [(method, compile_path(path)[0]) for method, path in (*OPEN_ROUTES, *(("GET", p) for p in pages))]

    def is_open(self, method: str, path: str) -> bool:
        return any(method == allowed and pattern.match(path) for allowed, pattern in self.open)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # Orylunex has no WebSocket
            await send({"type": "websocket.close", "code": 1008})
            return
        if self.is_open(scope["method"], scope["path"]):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        token, key = request.cookies.get(self.cookie, ""), request.headers.get(KEY_HEADER, "")
        try:
            session = await run_in_threadpool(self._session, token, key)
        except UnauthorizedError as exc:
            await (self.not_found() if _typed_by_a_person(request) else refused(exc))(scope, receive, send)
            return
        except sqlite3.OperationalError as exc:
            if not is_busy(exc):
                raise
            await refused(BusyError())(scope, receive, send)
            return
        scope.setdefault("state", {}).update(session=session, session_now=lambda: self._session(token, key))
        with acting(actor_ref(session.person)):
            await self.app(scope, receive, send)

    def _session(self, token: str, key: str) -> Session:
        session = self.accounts.session(token, key) if token and key else None
        if session is None:
            raise SignedOutError if self.accounts.is_set_up() else SetupRequiredError
        return session


def _typed_by_a_person(request: Request) -> bool:
    """Whether a browser opens an address as a page, one that is not the API's."""
    api = request.url.path == "/api" or request.url.path.startswith("/api/")
    return request.method == "GET" and not api and "text/html" in request.headers.get("accept", "")


def still_signed_in(accounts: AccountService, request: Request) -> bool:
    """Whether the session of a request that is still being answered was not ended meanwhile."""
    token, key = request.cookies.get(accounts.cookie_name(), ""), request.headers.get(KEY_HEADER, "")
    return accounts.session(token, key) is not None


def session_of(request: Request) -> Session:
    """The session the gate found for this request."""
    session: Session = request.state.session
    return session


def read_session_again(request: Request) -> None:
    """A dependency of every route, which FastAPI runs once it has the body: a client may send that long after the
    headers the gate judged, and its person may be disabled or no longer an admin by then. A read has no body."""
    session_now = getattr(request.state, "session_now", None)  # none on the open routes
    if session_now is not None and request.method not in ("GET", "HEAD"):
        request.state.session = session_now()


def admin_only(request: Request) -> None:
    """A dependency of the routes only an admin may use. It runs after `read_session_again`."""
    if session_of(request).person.access != Access.ADMIN:
        raise AdminOnlyError
