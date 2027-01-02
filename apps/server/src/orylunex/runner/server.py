"""What the runner asks and tells Orylunex, over HTTP with the token of the lead. Standard library only. A redirect is
never followed: it would carry the token elsewhere."""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from orylunex.core.machine import on_this_machine
from orylunex.runner.team import Lead

TIMEOUT = 30
AT_THE_END = 5
"""Seconds for an answer while the team stops."""
SILENCE = 45
"""Seconds without a line, on a stream that sends one every 15, before it counts as broken."""


class RefusedError(Exception):
    """The token of the lead is refused."""


class NotFoundError(Exception):
    """Not there, or not the lead's to say."""


class PausedError(Exception):
    """The agents of the project are paused."""


class UnavailableError(Exception):
    """No answer now: asked again later."""


class NoAnswerError(UnavailableError):
    """Nothing answers at the address: perhaps the MCP server does not run."""


@dataclass(frozen=True)
class Opened:
    """A session Orylunex knows of: its number, the token it works with, and the text it starts with."""

    number: int
    agent: str
    token: str
    text: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class Client:
    def __init__(self, server: str, lead: Lead, *, is_here: bool | None = None):
        """`is_here`: whether the server is on this machine, when that was looked up already."""
        self._server, self.timeout = server, TIMEOUT
        self._headers = {"X-Orylunex-Agent": lead.id, "Authorization": f"Bearer {lead.token}"}
        handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
        if on_this_machine(server) if is_here is None else is_here:
            handlers.append(urllib.request.ProxyHandler({}))
        self._opener = urllib.request.build_opener(*handlers)

    def _open(
        self,
        path: str,
        query: dict[str, Any],
        timeout: float,
        body: dict[str, Any] | None = None,
        method: str = "GET",
    ) -> http.client.HTTPResponse:
        url = f"{self._server}{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = dict(self._headers)
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(url, data, headers, method=method)
        try:
            answer: http.client.HTTPResponse = self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 401:
                raise RefusedError from None
            if exc.code == 409:
                raise PausedError from None
            if exc.code in (400, 403, 404):
                raise NotFoundError(f"{path} answered {exc.code}") from None
            if exc.code in (502, 504):  # of a proxy before it, which got none itself
                raise NoAnswerError(f"a proxy answered {exc.code}") from None
            raise UnavailableError(f"Orylunex answered {exc.code}") from None
        except (OSError, http.client.HTTPException) as exc:
            raise NoAnswerError(f"Orylunex does not answer ({type(exc).__name__})") from None
        return answer

    def _read(self, path: str, **query: Any) -> bytes:
        try:
            with self._open(path, query, self.timeout) as answer:
                return answer.read()
        except (OSError, http.client.HTTPException) as exc:
            raise NoAnswerError(f"Orylunex does not answer ({type(exc).__name__})") from None

    def _json(self, path: str, **query: Any) -> dict[str, Any]:
        return self._object(self._read(path, **query))

    def _say(self, method: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._open(path, {}, self.timeout, body, method) as answer:
                return self._object(answer.read())
        except (OSError, http.client.HTTPException) as exc:
            raise NoAnswerError(f"Orylunex does not answer ({type(exc).__name__})") from None

    @staticmethod
    def _object(text: bytes) -> dict[str, Any]:
        try:
            found = json.loads(text)
        except ValueError:
            found = None
        if not isinstance(found, dict):
            raise UnavailableError("an answer that is not Orylunex's")
        return found

    def ready(self, project: str) -> dict[str, Any]:
        found = self._json("/agent/ready", project=project)
        if not {"cursor", "actor", "name", "finished", "milestones", "loose", "paused", "changes_left"} <= set(found):
            raise UnavailableError("an answer that is not Orylunex's")
        return found

    def notes(self, task: int, after: int) -> list[dict[str, Any]]:
        found = self._json("/agent/notes", task=task, after=after).get("notes")
        return [n for n in found if isinstance(n, dict)] if isinstance(found, list) else []

    def session(self, talk: str, about: dict[str, Any]) -> None:
        """Says what a session is doing; the answer holds nothing."""
        with suppress(NotFoundError):
            self._open(f"/agent/sessions/{talk}", {}, self.timeout, about, "PUT").close()

    # ---------------- what the runner tells ----------------

    def open_session(self, project: str, kind: str, actor: int, task: int | None) -> Opened:
        about = {"project": project, "kind": kind, "actor": actor} | ({} if task is None else {"task": task})
        found = self._say("POST", "/agent/sessions", about)
        try:
            return Opened(int(found["session"]), str(found["agent"]), str(found["token"]), str(found["text"]))
        except (KeyError, TypeError, ValueError):
            raise UnavailableError("an answer that is not Orylunex's") from None

    def renew(self, number: int) -> None:
        self._say("POST", f"/agent/sessions/{number}/renew", {})

    def end_session(self, number: int) -> None:
        self._say("POST", f"/agent/sessions/{number}/end", {})

    def code(self, task: int, commit: str | None) -> None:
        self._say("PUT", f"/agent/tasks/{task}/code", {"commit": commit})

    def unmerged(self, task: int, commit: str) -> None:
        self._say("POST", f"/agent/tasks/{task}/unmerged", {"commit": commit})

    def begin_merge(self, proposal: int) -> dict[str, Any]:
        return self._say("POST", f"/agent/merges/{proposal}/begin", {})

    def end_merge(self, proposal: int, **how: Any) -> dict[str, Any]:
        """`how`: one of `commit`, `conflicts` and `refused` (names of files), and `unfit` (why)."""
        return self._say("POST", f"/agent/merges/{proposal}/end", how)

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
