"""The service of a user on Linux: a unit of their systemd, which runs without a session only with "linger"."""

import os
import pwd
import re
import shlex
from pathlib import Path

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

NAME = "orylunex.service"
QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')

TEMPLATE = """\
# Made by: orylunex service install, which writes it anew each time.
[Unit]
Description=Orylunex
StartLimitIntervalSec=0

[Service]
ExecStart={command}
Environment={path}
UnsetEnvironment={unseen}
Restart=always
RestartSec={retry}

[Install]
WantedBy=default.target
"""


def quoted(text: str, *, variables: bool = False) -> str:
    """One word of a unit file. `variables`: where systemd replaces $NAME too, which is not so in the path of the
    program and in Environment=."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{escaped.replace("$", "$$") if variables else escaped}"'


def unit_file(unit: Unit) -> str:
    unit.check()
    program, *options = unit.arguments
    if any(c in program for c in "\"'\\"):  # systemd: "Executable name contains special characters"
        raise ServiceError(f"systemd runs no command with a quote or a backslash in its path: {program}")
    return TEMPLATE.format(
        command=" ".join([quoted(program), *(quoted(option, variables=True) for option in options)]),
        path=quoted(f"PATH={unit.search_path}"),
        unseen=" ".join(unit.unseen),
        retry=RETRY_SECONDS,
    )


def unit_of(text: str) -> Unit | None:
    """The unit of a file `unit_file` made."""
    line = re.search(r"^ExecStart=(.*)$", text, re.MULTILINE)
    words = [re.sub(r"\\(.)", r"\1", word).replace("%%", "%") for word in QUOTED.findall(line[1])] if line else []
    return Unit.of([*words[:1], *(word.replace("$$", "$") for word in words[1:])])


class Systemd:
    def __init__(self) -> None:
        self.file = Path.home() / ".config" / "systemd" / "user" / NAME

    def check(self) -> None:
        if not Path("/run/systemd/system").is_dir():
            raise ServiceError(
                "this Linux does not run systemd, which would run the service. Use orylunex serve instead"
            )
        done = ask("systemctl", "--user", "show", "--property=UnitPath", "--value")
        if done.returncode != 0:
            raise ServiceError(
                f"the systemd of {user_name()} cannot be reached ({done.stderr.strip()}). After su or sudo, log in as"
                " that user directly instead, for example over SSH"
            )
        # Where that systemd looks. Neither the variables of this terminal nor those it hands to its services say it.
        folders = [Path(folder) for folder in shlex.split(done.stdout)]
        if not folders or folders[0].name != "user.control":  # the first, beside the one for the user's own files
            raise ServiceError(f"systemd does not say where it looks for services: {done.stdout.strip()}")
        self.file = folders[0].with_name("user") / NAME

    def installed(self) -> Unit | None:
        used = self._shown("FragmentPath", empty=True)  # it may be in another folder of systemd
        if used and os.path.realpath(used) != os.path.realpath(self.file):
            raise not_ours(Path(used))
        content = read_file(self.file)
        if content is None:
            return None
        unit = unit_of(content.decode(errors="replace"))
        if unit is None:
            raise not_ours(self.file)
        return unit

    def write(self, unit: Unit) -> None:
        """Turns linger on too, where the system lets a user do it: else the service ends with the last session."""
        new = not self.file.exists()
        write_file(self.file, unit_file(unit).encode())
        try:
            tell("systemctl", "--user", "daemon-reload")
            tell("systemctl", "--user", "enable", NAME)
        except (ServiceError, KeyboardInterrupt):
            if new:  # half a service, which a later start would take for a whole one
                ask("systemctl", "--user", "disable", NAME)
                self.file.unlink(missing_ok=True)
            raise
        if not lingers(user_name()):
            ask("loginctl", "--no-ask-password", "enable-linger", user_name())

    def start(self) -> None:
        tell("systemctl", "--user", "enable", NAME)  # it may have been disabled since
        tell("systemctl", "--user", "start", NAME)

    def stop(self) -> None:
        tell("systemctl", "--user", "stop", NAME)

    def pid(self) -> int | None:
        return int(self._shown("MainPID")) or None

    def retrying(self) -> bool:
        return self._shown("ActiveState") == "activating"

    def _shown(self, name: str, *, empty: bool = False) -> str:
        """A refusal is no answer: a server that still runs must not be called stopped."""
        done = ask("systemctl", "--user", "show", NAME, f"--property={name}", "--value")
        value = done.stdout.strip()
        if done.returncode != 0 or not (value or empty):
            raise ServiceError(f"systemd does not say how the service is ({name}): {done.stderr.strip()}")
        return value

    def remove(self) -> None:
        ask("systemctl", "--user", "disable", "--now", NAME)  # refused for a file systemd cannot read: it goes too
        if self.pid() is not None:
            raise ServiceError("systemctl did not stop the service: systemctl --user status orylunex says why")
        self.file.unlink(missing_ok=True)
        tell("systemctl", "--user", "daemon-reload")

    def last_lines(self) -> str:
        done = ask("journalctl", "--user-unit", NAME, "--lines=20", "--no-pager", "--output=cat")
        return done.stdout or f"{done.stderr.strip()}\nTo see them: sudo journalctl _SYSTEMD_USER_UNIT={NAME}"

    def logs_command(self, *, follow: bool) -> list[str]:
        shown = ["journalctl", "--user-unit", NAME, "--lines=100"]  # not --user, which shows root nothing
        return [*shown, "--follow" if follow else "--no-pager"]

    def starting(self) -> str:
        name = user_name()
        if self._shown("UnitFileState", empty=True) != "enabled":
            return "It does not start by itself: it was disabled. To change that: orylunex service restart"
        if lingers(name):
            return "It starts with this machine, and goes on when you log out."
        return (
            "It stops when you log out. To keep it running, and start it with this machine:\n"
            f"  sudo loginctl enable-linger {name}"
        )


def user_name() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


def lingers(name: str) -> bool:
    """Read from the file that says so: loginctl shows only the users who are logged in."""
    return Path("/var/lib/systemd/linger", name).exists()
