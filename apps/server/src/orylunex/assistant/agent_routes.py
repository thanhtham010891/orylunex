"""What the runner of a team (orylunex/runner) asks over plain HTTP, next to /mcp and behind the same checks, with the
token of the team's PM. `GET /agent/ready?project=WK` says what it may start; it listens to `GET /agent/events`, which
rings when the answer of `ready` changed (assistant/watch.py), passes `GET /agent/notes` on to a session at work, and
says what each session does with `PUT /agent/sessions/{id}`. It opens, renews and ends the sessions, reports the code of
a task and merges what was agreed (assistant/running.py). All go through the agent's session, as the tools do. A runner
stops on 401: only a refused agent gets it; Orylunex busy, upgraded or failing is 503."""

import json
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import anyio
import anyio.to_thread
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from orylunex.assistant.access.refs import CODE_INPUT
from orylunex.assistant.errors import MissingError, PausedError, RefusedError, ToolError
from orylunex.assistant.gateway import AgentSession
from orylunex.assistant.presence import PresenceNotes
from orylunex.assistant.ready import SessionInput
from orylunex.assistant.running import (
    BeginMergeInput,
    CodeInput,
    EndMergeInput,
    OpenInput,
    SessionIdInput,
    UnmergedInput,
)
from orylunex.assistant.server import current_session
from orylunex.assistant.watch import TooManyError, Watch
from orylunex.core.http import StrictBody
from orylunex.core.machine import is_this_machine

log = logging.getLogger("orylunex.assistant")

UNAUTHORIZED = {"error": "unauthorized"}
UNAVAILABLE = {"error": "unavailable"}
BAD_REQUEST = {"error": "bad request"}
NOT_FOUND = {"error": "not found"}
NOTHING_TO_DO = {"error": "nothing to do"}
PAUSED = {"error": "paused"}


Handler = Callable[[Request], Awaitable[Response]]


class BadQuery(Exception):
    pass


def one_each(request: Request, wanted: frozenset[str]) -> dict[str, str]:
    """The query, holding exactly the parameters `wanted`, each once; BadQuery otherwise."""
    items = request.query_params.multi_items()
    if len(items) != len(wanted) or {name for name, _ in items} != wanted:
        raise BadQuery
    return dict(items)


def project_code(value: str) -> str:
    if not re.fullmatch(CODE_INPUT, value):
        raise BadQuery
    return value


def whole(value: str) -> int:
    if not re.fullmatch(r"0|[1-9][0-9]{0,14}", value):
        raise BadQuery
    return int(value)


async def answer(run: Callable[[], str], limiter: anyio.CapacityLimiter) -> str | Response:
    """The text of `run`, in the worker thread; or the response for what happened: 401 for a refused agent only."""
    try:
        return await anyio.to_thread.run_sync(run, limiter=limiter)
    except RefusedError:
        return JSONResponse(UNAUTHORIZED, status_code=401)
    except PausedError:
        return JSONResponse(PAUSED, status_code=409)
    except MissingError:  # does not exist, or is not this agent's to see: the same answer
        return JSONResponse(NOT_FOUND, status_code=404)
    except ToolError:  # busy, upgraded, the egress guard's refusal, an unknown error: its text never leaves
        return JSONResponse(UNAVAILABLE, status_code=503, headers={"Retry-After": "5"})
    except Exception as exc:
        log.error("an agent route failed: %s", type(exc).__name__)
        return JSONResponse(UNAVAILABLE, status_code=503, headers={"Retry-After": "5"})


async def body_of(request: Request, model: type[StrictBody], **path: Any) -> dict[str, Any]:
    """The JSON body, if any, with what the path says, checked; BadQuery otherwise."""
    try:
        given = await request.body()
        body = json.loads(given) if given else {}
        if not isinstance(body, dict) or path.keys() & body.keys():
            raise BadQuery
        return model.model_validate({**body, **path}).model_dump()
    except (ValueError, RecursionError):  # not JSON, or not its shape, or nested too deep
        raise BadQuery from None


def said(tool: str, model: type[StrictBody], limiter: anyio.CapacityLimiter, key: str | None = None) -> Handler:
    """A route by which a runner says something: its body, and the id in its path as the field `key`, go to the
    internal tool `tool`, whose answer is the answer."""

    async def run(request: Request) -> Response:
        try:
            asked = await body_of(request, model, **({key: whole(request.path_params["id"])} if key else {}))
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        if not session.membership.leads():
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        found = await answer(lambda: session.ask(tool, asked), limiter)
        # It may hold a token.
        headers = {"Cache-Control": "no-store"}
        return found if isinstance(found, Response) else Response(found, 200, headers, "application/json")

    return run


