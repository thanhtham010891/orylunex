"""The streams of the open pages (`GET /api/changes`): each rings when anybody, of any process, wrote to the database.
A ring says nothing else: the page asks for what it shows, so nothing is lost when a stream breaks, and nothing leaves
that a route does not check."""

import logging
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import anyio
import anyio.to_thread

from orylunex.core.db import Database

log = logging.getLogger("orylunex.live")

LIVE = "live"
"""Where the lifespan of the app leaves its streams for the server (core/serving.py)."""

EVERY = 1.0
"""Seconds between two looks at the file: a page is rung at most this often."""
HEARTBEAT = 15.0
MAX_STREAMS = 100
RING = "event: changed\ndata:\n\n"


class TooManyStreamsError(Exception):
    """The server holds as many streams as it may, or it stops."""


class _Stream:
    def __init__(self) -> None:
        self.over = False
        self.bell = anyio.Event()

    def ring(self) -> None:
        self.bell.set()

    def end(self) -> None:
        self.over = True
        self.bell.set()


class Live:
    def __init__(self, path: Path):
        self._path = path
        self._db: Database | None = None  # a connection of its own: one is not told of what it wrote itself
        self._streams: set[_Stream] = set()
        self._wanted = anyio.Event()
        self._reads = anyio.CapacityLimiter(1)  # its connection serves one thread at a time
        self._closed = False

    async def run(self) -> None:
        """Rings every stream after a write, while there are streams."""
        last = None
        while True:
            if not self._streams:
                self._wanted = anyio.Event()
                await self._wanted.wait()
            try:
                version = await anyio.to_thread.run_sync(self._version, limiter=self._reads)
            except Exception as exc:
                log.warning("the file could not be watched: %s", type(exc).__name__)
                version = None
            if version is None or version != last:
                for stream in self._streams:
                    stream.ring()
            last = version
            await anyio.sleep(EVERY)

    def _version(self) -> int:
        if self._db is None:
            self._db = Database.open_existing(self._path, write=False)
        return self._db.data_version

    def end_all(self) -> None:
        """The server stops: it waits for its open connections, and a stream never ends by itself."""
        self._closed = True
        for stream in self._streams:
            stream.end()

    def close(self) -> None:
        self.end_all()
        if self._db is not None:
            self._db.close()
            self._db = None

    def open(self, allowed: Callable[[], bool]) -> AsyncIterator[str]:
        """A new stream. `allowed`: whether its session still holds, looked at before each ring; it ends when not."""
        if len(self._streams) >= MAX_STREAMS or self._closed:
            raise TooManyStreamsError
        return self._follow(allowed)

    async def _follow(self, allowed: Callable[[], bool]) -> AsyncIterator[str]:
        stream = _Stream()
        self._streams.add(stream)
        self._wanted.set()
        try:
            while not stream.over:
                stream.bell = anyio.Event()  # before the ring: what is written after it rings again
                try:
                    if not await anyio.to_thread.run_sync(allowed):
                        return
                except Exception as exc:  # the page opens another, which the gate answers
                    log.info("a stream could not look at its session: %s", type(exc).__name__)
                    return
                yield RING  # the first at once: the page may have missed something before
                while not stream.over and not stream.bell.is_set():
                    with anyio.move_on_after(HEARTBEAT):
                        await stream.bell.wait()
                    if not stream.bell.is_set():
                        yield ": still here\n\n"
        finally:
            self._streams.discard(stream)
