"""The HTTP transport of `orylunex mcp`: MCP over Streamable HTTP, one
process for many agents, each request authenticated with the agent's id and token.

The SDK checks the body size and the Host only inside its session manager, after any middleware: so the checks run
here as an outer chain, in the order of the spec: body size (413), Host (421) and Origin (403), the agent (401, or 429
while an address fails too often), then MCP."""

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import anyio
import anyio.to_thread
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from mcp.server.transport_security import (
    DEFAULT_MAX_REQUEST_BODY_SIZE,
    RequestBodyLimitMiddleware,
    TransportSecuritySettings,
)
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from orylunex.actors.service import NotAllowedError
from orylunex.assistant.agent_routes import BAD_REQUEST, UNAUTHORIZED, UNAVAILABLE, agent_routes
from orylunex.assistant.errors import UpgradedError
from orylunex.assistant.gateway import AgentGateway, AgentSession, Credentials
from orylunex.assistant.presence import PresenceNotes
from orylunex.assistant.server import OrylunexServer, current_session
from orylunex.assistant.watch import Watch
from orylunex.core.clock import Clock, utcnow
from orylunex.core.limits import FailureLimit
from orylunex.core.middleware import host_name

if TYPE_CHECKING:
    from socket import socket

    import uvicorn

log = logging.getLogger("orylunex.assistant")

AGENT_HEADER = "x-orylunex-agent"
TASK_HEADER = "x-orylunex-task"