def with_its_own_token(route: Handler) -> Handler:
    """A runner asks with the token of its agent: that of a session opens nothing here."""

    async def run(request: Request) -> Response:
        if current_session.get().of_a_runner:
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        return await route(request)

    return run


def agent_routes(
    limiter: anyio.CapacityLimiter,
    presence: PresenceNotes,
    watch: Watch,
    private_folders: Callable[[], Sequence[str]] = tuple,
) -> list[Route]:
    async def ready(request: Request) -> Response:
        try:
            code = project_code(one_each(request, frozenset({"project"}))["project"])
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()

        def ask() -> str:
            """With the folders of the backups for a runner on this machine, whose sessions must not read them
            (runner/orbitfile.py). Another machine is not told a path of this one,
            unless a proxy here asks for it: its caller cannot be told from a runner of this machine."""
            text, folders = session.ask("ready", {"project": code}), private_folders()
            if not folders or request.client is None or not is_this_machine(request.client.host):
                return text
            return json.dumps({**json.loads(text), "private_folders": list(folders)})

        found = await answer(ask, limiter)
        if isinstance(found, Response):
            return found
        note = BackgroundTask(_note, presence, limiter, session)
        return Response(found, media_type="application/json", background=note)

    async def events(request: Request) -> Response:
        try:
            asked = one_each(request, frozenset({"project", "after"}))
            code, after = project_code(asked["project"]), asked["after"]
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        if not re.fullmatch(r"[0-9a-f]{0,64}", after):
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        if code.upper() not in session.membership.codes:
            return JSONResponse(NOT_FOUND, status_code=404)
        try:
            stream = watch.open(session, code, after, limiter)
        except TooManyError:
            return JSONResponse(UNAVAILABLE, status_code=503, headers={"Retry-After": "60"})
        # The last header: nginx passes each event on instead of filling a buffer first.
        headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        return StreamingResponse(stream, media_type="text/event-stream", headers=headers)

    async def notes(request: Request) -> Response:
        try:
            asked = {k: whole(v) for k, v in one_each(request, frozenset({"task", "after"})).items()}
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        if not session.membership.leads():
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        found = await answer(lambda: session.ask("notes", asked), limiter)
        return found if isinstance(found, Response) else Response(found, media_type="application/json")

    async def session_state(request: Request) -> Response:
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise BadQuery
            asked = SessionInput.model_validate({**body, "id": request.path_params["id"]}).model_dump()
        except (BadQuery, ValueError, RecursionError):  # not JSON, or not its shape, or nested too deep
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        # Each minute a runner says that a session runs; how it ended, or that it is stuck, only once.
        tool = "session" if asked["state"] == "running" else "session_over"
        found = await answer(lambda: session.ask(tool, asked), limiter)
        return found if isinstance(found, Response) else Response(status_code=204)

    routes = {
        "/agent/ready": ready,
        "/agent/events": events,
        "/agent/notes": notes,
    }
    told = [
        ("PUT", "/agent/sessions/{id}", session_state),
        ("POST", "/agent/sessions", said("open_session", OpenInput, limiter)),
        ("POST", "/agent/sessions/{id}/renew", said("renew_session", SessionIdInput, limiter, "id")),
        ("POST", "/agent/sessions/{id}/end", said("end_session", SessionIdInput, limiter, "id")),
        ("PUT", "/agent/tasks/{id}/code", said("report_code", CodeInput, limiter, "task")),
        ("POST", "/agent/tasks/{id}/unmerged", said("left_unmerged", UnmergedInput, limiter, "task")),
        ("POST", "/agent/merges/{id}/begin", said("begin_merge", BeginMergeInput, limiter, "id")),
        ("POST", "/agent/merges/{id}/end", said("end_merge", EndMergeInput, limiter, "id")),
    ]
    asked = [("GET", path, route) for path, route in routes.items()]
    return [Route(path, with_its_own_token(route), methods=[method]) for method, path, route in [*asked, *told]]


async def _note(presence: PresenceNotes, limiter: anyio.CapacityLimiter, session: AgentSession) -> None:
    """After the answer was sent: a note never delays it."""
    await anyio.to_thread.run_sync(lambda: presence.safe_note(session, asked=True), limiter=limiter)
