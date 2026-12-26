"""The middleware of the web app: which hosts and sites it answers, how large a body it reads, the headers and the
compression of its answers, and the log of the slow requests. app.py puts them in order."""

import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import suppress
from time import perf_counter_ns as time_ns
from typing import Any

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from orylunex.core.sqlfuncs import count_queries

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
DEFAULT_PORTS = {"http": "80", "https": "443"}


def host_name(authority: str) -> str:
    """The name in a Host header or an origin's authority: lowercase, without the port and a final dot."""
    value = authority.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        name = value[1:end] if end > 0 else value
    else:
        name = value.rsplit(":", 1)[0] if value.count(":") == 1 else value
    return name.rstrip(".")


def _authority(value: str, scheme: str) -> str:
    """`value` (name and port), lowercase, without the scheme's default port."""
    value = value.strip().lower()
    default = DEFAULT_PORTS.get(scheme)
    return value.removesuffix(f":{default}") if default else value


# A header that a page of another site cannot send without the browser asking this server first (a CORS preflight it
# never answers). Scripts and the web UI send it.
SCRIPT_HEADER = "x-requested-with"


def _asked_first(headers: Headers) -> bool:
    """Whether the request carries a header that another site's page cannot send without asking first: the JSON type,
    or SCRIPT_HEADER."""
    content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    return content_type == "application/json" or SCRIPT_HEADER in headers


def _cross_site(headers: Headers, host: str, scheme: str) -> bool:
    """Whether a page of another site may have sent the request: its Origin is not this server (a `null` origin is a
    sandboxed frame or a file), or, without an Origin, the browser says so. A request with neither header (the command
    line, scripts, an old browser) must carry a header that another site's page cannot send without asking first."""
    origin = headers.get("origin")
    if origin is None:
        fetch_site = headers.get("sec-fetch-site")
        if fetch_site is None:
            return not _asked_first(headers)
        return fetch_site in ("cross-site", "same-site")
    origin_scheme, sep, rest = origin.partition("://")
    if not sep:
        return True
    return _authority(rest.split("/", 1)[0], origin_scheme.lower()) != _authority(host, scheme)


class SameOrigin:
    """ASGI middleware against other sites' pages, before the session is looked at. A request for another host name is
    refused with 400: a name rebound to this machine's address (DNS rebinding) reads nothing. A write (POST, PUT, PATCH,
    DELETE) that another site's page may have sent is refused with 403: a form or a fetch from it (CSRF) changes
    nothing."""

    def __init__(self, app: ASGIApp, allowed_hosts: frozenset[str]):
        self.app = app
        self.allowed_hosts = allowed_hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if host_name(host) not in self.allowed_hosts:
            refusal = JSONResponse(
                {
                    "detail": "This server does not answer to that host name. ORYLUNEX_ALLOWED_HOSTS adds one, or"
                    " allowed_hosts in config.toml",
                    "code": "unknown_host",
                },
                status_code=400,
            )
        elif scope["method"] in UNSAFE_METHODS and _cross_site(headers, host, scope.get("scheme", "http")):
            refusal = JSONResponse(
                {"detail": "Changes cannot be sent from another site's page", "code": "cross_site"}, status_code=403
            )
        else:
            await self.app(scope, receive, send)
            return
        await refusal(scope, receive, send)


# The largest body the web UI sends is far smaller (a description of 50,000 characters is at most 600 KB of JSON, every
# character escaped); without
# a limit, a 50 MB body held about 770 MB of memory for half a minute while it was parsed.
MAX_BODY_BYTES = 1024 * 1024
TOO_LARGE = "The request body is too large"


class _BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=413, detail=TOO_LARGE)


