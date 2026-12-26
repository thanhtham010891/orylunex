"""Runs the web app under uvicorn, as `uvicorn.run` does, with three differences. It ends the streams of the open pages
when it stops: uvicorn waits for the open connections first, and a stream would keep it for ever. It waits for the other
requests a limited time only. And it gives up a request that does not arrive in time: uvicorn waits for ever, and
each of these connections holds one of the files the process may open."""

import asyncio
import os
import sys
from contextlib import suppress
from socket import gaierror, socket
from typing import Any

import h11
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.supervisors import ChangeReload

from orylunex.core.live import LIVE

# Seconds to receive a whole request, and the bytes that give it one more second: a large file over a slow line.
REQUEST_WITHIN = 30.0
SLOWEST = 1000
# Seconds the requests on their way have to end when the server stops.
STOP_WITHIN = 10


class PatientHttp(H11Protocol):
    """uvicorn's HTTP, closing a connection whose request is not received in time: from the opening of the connection
    for the first, from its first byte for the next ones. Once it is received nothing is counted, however long the
    answer takes; nor while the server itself stops reading, because the app has not taken what came."""

    _until: float | None = None  # when the request must be here (loop time); None: none is on its way
    _timer: asyncio.TimerHandle | None = None
    _app_is_slow = False

    def connection_made(self, transport: Any) -> None:
        super().connection_made(transport)
        self._until = self.loop.time() + REQUEST_WITHIN
        self._follow()

    def data_received(self, data: bytes) -> None:
        if self._until is None or self._app_is_slow:
            self._until = self.loop.time() + REQUEST_WITHIN
        self._until += len(data) / SLOWEST
        super().data_received(data)
        self._app_is_slow = self.flow.read_paused
        self._follow()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        # The next request may already be here in part, behind the one just answered.
        if self._until is None and self._is_arriving():
            self._until = self.loop.time() + REQUEST_WITHIN
            self._app_is_slow = self.flow.read_paused
            self._follow()

    def connection_lost(self, exc: Exception | None) -> None:
        self._until = None
        self._cancel()
        super().connection_lost(exc)

    def _is_arriving(self) -> bool:
        """Whether a request is here in part, or the connection has brought none yet."""
        if self.conn.their_state is h11.IDLE:
            return self.cycle is None or bool(self.conn.trailing_data[0])
        return self.conn.their_state is h11.SEND_BODY

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _follow(self) -> None:
        """Keeps one timer while a request is on its way. It is not moved by each piece received: when it rings early,
        it is set again."""
        if not self._is_arriving():
            self._until = None
            self._cancel()
            if self.conn.their_state is h11.IDLE and self.timeout_keep_alive_task is None:
                # The end of a body whose request was answered before: uvicorn stopped its own timer when it came.
                self.timeout_keep_alive_task = self.loop.call_later(
                    self.timeout_keep_alive, self.timeout_keep_alive_handler
                )
        elif self._timer is None and self._until is not None:
            self._timer = self.loop.call_at(self._until, self._ring)

    def _ring(self) -> None:
        self._timer = None
        if self._until is None or self.transport.is_closing():
            return
        if self._app_is_slow:
            self._until = self.loop.time() + REQUEST_WITHIN
            self._app_is_slow = self.flow.read_paused
        if self.loop.time() >= self._until:
            self.transport.abort()  # not close(), which would wait for a client that does not read either
        else:
            self._follow()


class Server(uvicorn.Server):
    async def shutdown(self, sockets: list[socket] | None = None) -> None:
        live = self.lifespan.state.get(LIVE)
        if live is not None:
            live.end_all()
        await super().shutdown(sockets)


def config_of(app: Any, **options: Any) -> uvicorn.Config:
    """uvicorn's configuration, with the limits above. `options`: the others of uvicorn.Config."""
    return uvicorn.Config(app, http=PatientHttp, timeout_graceful_shutdown=STOP_WITHIN, **options)


def check_address(host: str, port: int) -> None:
    """Raises OSError when a server cannot listen there. uvicorn finds out only after the app has started, with its
    jobs. Bound as uvicorn does it, and given back at once."""

    async def bind() -> None:
        server = await asyncio.get_running_loop().create_server(asyncio.Protocol, host, port, start_serving=False)
        server.close()

    asyncio.run(bind())


def why_not(exc: OSError) -> str:
    """The system's words for what `check_address` raised."""
    if isinstance(exc, gaierror):
        return str(exc.strerror)
    # asyncio wraps them in its own, and without a number, it found no address it could try.
    return os.strerror(exc.errno) if exc.errno else "this machine does not have that address"


def run(app: str, **options: Any) -> None:
    """Serve until stopped. `options`: those of uvicorn.Config."""
    config = config_of(app, **options)
    server = Server(config)
    with suppress(KeyboardInterrupt):
        if config.should_reload:
            ChangeReload(config, target=server.run, sockets=[config.bind_socket()]).run()
            return
        server.run()
    if not server.started:
        sys.exit(3)  # as uvicorn's: it said why
