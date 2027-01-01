"""The third part of `orylunex service`, which runs what the web starts on this machine. It is stopped before the
others, as its teams need them to end well, and started after them."""

import sys
import time
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

from orylunex import config, config_file
from orylunex.background.system import ORBIT, Manager, ServiceError, Unit
from orylunex.core.db import Database, DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.files import private_file, private_folder, take
from orylunex.core.machine import is_this_machine
from orylunex.core.orbit_config import WORKSPACES
from orylunex.manager.server import CannotListenError, check_place
from orylunex.orbit.wire import AwayError, Wire, mark_of, socket_path
from orylunex.runner.state import locks_folder
from orylunex.service_parts import UNSEEN, program
from orylunex.services import build_services

ORBIT_FAILED = 4
"""The exit code when only this part does not run."""
ANSWERS_WITHIN = 30.0
EXPOSED = (
    "The web app listens on a network. Whoever signs in there as an admin can start orbit, and with it run commands on"
    " this machine as you."
)


def answers(db: Path) -> str:
    """Empty when it does; else why not."""
    try:
        Wire(socket_path(), version("orylunex"), db).ask("state", project=0)
    except AwayError as exc:
        if exc.code == "version":
            return "The orbit service is of another version: orylunex service restart"
        if exc.code == "database":
            return "The orbit service works on another database"
        return "The orbit service does not answer: orylunex service logs says why"
    return ""


def check_socket() -> None:
    try:
        check_place(socket_path())
    except CannotListenError as exc:
        raise ServiceError(f"{exc}. Nothing was changed") from None


def say_stop(orbit: Manager) -> None:
    if orbit.pid() is not None:
        print("Stopping orbit. Its sessions have 30 seconds to commit...", flush=True)


def add(orbit: Manager, db: Path) -> int:
    """Writes the stopped part, with the mark that lets the web ask for it, and starts it."""
    orbit.write(Unit(program(), db, UNSEEN, ORBIT))
    private_folder(socket_path().parent)
    private_file(mark_of(socket_path()))
    code = start(orbit, db)
    if not is_this_machine(config.web_host(config_file.read(db).values)):
        print(f"\n{EXPOSED}")
    return code


def start(orbit: Manager, db: Path) -> int:
    try:
        orbit.stop()  # launchd may still hold one that waits for its next try
        orbit.start()
    except ServiceError as exc:
        print(f"Error: orbit: {exc}", file=sys.stderr)
        return ORBIT_FAILED
    end = time.monotonic() + ANSWERS_WITHIN
    while why := answers(db):
        if orbit.pid() is None or time.monotonic() > end:
            print(f"Error: {why}. Its last lines:\n\n{orbit.last_lines().rstrip()}", file=sys.stderr)
            return ORBIT_FAILED
        time.sleep(0.2)
    print("Orbit runs in the background: it is started and stopped in each project, on the web", flush=True)
    return 0


def turn_off(db: Path) -> None:
    """Once the part is removed: nothing starts by itself when it is installed again."""
    mark_of(socket_path()).unlink(missing_ok=True)
    try:
        with closing(Database.open_existing(db, write=True)) as database:
            orbits = build_services(database, config.files_dir(db)).orbit
            for each in orbits.orbits():
                if each.wanted:
                    orbits.stop(each.project_id)
    except (DatabaseNotReadyError, IncompatibleDatabaseError):
        return
    if Path(WORKSPACES).expanduser().exists():
        print(f"The code of the teams stays in {WORKSPACES}: what nobody merged or cloned is nowhere else")


def teams_at_work() -> str:
    """Why nothing here can be replaced now: orbit works, started on the web or in a terminal. Empty when none does."""
    held = [lock.name.rpartition("_")[0] for lock in sorted(locks_folder().glob("*.lock")) if is_held(lock)]
    if not held:
        return ""
    names = ", ".join(dict.fromkeys(filter(None, held)))
    return (
        f"Orbit runs{f' for {names}' if names else ''}. Stop it in its project on the web, or with Ctrl-C in its"
        " terminal, then run this again"
    )


def is_held(lock: Path) -> bool:
    if not lock.exists():
        return False
    try:
        held = take(lock)
    except BlockingIOError:
        return True
    if held is not None:
        held.close()
    return False