class BodyLimit:
    """ASGI middleware: refuses a request body over `max_bytes` with 413 before it is parsed; on the paths that match
    `upload_path`, over `upload_max_bytes`. A Content-Length over the limit is refused at once. The bytes received are
    counted as they arrive too, whatever the request says of its length: a body sent in chunks may come with a smaller
    Content-Length, which the server ignores."""

    def __init__(self, app: ASGIApp, max_bytes: int, upload_path: re.Pattern[str], upload_max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes
        self.upload_path = upload_path
        self.upload_max_bytes = upload_max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.upload_max_bytes if self.upload_path.fullmatch(scope["path"]) else self.max_bytes
        length = Headers(scope=scope).get("content-length")
        if length is not None and (not length.isdigit() or int(length) > limit):
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
            return
        received = 0

        async def counted() -> Any:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise _BodyTooLarge
            return message

        await self.app(scope, counted, send)


# On every answer: no browser guesses a type other than the one sent, no address of this server is sent to another
# site, and no other site can load an answer of this one (an image, a script) into its own page.
SAFE_HEADERS = [
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-resource-policy", b"same-origin"),
]
# Only when people reach the server over HTTPS: for a year, their browser then opens this host name over nothing else.
# Without includeSubDomains: the other names of the domain are not this server's to decide for.
HTTPS_ONLY = (b"strict-transport-security", b"max-age=31536000")
_SAFE_NAMES = {name for name, _ in [*SAFE_HEADERS, HTTPS_ONLY]}
NO_FRAMES = b"frame-ancestors 'none'"


class SecurityHeaders:
    """ASGI middleware: SAFE_HEADERS on every answer (HTTPS_ONLY too with `https`), and no page of this server can be
    shown in a frame of another page, so a page of another site cannot lay it under its own buttons (clickjacking). A
    Content-Security-Policy that is already set (the page's, an attachment's) keeps its directives. API answers that
    set no caching rule of their own are not stored, so task text does not stay in the disk cache of a shared
    machine."""

    def __init__(self, app: ASGIApp, https: bool = False):
        self.app = app
        self.safe_headers = [*SAFE_HEADERS, HTTPS_ONLY] if https else SAFE_HEADERS

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        is_api = scope["path"].startswith("/api/")

        async def send_framed(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != b"content-security-policy" and k.lower() not in _SAFE_NAMES
                ]
                policies = [v for k, v in message.get("headers", []) if k.lower() == b"content-security-policy"]
                policy = b"; ".join([*policies, NO_FRAMES])
                if is_api and not any(k.lower() == b"cache-control" for k, _ in headers):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": [*headers, *self.safe_headers, (b"content-security-policy", policy)]}
            await send(message)

        await self.app(scope, receive, send_framed)


# Smaller answers gain little. Level 5 takes about half the time of level 9 for nearly the same size: measured at
# 0.2 ms for a page of 50 tasks and 11 ms for the largest bundle.
COMPRESS_FROM_BYTES = 1000
COMPRESS_LEVEL = 5


class Compression:
    """ASGI middleware: compresses answers with gzip for the clients that accept it. Paths that match `skip` are sent as
    they are."""

    def __init__(self, app: ASGIApp, skip: re.Pattern[str]):
        self.plain = app
        self.gzip = GZipMiddleware(app, minimum_size=COMPRESS_FROM_BYTES, compresslevel=COMPRESS_LEVEL)
        self.skip = skip

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        skipped = scope["type"] != "http" or self.skip.fullmatch(scope["path"])
        await (self.plain if skipped else self.gzip)(scope, receive, send)


slow_log = logging.getLogger("orylunex.slow")


class NewestEvent:
    """ASGI middleware: the answer to a write that was done has `X-Orylunex-Event`, the id of the newest event since.
    A page that loads again what it shows after its own change has then seen the events up to that one, and need not
    load it once more when the server rings for them."""

    def __init__(self, app: Any, newest: Callable[[], int]):
        self.app = app
        self.newest = newest

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return

        async def send_with_it(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start" and message["status"] < 300:
                with suppress(sqlite3.OperationalError):  # busy: the page only loads once more
                    newest = await run_in_threadpool(self.newest)
                    MutableHeaders(scope=message)["X-Orylunex-Event"] = str(newest)
            await send(message)

        await self.app(scope, receive, send_with_it)


class SlowRequestLog:
    """ASGI middleware: logs a request that took at least `threshold_ms`, with its route, status, duration and
    what it asked of SQLite; not a stream of events, which stays open. It logs the path template only, `<unmatched>`
    when no route matched: no path the client wrote, no query string, no body, so no user content."""

    def __init__(self, app: Any, threshold_ms: int):
        self.app = app
        self.threshold_ms = threshold_ms

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status, stream = 0, False

        async def send_and_note(message: dict[str, Any]) -> None:
            nonlocal status, stream
            if message["type"] == "http.response.start":
                status = message["status"]
                kind = Headers(raw=message.get("headers", [])).get("content-type", "")
                stream = kind.startswith("text/event-stream")
            await send(message)

        start = time_ns()
        with count_queries() as count:
            try:
                await self.app(scope, receive, send_and_note)
            finally:
                ms = (time_ns() - start) / 1_000_000
                if ms >= self.threshold_ms and not stream:
                    route = scope.get("route")
                    path = getattr(route, "path", None) or "<unmatched>"
                    slow_log.warning(
                        "%s %s %s in %.0f ms: %d statements, %d rows",
                        scope["method"],
                        path,
                        status or "-",
                        ms,
                        count.statements,
                        count.rows,
                    )
