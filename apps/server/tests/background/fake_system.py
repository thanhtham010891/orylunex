"""Stand-ins for launchd and systemd: no command of the system is ever run."""

import re
import subprocess
from pathlib import Path

from orylunex.background.system import MCP, ORBIT, WEB
from orylunex.cli import main


class FakeSystem:
    """Answers launchctl, systemctl, loginctl, journalctl and tail as they would for one service, and hands on what
    names one of the others."""

    def __init__(self, home, part=WEB):
        self.home, self.part = home, part
        self.mcp, self.orbit = (FakeSystem(home, p) if part == WEB else None for p in (MCP, ORBIT))
        self.known = None  # the unit file, as systemd last read it
        self.trying = False
        self.asked: list[str] = []
        self.process: int | None = None  # that of the service
        self.next = 100
        self.loaded = False
        self.reachable = True
        self.crashes = False
        self.lingers_on_request = True
        self.lingers = False
        self.enabled = False
        self.folder = home / ".config"  # that of systemd
        self.in_terminal = False  # an MCP server somebody started by hand
        self.elsewhere = ""  # a unit of the same name, in another folder of systemd

    def run(self, command, **options):
        line = " ".join(command)
        self.asked.append(line)
        named = re.search(r"local\.orylunex\.(mcp|orbit)|orylunex-(mcp|orbit)\.service", line)
        of = getattr(self, named[1] or named[2]) if named and "tail" not in line else self
        code, out = of.answer(line)
        if "daemon-reload" in line:
            self.mcp.answer(line)
            self.orbit.answer(line)
        return subprocess.CompletedProcess(command, code, out, "" if code == 0 else "refused by the test")

    def answer(self, line: str) -> tuple[int, str]:
        if re.search(r"launchctl print gui/\d+$|UnitPath", line):
            folders = f'"{self.folder}/systemd/user.control" /run/user/1/systemd/user.control /etc/systemd/user\n'
            return (0 if self.reachable else 1), folders
        if "FragmentPath" in line:
            return 0, f"{self.elsewhere}\n"
        if "UnitFileState" in line:
            return 0, "enabled\n" if self.enabled else "disabled\n"
        if re.search("--user (enable|disable)", line):
            self.enabled = "enable " in line
        file = service_file(self.home, self.part)
        if "bootstrap" in line and (self.loaded or file is None):
            return 5, ""  # as launchd: "Input/output error"
        if "daemon-reload" in line:
            self.known = file and file.read_text()
        if "--user start" in line and (self.known is None or self.known != file.read_text()):
            return 5, ""
        if "ActiveState" in line:
            return 0, "activating\n" if self.trying else "inactive\n"
        if "launchctl print" in line:
            return (0 if self.loaded else 113), f"\tstate = x\n\tpid = {self.process}\n" if self.process else ""
        if "--property=MainPID" in line:
            return 0, f"{self.process or 0}\n"
        if "bootstrap" in line or "--user start" in line:
            self.loaded = True
            self.next += 1
            self.process = None if self.crashes else self.next
            self.trying = self.crashes
        elif "bootout" in line or "--user stop" in line:
            self.loaded, self.process, self.trying = False, None, False
        elif "enable-linger" in line:
            self.lingers = self.lingers_on_request
        elif line.startswith(("journalctl", "tail")):
            return 0, "the last words\n"
        return 0, ""

    @property
    def changes(self) -> list[str]:
        return [line for line in self.asked if not re.search(r"print|show|journalctl|tail", line)]

    def since(self, count: int) -> list[str]:
        """The changes after the first `count`, the user and the folders left out."""
        told = (re.sub(r"gui/\d+(/local.orylunex(?=\s|$))?|/\S+", "", line) for line in self.changes[count:])
        return [line.split(" enable-linger")[0].strip() for line in told]


def service_file(home: Path, part=WEB) -> Path | None:
    label, name = f"local.{part.name.replace('-', '.')}", part.name
    places = (home / f"Library/LaunchAgents/{label}.plist", home / f".config/systemd/user/{name}.service")
    return next((place for place in places if place.exists()), None)


def service(*args):
    return main(["service", *args])
