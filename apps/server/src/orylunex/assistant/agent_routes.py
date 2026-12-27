"""What the runner of a team (orylunex/runner) asks over plain HTTP, next to /mcp and behind the same checks. It opens
one session per task: `GET /agent/ready?project=WK` says what it may start, and `GET /agent/session-text` the text a
session starts with; it listens to `GET /agent/events`, which rings when the answer of `ready` changed
(assistant/watch.py), passes `GET /agent/notes` on to a session at work, and says what each session does with
`PUT /agent/sessions/{id}`. With the token of a PM it also opens, renews and ends the sessions of the team, reports the
code of a task and merges what was agreed (assistant/running.py). All go through the agent's session, as the tools do. A
runner stops using an agent on 401: only a refused one gets it; Orylunex busy, upgraded or failing is 503."""

import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import anyio
import anyio.to_thread
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

from orylunex.actors.models import Role
from orylunex.assistant.access.refs import CODE_INPUT
from orylunex.assistant.errors import MissingError, PausedError, RefusedError, ToolError
from orylunex.assistant.gateway import AgentSession
from orylunex.assistant.presence import PresenceNotes
from orylunex.assistant.ready import SessionInput
from orylunex.assistant.running import BeginMergeInput, CodeInput, EndMergeInput, OpenInput, SessionIdInput
from orylunex.assistant.server import current_session
from orylunex.assistant.session_texts import STEPS
from orylunex.assistant.watch import TooManyError, Watch
from orylunex.core.http import StrictBody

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


def session_query(request: Request) -> dict[str, Any]:
    """The step and what it is about: a project for `plan`, a task for the others."""
    step = request.query_params.get("step", "")
    if step not in STEPS:
        raise BadQuery
    if step == "plan":
        return {"step": step, "project": project_code(one_each(request, frozenset({"step", "project"}))["project"])}
    task = one_each(request, frozenset({"step", "task"}))["task"]
    if not re.fullmatch(r"[1-9][0-9]{0,14}", task):
        raise BadQuery
    return {"step": step, "task": int(task)}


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
        if not session.membership.writes_anywhere():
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


def agent_routes(limiter: anyio.CapacityLimiter, presence: PresenceNotes, watch: Watch) -> list[Route]:
    async def ready(request: Request) -> Response:
        try:
            code = project_code(one_each(request, frozenset({"project"}))["project"])
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        if session.membership.role(session.membership.codes.get(code.upper())) == Role.VIEWER.value:
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        found = await answer(lambda: session.ask("ready", {"project": code}), limiter)
        if isinstance(found, Response):
            return found
        note = BackgroundTask(_note, presence, limiter, session)
        return Response(found, media_type="application/json", background=note)

    async def text_of_session(request: Request) -> Response:
        try:
            asked = session_query(request)
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        if not session.membership.writes_anywhere():
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        found = await answer(lambda: session.ask("session_text", asked), limiter)
        return found if isinstance(found, Response) else PlainTextResponse(json.loads(found)["text"])

    async def events(request: Request) -> Response:
        try:
            asked = one_each(request, frozenset({"project", "after"}))
            code, after = project_code(asked["project"]), asked["after"]
        except BadQuery:
            return JSONResponse(BAD_REQUEST, status_code=400)
        if not re.fullmatch(r"[0-9a-f]{0,64}", after):
            return JSONResponse(BAD_REQUEST, status_code=400)
        session = current_session.get()
        role = session.membership.role(session.membership.codes.get(code.upper()))
        if role is None:
            return JSONResponse(NOT_FOUND, status_code=404)
        if role == Role.VIEWER.value:
            return JSONResponse(NOTHING_TO_DO, status_code=403)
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
        if not session.membership.writes_anywhere():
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
        if session.membership.role(session.membership.codes.get(asked["project"].upper())) == Role.VIEWER.value:
            return JSONResponse(NOTHING_TO_DO, status_code=403)
        found = await answer(lambda: session.ask("session", asked), limiter)
        return found if isinstance(found, Response) else Response(status_code=204)

    routes = {
        "/agent/ready": ready,
        "/agent/session-text": text_of_session,
        "/agent/events": events,
        "/agent/notes": notes,
    }
    told = [
        ("PUT", "/agent/sessions/{id}", session_state),
        ("POST", "/agent/sessions", said("open_session", OpenInput, limiter)),
        ("POST", "/agent/sessions/{id}/renew", said("renew_session", SessionIdInput, limiter, "id")),
        ("POST", "/agent/sessions/{id}/end", said("end_session", SessionIdInput, limiter, "id")),
        ("PUT", "/agent/tasks/{id}/code", said("report_code", CodeInput, limiter, "task")),
        ("POST", "/agent/merges/{id}/begin", said("begin_merge", BeginMergeInput, limiter, "id")),
        ("POST", "/agent/merges/{id}/end", said("end_merge", EndMergeInput, limiter, "id")),
    ]
    asked = [("GET", path, route) for path, route in routes.items()]
    return [Route(path, with_its_own_token(route), methods=[method]) for method, path, route in [*asked, *told]]


async def _note(presence: PresenceNotes, limiter: anyio.CapacityLimiter, session: AgentSession) -> None:
    """After the answer was sent: a note never delays it."""
    await anyio.to_thread.run_sync(lambda: presence.safe_note(session, asked=True), limiter=limiter)
