"""The service of a user on macOS: a LaunchAgent, which runs while its user is logged in."""

import os
import plistlib
import re
import time
from contextlib import suppress
from pathlib import Path
from xml.parsers.expat import ExpatError

from orylunex.background.system import (
    RETRY_SECONDS,
    ServiceError,
    Unit,
    ask,
    not_ours,
    read_file,
    tell,
    write_file,
)

LABEL = "local.orylunex"
MAX_LOG_BYTES = 10 * 1024 * 1024
EXIT_WITHIN = (
    20  # seconds, then launchd kills it. Its default of 5 is less than `serve` gives the requests on their way
)
STOP_WITHIN = EXIT_WITHIN + 10
NOT_FOUND = 113  # launchctl print, of a service that is not loaded


class Launchd:
    def __init__(self) -> None:
        self.file = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        self.log = Path.home() / "Library" / "Logs" / "orylunex.log"
        self.domain = f"gui/{os.getuid()}"
        self.target = f"{self.domain}/{LABEL}"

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
            unit = Unit.of(plistlib.loads(content)["ProgramArguments"])
        except (plistlib.InvalidFileException, ExpatError, ValueError, KeyError, TypeError):
            unit = None
        if unit is None:
            raise not_ours(self.file)
        return unit

    def write(self, unit: Unit) -> None:
        unit.check()
        log = str(self.log)
        content = {
            "Label": LABEL,
            "ProgramArguments": unit.arguments,
            "EnvironmentVariables": {"PATH": unit.search_path} | dict.fromkeys(unit.unseen, ""),
            "RunAtLoad": True,
            "KeepAlive": True,  # `stop` takes it out of launchd
            "ThrottleInterval": RETRY_SECONDS,
            "ExitTimeOut": EXIT_WITHIN,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
        write_file(self.file, plistlib.dumps(content))

    def start(self) -> None:
        self._make_room()
        ask("launchctl", "enable", self.target)  # launchd starts none that was turned off
        tell("launchctl", "bootstrap", self.domain, str(self.file))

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
        until = time.monotonic() + STOP_WITHIN  # it may return before the process has ended
        while self._loaded():
            if time.monotonic() > until:
                raise ServiceError(f"launchctl bootout did not stop {LABEL}: {refused.stderr.strip()}")
            time.sleep(0.1)

    def pid(self) -> int | None:
        found = re.search(r"^\s*pid = (\d+)$", self._printed() or "", re.MULTILINE)
        return int(found[1]) if found else None

    def retrying(self) -> bool:
        return self._loaded() and self.pid() is None

    def remove(self) -> None:
        self.stop()
        self.file.unlink(missing_ok=True)

    def last_lines(self) -> str:
        done = ask("tail", "-n", "20", str(self.log))
        return done.stdout or done.stderr

    def logs_command(self, *, follow: bool) -> list[str]:
        if not self.log.is_file():
            raise ServiceError(f"there is no log yet at {self.log}")
        return ["tail", "-n", "100", *(["-F"] if follow else []), str(self.log)]

    def starting(self) -> str:
        return "It starts when you log in to this Mac."
