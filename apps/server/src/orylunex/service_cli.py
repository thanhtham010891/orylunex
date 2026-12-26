"""`orylunex service`: the web app in the background, kept alive by the system (background/)."""

import argparse
import http.client
import ipaddress
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from orylunex import config, config_file
from orylunex.background.launchd import Launchd
from orylunex.background.system import RETRY_SECONDS, Manager, ServiceError, Unit, environment
from orylunex.background.systemd import Systemd
from orylunex.config_cli import choose_database
from orylunex.core.files import lock_of, take, why_no_database

ANSWER_WITHIN = 30.0  # seconds to wait for the first answer
STARTED_WITHIN = 3.0  # seconds to wait for a process at all

# What a session may hold: the service reads config.toml, and its --db.
UNSEEN = ("ORYLUNEX_DB", "ORYLUNEX_TOKEN", *(setting.variable for setting in config_file.SETTINGS))

NONE = "there is no service. To make one: orylunex service install"


def add_service_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    service = sub.add_parser(
        "service",
        help="Run the web app in the background, with launchd on macOS and systemd on Linux: they start it by"
        " themselves, and again after a crash",
    )
    commands = service.add_subparsers(dest="service_command", metavar="COMMAND", required=True)

    def add(name: str, about: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=about, description=about)

    add("install", "Start orylunex serve in the background, now and from now on, with the settings of config.toml")
    add("status", "Whether it runs, where, and on which database (exit code 1: it does not run)")
    add("start", "Start it again after a stop")
    add("stop", "Stop it until the next start, or until you log in or the machine starts")
    add("restart", "Restart it, after a change of config.toml or an upgrade")
    logs = add("logs", "Show the last 100 lines of its log")
    logs.add_argument("-f", "--follow", action="store_true", help="Go on with what comes, until Ctrl-C")
    add("uninstall", "Stop it and remove it. The data, config.toml and the log stay")


def run_service_command(args: argparse.Namespace) -> int:
    try:
        manager = system_manager()
        manager.check()
        return COMMANDS[args.service_command](args, manager)
    except ServiceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. How the service is now: orylunex service status", file=sys.stderr)
        return 130


def system_manager() -> Manager:
    name = platform.system()
    if name == "Darwin":
        return Launchd()
    if name == "Linux":
        return Systemd()
    raise ServiceError("orylunex service works on macOS and Linux only. Use orylunex serve instead")


def install(args: argparse.Namespace, manager: Manager) -> int:
    choose_database(args)
    db = whole(args.db)
    refused = why_no_database(db)
    if refused is not None:
        raise ServiceError(refused)
    present = manager.installed()
    if present is not None and present.db != db:
        raise ServiceError(
            f"the service runs {present.db} already. To run {db} instead: orylunex service uninstall first"
        )
    file = config_file.read(db)
    check_variables(file, db)
    unit = Unit(program(), db, UNSEEN)
    if manager.pid() is None:
        check_free(file, db)
    manager.write(unit)  # refused by some systems, for the characters in a path: what runs then goes on
    manager.stop()
    launch(manager, file, "Orylunex runs in the background")
    print(f"Database: {db}\nCommand:  {unit.program}")
    print(manager.starting())
    print(f"\nThe first time, choose the admin's name and password:  orylunex{named(db)} account setup")
    return 0


def start(args: argparse.Namespace, manager: Manager) -> int:
    db = installed(args, manager).db
    file = config_file.read(db)
    if manager.pid() is not None:
        print("It runs already. After a change of config.toml: orylunex service restart")
        return 0
    check_free(file, db)
    manager.stop()  # launchd may still hold one that waits for its next try
    launch(manager, file, "Orylunex runs in the background")
    return 0


def restart(args: argparse.Namespace, manager: Manager) -> int:
    db = installed(args, manager).db
    file = config_file.read(db)  # a mistake is said here, and what runs goes on
    manager.stop()
    launch(manager, file, "Orylunex restarted")
    return 0


def stop(args: argparse.Namespace, manager: Manager) -> int:
    installed(args, manager)
    manager.stop()
    print("Orylunex is stopped. To start it: orylunex service start")
    return 0


def status(args: argparse.Namespace, manager: Manager) -> int:
    db = installed(args, manager).db
    pid = manager.pid()
    state = "stopped" if pid is None else f"running, process {pid}"
    if pid is None and manager.retrying():
        state = f"failed: the system tries again every {RETRY_SECONDS} seconds. orylunex service logs says why"
    print(f"Service   {state}")
    try:
        print(f"Address   {address(config_file.read(db))}")
    except config.SettingError as exc:
        print(f"Address   unknown: {exc}")
    print(f"Database  {db}\nFile      {manager.file}\n{manager.starting()}")
    return 1 if pid is None else 0


def logs(args: argparse.Namespace, manager: Manager) -> int:
    installed(args, manager)
    try:
        return subprocess.run(manager.logs_command(follow=args.follow), check=False, env=environment()).returncode
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        raise ServiceError(f"the log cannot be shown: {exc.strerror}") from None


def uninstall(args: argparse.Namespace, manager: Manager) -> int:
    if manager.installed() is None:
        if manager.pid() is None:
            print("There is no service.")
            return 0
        manager.remove()  # its file is gone, and it goes on
        print("The service is removed. The data stays")
        return 0
    db = installed(args, manager).db
    manager.remove()
    print(f"The service is removed. The data stays: {db}")
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace, Manager], int]] = {
    "install": install,
    "start": start,
    "restart": restart,
    "stop": stop,
    "status": status,
    "logs": logs,
    "uninstall": uninstall,
}


