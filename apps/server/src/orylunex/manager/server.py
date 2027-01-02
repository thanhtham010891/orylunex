"""The socket of the manager (orbit/wire.py is its other end). The mode of the file and of its folder keep other users
out, and whoever comes is looked at once more. What the sandbox of a session keeps out is not told here."""

import json
import logging
import os
import socket
import stat
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any, BinaryIO

from orylunex.core.errors import DomainError
from orylunex.core.files import FILE_MODE, FOLDER_MODE, private_folder, take
from orylunex.orbit.wire import LONGEST

log = logging.getLogger("orylunex.manager")

LONGEST_PATH = 103 if sys.platform == "darwin" else 107
MOST = 100
"""Connections at once. The web app keeps one for each project whose page is open."""
HEARTBEAT = 15.0


class CannotListenError(Exception):
    """Why there can be no socket here, in words."""


class Server:
    """`answer`: gives what a command answers. `follow`: gives the state of a project at each change, None when nothing
    changed within so many seconds."""

    def __init__(
        self,
        path: Path,
        version: str,
        db: Path,
        answer: Callable[[dict[str, Any]], Any],
        follow: Callable[[int, float], Iterator[Any]],
    ):
        self._hello = {"version": version, "database": os.path.realpath(db)}
        self._answer, self._follow, self._path = answer, follow, path
        self._places = threading.BoundedSemaphore(MOST)
        self._lock = _alone(path)
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        path.unlink(missing_ok=True)  # with the lock free, what is there was left by one that was killed
        self._socket.bind(str(path))
        path.chmod(FILE_MODE)  # nobody came before that: the folder is closed to others
        self._closed = False

    def serve(self) -> None:
        """Nobody is heard before."""
        self._socket.listen(MOST)
        threading.Thread(target=self._run, daemon=True, name="socket").start()

    def close(self) -> None:
        self._closed = True
        self._path.unlink(missing_ok=True)
        with suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()
        if self._lock is not None:
            self._lock.close()

    def _run(self) -> None:
        while True:
            try:
                connection, _ = self._socket.accept()
            except OSError:
                if self._closed:
                    return
                log.exception("the socket")  # such as too many open files: over in a while
                time.sleep(1)
                continue
            if not self._places.acquire(blocking=False):
                connection.close()
                continue
            try:
                threading.Thread(target=self._serve, args=(connection,), daemon=True, name="connection").start()
            except RuntimeError:  # no more threads
                connection.close()
                self._places.release()

    def _serve(self, connection: socket.socket) -> None:
        try:
            with connection, connection.makefile("rb") as lines:
                connection.settimeout(HEARTBEAT * 2)
                if peer_of(connection) == os.getuid():
                    self._talk(connection, lines)
        except (OSError, ValueError):
            pass  # it went away, or is no web app
        except Exception:
            log.exception("a command on the socket")
        finally:
            self._places.release()

    def _talk(self, connection: socket.socket, lines: BinaryIO) -> None:
        def send(said: dict[str, Any]) -> None:
            connection.sendall(json.dumps(said).encode() + b"\n")

        hello = json.loads(lines.readline(LONGEST))
        send(self._hello)
        said = json.loads(lines.readline(LONGEST))  # also of a stranger: closed with this unread, it may miss the hello
        if not isinstance(hello, dict) or any(hello.get(k) != v for k, v in self._hello.items()):
            return
        if not isinstance(said, dict):
            return
        try:
            for answer in self._answers(said):
                send({"answer": answer})
        except DomainError as exc:
            send({"refused": {"status": exc.status, "code": exc.code, "text": str(exc), "data": dict(exc.data)}})

    def _answers(self, said: dict[str, Any]) -> Iterator[Any]:
        """What fails in here is an error of this program, and no connection that went away."""
        try:
            if said.get("command") == "follow":
                yield from self._follow(int(said["project"]), HEARTBEAT)
            else:
                yield self._answer(said)
        except DomainError:
            raise
        except (OSError, ValueError) as exc:
            raise RuntimeError("it could not be answered") from exc


def check_place(path: Path) -> None:
    """Raises when no socket can be there."""
    if len(os.fsencode(path)) > LONGEST_PATH:
        raise CannotListenError(f"{path} is too long for a socket: {LONGEST_PATH} bytes at most")
    private_folder(path.parent)
    about = path.parent.stat()
    if about.st_uid != os.getuid() or stat.S_IMODE(about.st_mode) & 0o077:
        raise CannotListenError(f"{path.parent} is open to other users: chmod {FOLDER_MODE:o} {path.parent}")


def _alone(path: Path) -> BinaryIO | None:
    check_place(path)
    try:
        return take(path.with_suffix(".lock"))
    except BlockingIOError:
        raise CannotListenError(f"another one runs already, at {path}") from None


def peer_of(connection: socket.socket) -> int:
    """The user at the other end; -1 when it cannot be told."""
    try:
        if sys.platform == "linux":
            asked = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            return int(struct.unpack("3i", asked)[1])
        asked = connection.getsockopt(0, 1, 76)  # SOL_LOCAL, LOCAL_PEERCRED: a struct xucred, version and user first
        return int(struct.unpack("2I", asked[:8])[1])
    except OSError:
        return -1
