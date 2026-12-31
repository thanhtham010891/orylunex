"""`orylunex orbits`: the program that runs the orbits started on the web. `orylunex service` keeps it in the
background, and nobody types it."""

import argparse
import logging
import signal
import sys
import threading
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path

from orylunex import config
from orylunex.backups.folder import folders_elsewhere
from orylunex.core.db import Database, DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.files import mcp_lock_of, take
from orylunex.manager.manager import Manager, Orylunex
from orylunex.manager.server import CannotListenError, Server
from orylunex.orbit.wire import socket_path
from orylunex.services import build_services


def add_orbits_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    sub.add_parser("orbits", description="Runs the orbits that are started on the web. The service does it")
    before = sub.add_parser("orbit", description="Orbit is started on the web now")  # what was typed up to 0.2.4
    before.add_argument("-f", "--file", help=argparse.SUPPRESS)
    before.add_argument("--status", action="store_true", help=argparse.SUPPRESS)


def say_where_orbit_is() -> int:
    print(
        "Orbit is started on the web now. An admin opens a project there, then Orbit in its settings:"
        f" {config.web_address()}\n"
        "It runs in the background on this machine. To install that, once: orylunex service install --orbit",
        file=sys.stderr,
    )
    return 1


def run_orbits_command(args: argparse.Namespace) -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s: %(message)s")
    asked = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: asked.set())
    try:
        lock = take(mcp_lock_of(args.db), shared=True) if args.db.is_file() else None
    except BlockingIOError:
        return _refused(f"{args.db} is being replaced now")
    with lock or nullcontext():
        try:
            db = Database.open_existing(args.db, write=True)
        except (DatabaseNotReadyError, IncompatibleDatabaseError) as exc:
            return _refused(str(exc))
        try:
            return _run(args.db, db, asked)
        except CannotListenError as exc:
            return _refused(str(exc))
        finally:
            db.close()


def _refused(why: str) -> int:
    print(f"Error: {why}", file=sys.stderr)
    return 1


def _run(path: Path, db: Database, asked: threading.Event) -> int:
    files = config.files_dir(path)
    s = build_services(db, files)
    own = [str(path.resolve().parent), str(files.resolve())]
    of = Orylunex(
        s.orbit,
        s.orbit_questions,
        s.projects,
        s.actors,
        s.callers,
        server=config.address_of(config.mcp_host(), config.mcp_port()),
        folders=lambda: list(dict.fromkeys([*own, *folders_elsewhere(path)])),
        socket=socket_path(),
    )
    manager = Manager(of, most=config.orbit_sessions())
    server = Server(socket_path(), version("orylunex"), path, manager.answer, manager.follow)
    try:
        manager.go_on()
        server.serve()
        asked.wait()
    finally:
        manager.close()
        server.close()
    return 0
