"""A service of a user on macOS: a LaunchAgent, which runs while its user is logged in."""

import os
import plistlib
import re
import time
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from xml.parsers.expat import ExpatError

from orylunex.background.system import (
    RETRY_SECONDS,
    WEB,
    Part,
    ServiceError,
    Unit,
    ask,
    not_ours,
    read_file,
    remove_file,
    tell,
    write_file,
)

MAX_LOG_BYTES = 10 * 1024 * 1024
STOP_WITHIN = 10  # seconds after those a part has to end
NOT_FOUND = 113  # launchctl print, of a service that is not loaded


def log_of(part: Part) -> Path:
    return Path.home() / "Library" / "Logs" / f"{part.name}.log"


class Launchd:
    def __init__(self, part: Part = WEB) -> None:
        self.part = part
        self.label = f"local.{part.name.replace('-', '.')}"
        self.file = Path.home() / "Library" / "LaunchAgents" / f"{self.label}.plist"
        self.log = log_of(part)
        self.domain = f"gui/{os.getuid()}"
        self.target = f"{self.domain}/{self.label}"

    def check(self) -> None:
        if ask("launchctl", "print", self.domain).returncode != 0:
            raise ServiceError(
                "macOS runs this service only while you are logged in on the Mac itself, and you are not: log in there,"
                " then run this again, without sudo"
            )

    def installed(self) -> Unit | None:
        content = read_file(self.file)
        if content is None:
            return None
        try:
            unit = Unit.of(plistlib.loads(content)["ProgramArguments"], self.part)
        except (plistlib.InvalidFileException, ExpatError, ValueError, KeyError, TypeError):
            unit = None
        if unit is None:
            raise not_ours(self.file)
        return unit

    def write(self, unit: Unit) -> None:
        unit.check()
        log = str(self.log)
        content = {
            "Label": self.label,
            "ProgramArguments": unit.arguments,
            "EnvironmentVariables": {"PATH": unit.search_path} | dict.fromkeys(unit.unseen, ""),
            "RunAtLoad": True,
            "KeepAlive": True,  # `stop` takes it out of launchd
            "ThrottleInterval": RETRY_SECONDS,
            "ExitTimeOut": self.part.stops_within,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
        if self.part.works:
            content["ProcessType"] = "Interactive"
        write_file(self.file, plistlib.dumps(content))

    def start(self) -> None:
        self._make_room()
        ask("launchctl", "enable", self.target)  # launchd starts none that was turned off
        try:
            tell("launchctl", "bootstrap", self.domain, str(self.file))
        except ServiceError as exc:
            raise ServiceError(
                f"{exc}. Look whether macOS has Orylunex turned off, in System Settings > General > Login Items"
            ) from None

    def _make_room(self) -> None:
        """launchd never shortens a log, and each request writes a line in it. A log that cannot be moved grows on: that
        is no reason to leave the server stopped."""
        with suppress(OSError):
            self.log.parent.mkdir(parents=True, exist_ok=True)
            if self.log.is_file() and self.log.stat().st_size > MAX_LOG_BYTES:
                self.log.replace(self.log.with_name(f"{self.log.name}.1"))

    def _loaded(self) -> bool:
        return self._printed() is not None

    def _printed(self) -> str | None:
        """What launchd says of the service; None when it is not loaded. Any other refusal is no such answer: a server
        that still runs must not be called stopped."""
        done = ask("launchctl", "print", self.target)
        if done.returncode == NOT_FOUND:
            return None
        if done.returncode != 0:
            raise ServiceError(f"launchd does not say whether the service runs: {done.stderr.strip()}")
        return done.stdout

    def stop(self) -> None:
        """Out of launchd until the next `start` or login: it would start again a process that is only killed."""
        if not self._loaded():
            return
        refused = ask("launchctl", "bootout", self.target)
        until = time.monotonic() + self.part.stops_within + STOP_WITHIN  # it may return before the process has ended
        while self._loaded():
            if time.monotonic() > until:
                raise ServiceError(f"launchctl bootout did not stop {self.label}: {refused.stderr.strip()}")
            time.sleep(0.1)

    def pid(self) -> int | None:
        found = re.search(r"^\s*pid = (\d+)$", self._printed() or "", re.MULTILINE)
        return int(found[1]) if found else None

    def retrying(self) -> bool:
        return self._loaded() and self.pid() is None

    def remove(self) -> None:
        self.stop()
        remove_file(self.file)

    def last_lines(self) -> str:
        done = ask("tail", "-n", "20", str(self.log))
        return done.stdout or done.stderr

    def logs_command(self, parts: Sequence[Part], *, follow: bool) -> list[str]:
        logs = [str(log) for log in map(log_of, parts) if log.is_file()]
        if not logs:
            raise ServiceError(f"there is no log yet at {log_of(parts[0])}")
        return ["tail", "-n", "100", *(["-F"] if follow else []), *logs]

    def starting(self) -> str:
        return "It starts when you log in to this Mac."
