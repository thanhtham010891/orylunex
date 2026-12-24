"""The streams of `GET /agent/events`: each rings when the answer of `/agent/ready` is no longer the one its runner
knows. One watcher per process asks SQLite every second whether anybody wrote; then each stream looks at its own answer
again. A ring says nothing else, so nothing is lost by a restart, and nothing leaves that `ready` does not check."""

import json
import logging
from collections.abc import AsyncIterator

import anyio
import anyio.to_thread

from orylunex.actors.service import NotAllowedError
from orylunex.assistant.errors import MissingError, RefusedError
from orylunex.assistant.gateway import AgentGateway, AgentSession

log = logging.getLogger("orylunex.assistant")

EVERY = 1.0
"""Seconds between two looks at the file."""
HEARTBEAT = 15.0
MAX_STREAMS = 40


class TooManyError(Exception):
    """This process holds as many streams as it may."""


class _Stream:
    def __init__(self) -> None:
        self.over = False
        self.bell = anyio.Event()

    def ring(self) -> None:
        self.bell.set()

    def end(self) -> None:
        self.over = True
        self.bell.set()


class Watch:
    def __init__(self, gateway: AgentGateway):
        self._gateway = gateway
        self._streams: dict[tuple[int, str], _Stream] = {}
        self._wanted = anyio.Event()
        self._reads = anyio.CapacityLimiter(1)  # its connection serves one thread at a time
        # One stream at a time stands in the line of the tool calls: a call waits for one of them at most.
        self._turn = anyio.Lock()
        self._closed = False

    async def run(self) -> None:
        """Rings every stream after a write by anybody, while there are streams."""
        last = None
        while True:
            if not self._streams:
                self._wanted = anyio.Event()
                await self._wanted.wait()
            try:
                version = await anyio.to_thread.run_sync(self._gateway.data_version, limiter=self._reads)
            except Exception as exc:
                log.warning("the file could not be watched: %s", type(exc).__name__)
                version = None
            if version is None or version != last:
                for stream in self._streams.values():
                    stream.ring()
            last = version
            await anyio.sleep(EVERY)

    def end_all(self) -> None:
        """The server stops: it waits for its open connections, and a stream never ends by itself."""
        self._closed = True
        for stream in self._streams.values():
            stream.end()

    def open(self, session: AgentSession, code: str, after: str, limiter: anyio.CapacityLimiter) -> AsyncIterator[str]:
        """The stream of an agent on a project, in place of the one it had there."""
        key = (session.membership.agent.id, code.upper())
        old = self._streams.pop(key, None)
        if old is not None:
            old.end()
        if len(self._streams) >= MAX_STREAMS or self._closed:
            raise TooManyError
        stream = self._streams[key] = _Stream()
        self._wanted.set()
        return self._follow(stream, key, session, after, limiter)

    async def _follow(
        self,
        stream: _Stream,
        key: tuple[int, str],
        session: AgentSession,
        after: str,
        limiter: anyio.CapacityLimiter,
    ) -> AsyncIterator[str]:
        try:
            yield ": open\n\n"
            while not stream.over:
                stream.bell = anyio.Event()  # before the look: what is written during it rings again
                try:
                    async with self._turn:
                        cursor = await anyio.to_thread.run_sync(lambda: _cursor(session, key[1]), limiter=limiter)
                except (NotAllowedError, RefusedError, MissingError):
                    return  # the runner's next request is told
                except Exception as exc:  # busy, or upgraded a moment ago: looked at again
                    log.info("a stream could not look: %s", type(exc).__name__)
                    await anyio.sleep(EVERY)
                    continue
                if cursor != after:
                    after = cursor
                    yield f"event: ready\ndata: {json.dumps({'cursor': cursor})}\n\n"
                while not stream.over and not stream.bell.is_set():
                    with anyio.move_on_after(HEARTBEAT):
                        await stream.bell.wait()
                    if not stream.bell.is_set():
                        yield ": still here\n\n"
        finally:
            if self._streams.get(key) is stream:
                del self._streams[key]


def _cursor(session: AgentSession, code: str) -> str:
    """The digest of the answer now, for the agent as it is now: authenticated again, with the roles it has now."""
    found = json.loads(session.again().ask("ready", {"project": code}))
    return str(found["cursor"])
