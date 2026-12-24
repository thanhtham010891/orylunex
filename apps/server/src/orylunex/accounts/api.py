"""HTTP routes of accounts: signing in and out, a person's own password, joining by a link, and the people an admin
manages. No password, secret or name is ever logged."""

import asyncio
import contextvars
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, StrictBool, StrictStr

from orylunex.accounts.gate import KEY_HEADER, admin_only, session_of
from orylunex.accounts.models import SESSION_LASTS, Link, LinkKind, SignedIn
from orylunex.accounts.service import AccountService
from orylunex.actors.models import Access, Actor
from orylunex.core.http import (
    Guard,
    Id,
    PathId,
    ResponseModel,
    StrictBody,
    VersionedBody,
    allow_query,
)
from orylunex.core.limits import MAX_IN_FLIGHT, Attempts, client_address

T = TypeVar("T")

# What a body may carry at most: far over the rules of a name and of a password, which the service checks and says.
MAX_FIELD = 1000
Text = Annotated[StrictStr, Field(max_length=MAX_FIELD)]


class SignInBody(StrictBody):
    name: Text
    password: Text


class PasswordChange(StrictBody):
    current: Text
    new: Text


class LinkCreate(StrictBody):
    kind: LinkKind
    person_id: Annotated[Id | None, Field(description="reset: whose password; invite: left out")] = None


class LinkCheck(StrictBody):
    secret: Text


class JoinBody(StrictBody):
    """`name` is for an invite link; a reset link keeps its person's."""

    secret: Text
    name: Text | None = None
    password: Text


class PersonUpdate(VersionedBody):
    """`version`: the version of the person the change was asked on: 409 `version_conflict`, with the person as they
    are now, if they changed since."""

    _non_nullable = ("name", "access", "disabled")

    name: Text | None = None
    access: Access | None = None
    disabled: StrictBool | None = None


class PersonOut(ResponseModel):
    id: int
    name: str
    access: Access
    version: int


class ManagedPersonOut(PersonOut):
    disabled: bool


class SessionOut(ResponseModel):
    person: PersonOut
    expires_at: str


class SignedInOut(SessionOut):
    """`key`: the sign-in key, given this once: every request sends it as `X-Orylunex-Key`, with the cookie."""

    key: str


class LinkedPersonOut(ResponseModel):
    id: int
    name: str


class LinkOut(ResponseModel):
    """An open link. `person`: whose password a reset link sets; null for an invite."""

    id: int
    kind: LinkKind
    person: LinkedPersonOut | None
    created_at: str
    expires_at: str


class NewLinkOut(LinkOut):
    """`url_path`: the link without this server's address, its secret after `#`: given this once."""

    url_path: str


def _person(person: Actor) -> dict[str, Any]:
    return {"id": person.id, "name": person.name, "access": person.access, "version": person.version}


def person_out(person: Actor) -> dict[str, Any]:
    return {**_person(person), "disabled": person.disabled_at is not None}


def _link(link: Link) -> dict[str, Any]:
    return {
        "id": link.id,
        "kind": link.kind,
        "person": {"id": link.person[0], "name": link.person[1]} if link.person else None,
        "created_at": link.created_at.isoformat(),
        "expires_at": link.expires_at.isoformat(),
    }


class PasswordChecks:
    """Runs what checks or hashes a password on threads of its own, so that no other request waits for one, within the
    limits of `Attempts`: 429 past ten attempts a minute from an address, 503 while too many run."""

    def __init__(self, trusted_proxy: str | None = None) -> None:
        self._attempts = Attempts()
        self._trusted_proxy = trusted_proxy
        self._pool: ThreadPoolExecutor | None = None

    async def run(self, request: Request, work: Callable[[], T], *, counts_when_done: bool = True) -> T:
        """`counts_when_done`: whether an attempt that succeeds counts toward the ten."""
        peer = request.client.host if request.client else None
        address = client_address(peer, request.headers.getlist("x-forwarded-for"), self._trusted_proxy)
        self._attempts.begin(address)

        def attempt() -> T:
            """Gives its place back itself: a request given up on still holds the memory of its check."""
            succeeded = False
            try:
                result = work()
                succeeded = True
                return result
            finally:
                self._attempts.end(address, forget=succeeded and not counts_when_done)

        def given_up(future: Future[T]) -> None:
            """A request given up on before its check started cancels the check, which then never runs `attempt`: its
            place is given back here instead."""
            if future.cancelled():
                self._attempts.end(address, forget=False)

        if self._pool is None:
            self._pool = ThreadPoolExecutor(MAX_IN_FLIGHT, thread_name_prefix="orylunex-password")
        # With a copy of the context, as FastAPI's own threads have: the statements are counted (core/db.py).
        future = self._pool.submit(contextvars.copy_context().run, attempt)
        future.add_done_callback(given_up)
        return await asyncio.wrap_future(future)

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown()
            self._pool = None


