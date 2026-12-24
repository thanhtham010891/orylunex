"""What the runner asks Orylunex, over HTTP with the headers of each agent. Standard library only. A redirect is
never followed: it would carry the token elsewhere."""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import suppress
from typing import Any

from orylunex.core.machine import on_this_machine
from orylunex.runner.orbitfile import TeamAgent

TIMEOUT = 30
SILENCE = 45
"""Seconds without a line, on a stream that sends one every 15, before it counts as broken."""


class RefusedError(Exception):
    """This agent's credentials are refused."""


class NotFoundError(Exception):
    """Not there, or not this agent's."""


class UnavailableError(Exception):
    """No answer now: asked again later."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class Client:
    def __init__(self, server: str, agent: TeamAgent, *, is_here: bool | None = None):
        """`is_here`: whether the server is on this machine, when that was looked up already."""
        self._server = server
        self._headers = {"X-Orylunex-Agent": agent.id, "Authorization": f"Bearer {agent.token}"}
        handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
        if on_this_machine(server) if is_here is None else is_here:
            handlers.append(urllib.request.ProxyHandler({}))
        self._opener = urllib.request.build_opener(*handlers)

    def _open(
        self, path: str, query: dict[str, Any], timeout: float, body: dict[str, Any] | None = None
    ) -> http.client.HTTPResponse:
        url = f"{self._server}{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = dict(self._headers)
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(url, data, headers, method="GET" if body is None else "PUT")
        try:
            answer: http.client.HTTPResponse = self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 401:
                raise RefusedError from None
            if exc.code in (400, 403, 404):
                raise NotFoundError(f"{path} answered {exc.code}") from None
            raise UnavailableError(f"Orylunex answered {exc.code}") from None
        except (OSError, http.client.HTTPException) as exc:
            raise UnavailableError(f"Orylunex does not answer ({type(exc).__name__})") from None
        return answer

    def _read(self, path: str, **query: Any) -> bytes:
        try:
            with self._open(path, query, TIMEOUT) as answer:
                return answer.read()
        except (OSError, http.client.HTTPException) as exc:
            raise UnavailableError(f"Orylunex does not answer ({type(exc).__name__})") from None

    def _json(self, path: str, **query: Any) -> dict[str, Any]:
        try:
            found = json.loads(self._read(path, **query))
        except ValueError:
            found = None
        if not isinstance(found, dict):
            raise UnavailableError("an answer that is not Orylunex's")
        return found

    def ready(self, project: str) -> dict[str, Any]:
        found = self._json("/agent/ready", project=project)
        if not {"cursor", "tasks", "milestones", "loose", "paused", "statuses", "changes_left"} <= set(found):
            raise UnavailableError("an answer that is not Orylunex's")
        return found

    def session_text(self, step: str, *, task: int | None = None, project: str = "") -> str:
        about: dict[str, Any] = {"project": project} if task is None else {"task": task}
        return self._read("/agent/session-text", step=step, **about).decode()

    def notes(self, task: int, after: int) -> list[dict[str, Any]]:
        found = self._json("/agent/notes", task=task, after=after).get("notes")
        return [n for n in found if isinstance(n, dict)] if isinstance(found, list) else []

    def session(self, talk: str, about: dict[str, Any]) -> None:
        """Says what a session is doing; the answer holds nothing."""
        with suppress(NotFoundError):
            self._open(f"/agent/sessions/{talk}", {}, TIMEOUT, about).close()

    def rings(self, project: str, after: str) -> Iterator[str]:
        """The cursors the stream of events gives, until it breaks (UnavailableError) or is refused."""
        try:
            with self._open("/agent/events", {"project": project, "after": after}, SILENCE) as stream:
                for raw in stream:
                    line = raw.decode(errors="replace").strip()
                    if line.startswith("data:"):
                        yield str(json.loads(line[5:]).get("cursor", ""))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise UnavailableError(f"the stream broke ({type(exc).__name__})") from None
