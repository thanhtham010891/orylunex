"""How the server treats a client that does not finish its request: it is let go, and never keeps the server from
stopping. A small app under the real server, over real sockets."""

import asyncio
import socket
import threading
import time
from contextlib import contextmanager

import pytest

from orylunex.core import serving

HEAD = b"POST /read HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n"
GET = b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"


EARLY = (HEAD % 20_000).replace(b"/read", b"/early")


async def app(scope, receive, send):
    """`/read` reads the whole body, `/late` after a while, `/early` answers without it, `/stream` answers slowly."""
    if scope["type"] == "lifespan":
        await receive()
        await send({"type": "lifespan.startup.complete"})
        await receive()
        await send({"type": "lifespan.shutdown.complete"})
        return
    size, path = 0, scope["path"]
    if path == "/late":
        await asyncio.sleep(1.2)
    while path in ("/read", "/late"):
        message = await receive()
        if message["type"] == "http.disconnect":
            return
        size += len(message["body"])
        if not message.get("more_body"):
            break
    await send({"type": "http.response.start", "status": 200, "headers": [(b"transfer-encoding", b"chunked")]})
    for _ in range(12 if path == "/stream" else 0):
        await send({"type": "http.response.body", "body": b"tick", "more_body": True})
        await asyncio.sleep(0.1)
    await send({"type": "http.response.body", "body": b"read %d" % size})


@pytest.fixture(autouse=True)
def short(monkeypatch):
    monkeypatch.setattr(serving, "REQUEST_WITHIN", 0.5)


@contextmanager
def served(**options):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = serving.Server(serving.config_of(app, port=port, log_config=None, **options))
    thread = threading.Thread(target=server.run)
    thread.start()
    until = time.monotonic() + 10
    while not server.started and time.monotonic() < until:
        time.sleep(0.01)
    opened = []

    def connect(sent=b""):
        client = socket.create_connection(("127.0.0.1", port), timeout=5)
        opened.append(client)
        client.sendall(sent)
        return client

    connect.server, connect.thread = server, thread
    try:
        yield connect
    finally:
        for client in opened:
            client.close()
        server.should_exit = True
        thread.join(timeout=15)
        assert not thread.is_alive()


def closed_after(client):
    """Seconds until the server closes the connection, reading what it still sends."""
    start = time.monotonic()
    try:
        while client.recv(65536):
            pass
    except ConnectionError:
        pass
    return time.monotonic() - start


def read_until(client, end):
    got = b""
    while end not in got:
        more = client.recv(65536)
        assert more, got
        got += more
    return got


@pytest.mark.parametrize(
    "sent",
    [
        b"",
        b"GET / HT",
        HEAD % 100 + b"half",
        (HEAD % 100).replace(b"/read", b"/early"),
        GET + b"GET /",
        GET + HEAD % 100,
        GET + HEAD % 100 + b"half",
    ],
    ids=[
        "nothing",
        "half a head",
        "half a body",
        "a body nobody reads",
        "half a second request",
        "a second head",
        "half a second body",
    ],
)
def test_a_request_not_received_in_time_is_given_up(sent):
    with served() as connect:
        assert 0.3 < closed_after(connect(sent)) < 3


def test_half_a_request_on_a_kept_connection_is_given_up():
    with served() as connect:
        client = connect(GET)
        read_until(client, b"0\r\n\r\n")
        time.sleep(0.8)  # idle between two requests: the keep-alive time counts, not this one
        client.sendall(GET)
        read_until(client, b"0\r\n\r\n")
        client.sendall(b"GET /")
        assert 0.3 < closed_after(client) < 3


def test_a_body_that_comes_after_its_answer_leaves_an_idle_connection():
    with served(timeout_keep_alive=2) as connect:
        idle, used = connect(EARLY), connect(EARLY)
        for client in (idle, used):
            read_until(client, b"0\r\n\r\n")
            client.sendall(b"x" * 20_000)
        time.sleep(0.8)  # the time of the request answered early is over
        used.sendall(HEAD % 8 + b"half")
        time.sleep(0.2)
        used.sendall(b"rest")
        assert b"read 8" in read_until(used, b"0\r\n\r\n")
        assert 0.3 < closed_after(idle) < 4  # by the keep-alive time


def test_a_slow_upload_that_goes_on_is_received(monkeypatch):
    monkeypatch.setattr(serving, "SLOWEST", 1000)
    with served() as connect:
        client = connect(HEAD % 3000)
        for _ in range(15):  # 1.5 s in all, 2000 bytes a second
            client.sendall(b"x" * 200)
            time.sleep(0.1)
        assert b"read 3000" in read_until(client, b"0\r\n\r\n")


def test_a_drip_of_bytes_does_not_hold_a_connection():
    with served() as connect:
        client, start = connect(HEAD % 3000), time.monotonic()
        with pytest.raises(ConnectionError):
            while time.monotonic() - start < 4:
                client.sendall(b"x")
                time.sleep(0.05)
        assert time.monotonic() - start < 3


def test_a_slow_app_and_a_slow_answer_are_not_the_clients_fault(monkeypatch):
    monkeypatch.setattr(serving, "SLOWEST", 10**9)  # no time won by the size
    size = 300_000  # more than the server reads ahead: it stops reading until the app does
    with served() as connect:
        late = connect((HEAD % size).replace(b"/read", b"/late"))
        stream = connect(GET.replace(b"/ ", b"/stream "))
        late.sendall(b"x" * size)
        assert b"read %d" % size in read_until(late, b"0\r\n\r\n")
        assert read_until(stream, b"0\r\n\r\n").count(b"tick") == 12


def test_a_request_never_finished_does_not_keep_the_server_from_stopping(monkeypatch):
    monkeypatch.setattr(serving, "REQUEST_WITHIN", 60)
    monkeypatch.setattr(serving, "STOP_WITHIN", 1)
    with served() as connect:
        connect(HEAD % 100 + b"half")
        time.sleep(0.2)
        connect.server.should_exit = True
        connect.thread.join(timeout=5)
        assert not connect.thread.is_alive()