def router(accounts: AccountService, guarded: Guard, checks: PasswordChecks, secure_cookies: bool) -> APIRouter:
    api = APIRouter(prefix="/api")
    cookie = accounts.cookie_name()

    def held(request: Request) -> tuple[str, str]:
        """The cookie and the key of the session the browser had, which the new one replaces."""
        return request.cookies.get(cookie, ""), request.headers.get(KEY_HEADER, "")

    def sign_in_with(response: Response, signed_in: SignedIn) -> dict[str, Any]:
        response.set_cookie(
            cookie,
            signed_in.token,
            max_age=int(SESSION_LASTS.total_seconds()),
            path="/",
            httponly=True,
            samesite="strict",
            secure=secure_cookies,
        )
        return {
            "key": signed_in.key,
            "person": _person(signed_in.person),
            "expires_at": signed_in.expires_at.isoformat(),
        }

    @api.get("/session", response_model=SessionOut, dependencies=allow_query())
    def current_session(request: Request) -> dict[str, Any]:
        """Who is signed in. Without a session, 401 `signed_out`, or `setup_required` while no person has a password."""
        session = session_of(request)
        return {"person": _person(session.person), "expires_at": session.expires_at.isoformat()}

    @api.post("/session", response_model=SignedInOut, dependencies=allow_query())
    async def sign_in(body: SignInBody, request: Request, response: Response) -> dict[str, Any]:
        """Sign in: sets the cookie, and gives the sign-in key. The session the
        browser held ends: with its cookie and its key, whoever's it was; with the cookie alone, only the same person's.
        401 `sign_in_failed`, the same for a wrong password, an unknown name, an agent's and a disabled person's."""

        def run() -> SignedIn:
            return accounts.sign_in(body.name, body.password, held(request))

        return sign_in_with(response, await checks.run(request, lambda: guarded(run), counts_when_done=False))

    @api.delete("/session", status_code=204, dependencies=allow_query())
    def sign_out(request: Request) -> Response:
        """End this session and clear its cookie."""
        guarded(lambda: accounts.sign_out(session_of(request)))
        response = Response(status_code=204)
        response.delete_cookie(cookie, path="/", httponly=True, samesite="strict", secure=secure_cookies)
        return response

    @api.put("/session/password", status_code=204, dependencies=allow_query())
    async def change_password(body: PasswordChange, request: Request) -> Response:
        """Change one's own password: one's other sessions end, this one stays. 409 `wrong_password` when `current` is
        not the current one."""
        session = session_of(request)
        await checks.run(request, lambda: guarded(lambda: accounts.change_password(session, body.current, body.new)))
        return Response(status_code=204)

    @api.post("/join", response_model=SignedInOut, dependencies=allow_query())
    async def join(body: JoinBody, request: Request, response: Response) -> dict[str, Any]:
        """Open an invite link (a new member, with this name and password) or a reset link (a new password for its
        person, whose sessions end), and sign in; the session the browser held ends as at sign-in. 409 `link_gone`
        when the link no longer works, whatever the reason, before anything else is checked; 409 `actor_name_taken`."""
        signed_in = await checks.run(
            request, lambda: guarded(lambda: accounts.join(body.secret, body.name, body.password, held(request)))
        )
        return sign_in_with(response, signed_in)

    @api.post("/join/check", status_code=204, dependencies=allow_query())
    def check_link(body: LinkCheck) -> Response:
        """Whether a link still works, so that its page says so before anything is typed: 409 `link_gone` when not,
        whatever the reason. A secret is far too long to guess, so this checks no password and is not rationed."""
        guarded(lambda: accounts.check_link(body.secret))
        return Response(status_code=204)

    admin = [Depends(admin_only), *allow_query()]

    @api.get("/people/links", response_model=list[LinkOut], dependencies=admin)
    def open_links() -> list[dict[str, Any]]:
        """The invite and reset links that still work, the newest first, without their secrets."""
        return guarded(lambda: [_link(link) for link in accounts.open_links()])

    @api.post("/people/links", status_code=201, response_model=NewLinkOut, dependencies=admin)
    def make_link(body: LinkCreate, request: Request) -> dict[str, Any]:
        """Make a link, used once: an invite, valid 7 days, or a reset link for a member who forgot their password,
        valid 24 hours."""

        def run() -> dict[str, Any]:
            link, secret = accounts.make_link(session_of(request).person, body.kind, body.person_id)
            return {**_link(link), "url_path": f"/join#{secret}"}

        return guarded(run)

    @api.delete("/people/links/{link_id}", status_code=204, dependencies=admin)
    def withdraw_link(link_id: PathId) -> Response:
        guarded(lambda: accounts.withdraw_link(link_id))
        return Response(status_code=204)

    @api.patch("/people/{person_id}", response_model=ManagedPersonOut, dependencies=admin)
    def update_person(person_id: PathId, body: PersonUpdate) -> dict[str, Any]:
        """Rename a person, make them an admin or a member, disable or enable them. 409 `last_admin` when no active
        admin would be left, `actor_name_taken` when the name is an actor's already."""
        return guarded(
            lambda: person_out(
                accounts.update_person(
                    person_id, body.version, name=body.name, access=body.access, disabled=body.disabled
                )
            )
        )

    return api