def installed(args: argparse.Namespace, manager: Manager) -> Unit:
    """The service there is. Its database is the one it was made for, whatever ORYLUNEX_DB says now."""
    unit = manager.installed()
    if unit is None:
        raise ServiceError(NONE)
    if args.db is not None and whole(args.db) != unit.db:
        raise ServiceError(f"the service runs {unit.db}, not {whole(args.db)}")
    return unit


def named(db: Path) -> str:
    """The option that names `db`, for a command to type; none for the default."""
    return "" if db == config.default_db() else f" --db {shlex.quote(str(db))}"


def whole(path: Path) -> Path:
    """From the root, without `..`; a link is not followed."""
    try:
        return Path(os.path.abspath(path))
    except FileNotFoundError:
        raise ServiceError("the current folder does not exist any more: go to another one") from None


def address(file: config_file.ConfigFile) -> str:
    return config.web_address(file.values)


def program() -> Path:
    """The command as it was started, its link not followed; else the one of the PATH."""
    started = whole(Path(sys.argv[0]))
    parts = started.parts
    of_pipx_run = "pipx" in parts and "venvs" not in parts
    if of_pipx_run or any(re.fullmatch(r"(archive|environments)-v\d+", part) for part in parts):
        raise ServiceError(
            "uvx and pipx run keep the command for a while only. Install Orylunex first: the README says how"
        )
    if started.name == "orylunex" and os.access(started, os.X_OK):
        return started
    found = shutil.which("orylunex")
    if found is None:
        raise ServiceError("the command orylunex is not found: type its full path")
    return whole(Path(found))


def check_variables(file: config_file.ConfigFile, db: Path) -> None:
    """Refuses variables of this terminal that say something else than the file: the service does not see them, and
    could, for example, look for the attachments in another folder."""
    lines = []
    for setting in config_file.SETTINGS:
        here = setting.read(os.environ, db)
        if not os.environ.get(setting.variable, "").strip():
            continue
        if isinstance(here, Path):
            here = here.absolute()
        if plain(here) != plain(setting.read(file.values, db)):
            value = list(here) if isinstance(here, tuple) else str(here) if isinstance(here, Path) else here
            lines.append(f"  {setting.key} = {json.dumps(value, ensure_ascii=False)}")
    if lines:
        folder = "" if file.path.parent.is_dir() else " (make its folder first)"
        raise ServiceError(
            f"the service would not see the ORYLUNEX_ variables of this terminal. In {file.path}{folder},"
            " write these lines, in place of those with the same name, then run this again:\n" + "\n".join(lines)
        )


def plain(value: object) -> object:
    """Names and addresses as they are compared, however they are written."""
    if isinstance(value, tuple):
        return frozenset(plain(name) for name in value)
    if not isinstance(value, str):
        return value
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return value.lower()


def check_free(file: config_file.ConfigFile, db: Path) -> None:
    """Raises when `orylunex serve` could not start now. Changes nothing."""
    taken = address_problem(file)
    if taken is not None:
        raise ServiceError(f"{taken}. If Orylunex runs there already, stop it first. Nothing was changed")
    lock = lock_of(db)
    if not lock.exists():
        return
    try:
        held = take(lock)
    except BlockingIOError:
        raise ServiceError(f"Orylunex serves {db} already. Stop that one first. Nothing was changed") from None
    if held is not None:
        held.close()


def address_problem(file: config_file.ConfigFile) -> str | None:
    from orylunex.core import serving

    port = config.web_port(file.values)
    # On macOS, another program can hold this machine's own address beside one that listens on every network.
    for host in dict.fromkeys((config.web_host(file.values), config.local_host(file.values))):
        try:
            serving.check_address(host, port)
        except OSError as exc:
            return f"cannot listen on {host}, port {port}: {serving.why_not(exc)}"
    return None


def launch(manager: Manager, file: config_file.ConfigFile, done: str) -> None:
    """Starts the stopped service, waits until it answers, and says so with `done`."""
    taken = address_problem(file)  # another program that answers there must not pass for this one
    try:
        manager.start()
    except ServiceError as exc:
        raise ServiceError(f"{exc}\nOrylunex is stopped now. To try again: orylunex service start") from None
    if taken is not None:
        raise ServiceError(f"{taken}. The service tries again every {RETRY_SECONDS} seconds")
    begun = time.monotonic()
    first = None
    while (waited := time.monotonic() - begun) < ANSWER_WITHIN:
        pid = manager.pid()
        first = first or pid
        if pid != first or (pid is None and waited > STARTED_WITHIN):
            raise ServiceError(
                f"Orylunex did not stay up. The system tries again every {RETRY_SECONDS} seconds; orylunex service"
                f" uninstall ends that. Its last lines:\n\n{manager.last_lines().rstrip()}"
            )
        if pid is not None and answers(file):
            print(f"{done}: {address(file)}")
            return
        time.sleep(0.2)
    print(f"Orylunex runs, but does not answer yet at {address(file)}: a large database may still be upgrading. See")
    print("orylunex service logs")


def answers(file: config_file.ConfigFile) -> bool:
    address = config.web_address(file.values).removeprefix("http://")
    connection = http.client.HTTPConnection(address, timeout=2)
    try:
        connection.request("GET", "/")
        return connection.getresponse().status < 500
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()
