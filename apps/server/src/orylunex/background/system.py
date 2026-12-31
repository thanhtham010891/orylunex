"""What launchd and systemd have in common: the services they run, and the commands that reach them."""

import os
import subprocess
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

RETRY_SECONDS = 10
"""Between the end of a process that failed and the next one, for ever: a port taken for a while must not end the
service for good."""


class ServiceError(Exception):
    """Why the service could not be changed or read; the message is for the person."""


class NotOursError(ServiceError):
    """A file of that name is there, and Orylunex did not make it."""


@dataclass(frozen=True)
class Part:
    """One of the services Orylunex has in the system."""

    name: str
    """Its files and its log are named after it."""
    title: str
    command: tuple[str, ...]
    stops_within: int = 20
    """Seconds the system gives it to end, before it kills it. The 5 of launchd are less than `serve` gives the requests
    on their way."""
    works: bool = False
    """It runs the programs of other people's work: they are not slowed down as what is in the background is, the
    system tells only the part itself to end, and one of them that takes all memory does not end the others."""


WEB = Part("orylunex", "Orylunex", ("serve",))
MCP = Part("orylunex-mcp", "Orylunex, the MCP server for AI agents", ("mcp", "--transport", "http"))
ORBIT = Part("orylunex-orbit", "Orylunex, the teams of orbit", ("orbits",), stops_within=90, works=True)


@dataclass(frozen=True)
class Unit:
    """What a service runs: `program --db db serve`, or the command of another part."""

    program: Path
    """Whole, its link not followed: an upgrade may move what the link leads to."""
    db: Path
    unseen: tuple[str, ...] = field(default=(), compare=False)
    """Variables the service must not take from the session of its user: its settings are in a file."""
    part: Part = WEB

    def check(self) -> None:
        """Raises for a path no service can hold."""
        for path in (str(self.program), str(self.db)):
            if any(ord(c) < 32 or ord(c) == 127 for c in path):
                raise ServiceError(f"a path with a line break or another control character cannot be used: {path!r}")
            try:
                path.encode()
            except UnicodeEncodeError:
                raise ServiceError(f"a path that is not in UTF-8 cannot be used: {path!r}") from None

    @property
    def arguments(self) -> list[str]:
        return [str(self.program), "--db", str(self.db), *self.part.command]

    @property
    def search_path(self) -> str:
        """The PATH of the service, with the folder of the command: the settings shown for an agent name it."""
        return f"{self.program.parent}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

    @classmethod
    def of(cls, arguments: list[str], part: Part = WEB) -> "Unit | None":
        """The one with these arguments; None when no `Unit` of that part has them."""
        if len(arguments) < 4 or arguments[1] != "--db" or tuple(arguments[3:]) != part.command:
            return None
        return cls(Path(arguments[0]), Path(arguments[2]), part=part)


class Manager(Protocol):
    """The part of the system that runs one service. Every method raises ServiceError when the system refuses."""

    part: Part
    file: Path
    """Where the service is written."""

    def check(self) -> None:
        """Raises when the services of this user cannot be reached from here."""

    def installed(self) -> Unit | None:
        """None when there is none. ServiceError: the file is one `write` would not have made."""

    def write(self, unit: Unit) -> None:
        """Makes the service, or replaces it, and has it start by itself from now on. One that runs is not touched."""

    def start(self) -> None: ...

    def stop(self) -> None:
        """Returns once the process has ended. Nothing to do when it is stopped."""

    def pid(self) -> int | None:
        """The process that runs now."""

    def retrying(self) -> bool:
        """Whether the last process failed, and the system waits before the next."""

    def remove(self) -> None:
        """Stops the service and removes its file."""

    def last_lines(self) -> str:
        """The end of the log, or why it cannot be shown."""

    def logs_command(self, parts: Sequence[Part], *, follow: bool) -> list[str]:
        """What prints the logs of these parts."""

    def starting(self) -> str:
        """When the system starts the service by itself, for the person."""


def environment() -> dict[str, str]:
    """That of the commands: their words are read, and a user's systemd is found also where nothing says its folder."""
    environ = {**os.environ, "LC_ALL": "C"}
    runtime = Path(f"/run/user/{os.getuid()}")
    if not environ.get("XDG_RUNTIME_DIR") and runtime.is_dir():
        environ["XDG_RUNTIME_DIR"] = str(runtime)
    return environ


def ask(*command: str) -> subprocess.CompletedProcess[str]:
    """Runs a command that may refuse."""
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", check=False, env=environment())
    except OSError as exc:
        return subprocess.CompletedProcess(command, 127, "", f"{command[0]}: {exc.strerror}")


def tell(*command: str) -> None:
    """Runs a command that must succeed."""
    done = ask(*command)
    if done.returncode != 0:
        why = (done.stderr or done.stdout).strip() or f"exit code {done.returncode}"
        raise ServiceError(f"{' '.join(command[:3])} failed: {why}")


def write_file(path: Path, content: bytes) -> None:
    """Whole or not at all: a file cut short would be taken for somebody else's."""
    partial = path.with_name(f".{path.name}.partial")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(content)
        partial.chmod(0o644)  # launchd refuses one that others can write
        partial.replace(path)
    except OSError as exc:
        with suppress(OSError):
            partial.unlink(missing_ok=True)
        raise ServiceError(f"{path} cannot be written: {exc.strerror}") from None


def read_file(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ServiceError(f"{path} cannot be read: {exc.strerror}") from None


def remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise ServiceError(f"{path} cannot be deleted: {exc.strerror}") from None


def not_ours(path: Path) -> NotOursError:
    return NotOursError(
        f"{path} was not made by orylunex service install. Move it away, and stop what it started, first"
    )
