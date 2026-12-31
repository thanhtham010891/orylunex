"""How the web app reaches the program that runs the orbits: a Unix socket of this user, one JSON object a line. Both
sides begin with their version and their database, and another one is refused."""

import json
import os
import socket
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any, BinaryIO

from orylunex.core.errors import DomainError

LONGEST = 1_000_000
WITHIN = 20.0
"""Seconds for an answer: a Start waits for nothing but the database."""


def orbit_folder() -> Path:
    """With a folder for each project, by its number: what its teams keep, and their log."""
    return Path.home() / ".orylunex" / "orbit"


def socket_path() -> Path:
    return Path.home() / ".orylunex" / "orbit.sock"


def mark_of(path: Path) -> Path:
    """Beside the socket while the service is installed: without it, the web runs nothing on this machine."""
    return path.with_suffix(".installed")


class AwayError(Exception):
    """The manager does not answer, or cannot. `code`: `away`, `version` or `database`."""

    def __init__(self, code: str = "away"):
        super().__init__(code)
        self.code = code


class RefusedError(DomainError):
    """What it said no to, as the error there answers over HTTP."""

    def __init__(self, said: dict[str, Any]):
        super().__init__(str(said["text"]), **said["data"])
        self.status, self.code = int(said["status"]), said["code"]


class Wire:
    def __init__(self, path: Path, version: str, db: Path):
        self.path = path
        self._hello = {"version": version, "database": os.path.realpath(db)}

    def ask(self, command: str, *, within: float = WITHIN, **fields: Any) -> Any:
        """One command and its answer."""
        with self._open() as (connection, lines):
            connection.settimeout(within)
            return next(self._send(connection, lines, command, fields))

    def follow(self, project: int) -> Iterator[Any]:
        """The state of a project now, and after each change; None now and then, while nothing does."""
        with self._open() as (connection, lines):
            yield from self._send(connection, lines, "follow", {"project": project})
        raise AwayError

    def _open(self) -> "_Opened":
        return _Opened(self.path)

    def _send(self, connection: socket.socket, lines: BinaryIO, command: str, fields: dict[str, Any]) -> Iterator[Any]:
        try:
            for said in (self._hello, {"command": command} | fields):
                connection.sendall(json.dumps(said).encode() + b"\n")
            hello = json.loads(lines.readline(LONGEST) or b"{}")
            for name in ("version", "database"):
                if hello.get(name) != self._hello[name]:
                    raise AwayError(name if name in hello else "away")
            while line := lines.readline(LONGEST):
                said = json.loads(line)
                if "refused" in said:
                    raise RefusedError(said["refused"])
                yield said["answer"]
        except (OSError, ValueError, KeyError) as exc:
            raise AwayError from exc
        raise AwayError


class _Opened:
    def __init__(self, path: Path):
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._path = path

    def __enter__(self) -> tuple[socket.socket, BinaryIO]:
        try:
            self._socket.settimeout(WITHIN)
            self._socket.connect(str(self._path))
        except OSError as exc:
            self._socket.close()
            raise AwayError from exc
        self._lines = self._socket.makefile("rb")
        return self._socket, self._lines

    def __exit__(self, *_: object) -> None:
        with suppress(OSError):
            self._lines.close()
        self._socket.close()