class HostOrigin:
    """The Host must be one of `allowed_hosts`, compared as the web app does (core.http.SameOrigin): 421 otherwise. A
    request from a page of a site (any `Origin`) is refused with 403: no browser talks to this server."""

    def __init__(self, app: ASGIApp, allowed_hosts: frozenset[str]):
        self.app = app
        self.allowed_hosts = allowed_hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if host_name(headers.get("host", "")) not in self.allowed_hosts:
            await Response("Misdirected request", status_code=421)(scope, receive, send)
        elif "origin" in headers:
            await Response("Forbidden", status_code=403)(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def credentials_of(headers: Headers) -> Credentials | None:
    agent = headers.get(AGENT_HEADER, "").strip()
    scheme, _, token = headers.get("authorization", "").partition(" ")
    if not agent or scheme.lower() != "bearer" or not token.strip():
        return None
    return Credentials(agent, token.strip())


class WrongTaskError(ValueError):
    """The header X-Orylunex-Task is not one task id."""


def scope_of(headers: Headers) -> int | None:
    """The one task the session works on; None without the header."""
    given = headers.getlist(TASK_HEADER)
    if not given:
        return None
    if len(given) > 1 or not re.fullmatch(r"[1-9][0-9]{0,14}", given[0]):
        raise WrongTaskError
    return int(given[0])


class Authenticate:
    """Every request names its agent (X-Orylunex-Agent) and carries its token (Authorization: Bearer). A missing
    header, an unknown id, a wrong token, a disabled agent: one and the same 401, or 429 while the address is over
    its limit of failures. A request with valid credentials is always served. The credentials are checked first, in a
    line of their own: only an agent waits for the place of the tool calls, so wrong tokens sent in a loop delay none.
    The agent's session, with its memberships read now, goes to the MCP handlers through `current_session`."""

    def __init__(
        self,
        app: ASGIApp,
        gateway: AgentGateway,
        limiter: anyio.CapacityLimiter,
        failures: FailureLimit,
        presence: PresenceNotes | None = None,
    ):
        self.app = app
        self.gateway = gateway
        self.limiter = limiter
        self.checks = anyio.CapacityLimiter(1)  # one connection checks tokens (ConnectionPolicy.checking)
        self.failures = failures
        self.presence = presence

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        address = (scope.get("client") or ("unknown", 0))[0]
        credentials = credentials_of(Headers(scope=scope))
        try:
            session = None if credentials is None else await self._session(credentials)
        except Exception as exc:  # not the caller's fault: neither a 401 nor a failure of its address
            log.warning("an agent could not be served: %s", type(exc).__name__)
            await JSONResponse(UNAVAILABLE, status_code=503, headers={"Retry-After": "5"})(scope, receive, send)
            return
        if session is None:
            refused = 429 if self.failures.over(address) else 401
            self.failures.failed(address)
            await JSONResponse(UNAUTHORIZED, status_code=refused)(scope, receive, send)
            return
        try:  # after the credentials: only an agent learns what is wrong. Never taken for a request without the header
            asked = scope_of(Headers(scope=scope))
            if not session.of_a_runner:  # the token of a session says its task itself
                session.scope = asked
        except WrongTaskError:
            await JSONResponse(BAD_REQUEST, status_code=400)(scope, receive, send)
            return
        token = current_session.set(session)
        try:
            await self.app(scope, receive, send)
        finally:
            current_session.reset(token)
        if self.presence is not None:  # the answer is sent: when it last called anything, and a tool
            presence, served = self.presence, session
            await anyio.to_thread.run_sync(
                lambda: presence.safe_note(served, tool=served.tool_called), limiter=self.limiter
            )

    async def _session(self, credentials: Credentials) -> AgentSession | None:
        """The agent's session; None if its credentials are refused. Anything else (the database locked, unreadable)
        is raised. A file upgraded meanwhile is opened again once: the gateway has forgotten it."""
        try:
            await anyio.to_thread.run_sync(self.gateway.check, credentials, limiter=self.checks)
            try:
                return await self._open(credentials)
            except UpgradedError:
                return await self._open(credentials)
        except NotAllowedError:  # which of the reasons: the people's to see in Orylunex, never the caller's
            log.info("an agent was refused")
            return None

    async def _open(self, credentials: Credentials) -> AgentSession:
        return await anyio.to_thread.run_sync(self.gateway.session, credentials, limiter=self.limiter)


def build_app(
    gateway: AgentGateway, allowed_hosts: frozenset[str], clock: Clock = utcnow, watch: Watch | None = None
) -> ASGIApp:
    """The ASGI app of `orylunex mcp --transport http`: its MCP endpoint at /mcp, and what a runner asks under
    /agent (assistant/agent_routes.py). `watch`: its streams of events, for whoever stops the server to end."""
    limiter = anyio.CapacityLimiter(1)  # tool calls and the sessions they need, one at a time in the process
    presence = PresenceNotes(clock)
    watching = watch or Watch(gateway)

    async def resolve() -> AgentSession:
        return current_session.get()

    manager = StreamableHTTPSessionManager(
        app=OrylunexServer(resolve, limiter),
        stateless=True,
        json_response=True,
        # Off: the SDK matches Host headers exactly and case-sensitively; HostOrigin is the check.
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with manager.run(), anyio.create_task_group() as tasks:
            tasks.start_soon(watching.run)
            yield
            watching.end_all()
            tasks.cancel_scope.cancel()

    routes = [Route("/mcp", StreamableHTTPASGIApp(manager)), *agent_routes(limiter, presence, watching)]
    inner = Starlette(routes=routes, lifespan=lifespan)
    authenticated = Authenticate(inner, gateway, limiter, FailureLimit(), presence)
    checked = HostOrigin(authenticated, allowed_hosts)
    return RequestBodyLimitMiddleware(checked, DEFAULT_MAX_REQUEST_BODY_SIZE)


def server_config(
    gateway: AgentGateway,
    host: str,
    port: int,
    allowed_hosts: frozenset[str],
    full_tracebacks: bool = False,
    watch: Watch | None = None,
) -> "uvicorn.Config":
    """How uvicorn serves the app. The log leaves out query strings and the messages of errors (unless
    `full_tracebacks`), and never shows headers (core.logs.log_config).
    `proxy_headers` off: else uvicorn takes the peer's address from `X-Forwarded-For` when the connection comes from
    this machine, and a caller would choose the address its failures are counted against."""
    from orylunex.core.logs import log_config
    from orylunex.core.serving import config_of

    return config_of(
        build_app(gateway, allowed_hosts, watch=watch),
        host=host,
        port=port,
        log_config=log_config(full_tracebacks),
        # As the web app's: a proxy keeps its connections longer than uvicorn's 5 seconds, and would send a request on
        # one just closed.
        timeout_keep_alive=75,
        proxy_headers=False,
    )


def serve_http(
    gateway: AgentGateway, host: str, port: int, allowed_hosts: frozenset[str], full_tracebacks: bool = False
) -> None:
    """Serve until stopped."""
    import uvicorn

    watch = Watch(gateway)

    class Server(uvicorn.Server):
        async def shutdown(self, sockets: "list[socket] | None" = None) -> None:
            """uvicorn waits for the open connections before it ends the app: the streams would keep it for ever."""
            watch.end_all()
            await super().shutdown(sockets)

    Server(server_config(gateway, host, port, allowed_hosts, full_tracebacks, watch)).run()
