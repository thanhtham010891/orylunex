"""`orylunex service`: the web app in the background, and the MCP server when it is wanted, kept alive by the system
(background/). What the two have of their own is in service_parts.py."""

import argparse
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import closing, suppress
from pathlib import Path

from orylunex import config_file
from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.repository import ActorRepository
from orylunex.background.system import (
    MCP,
    ORBIT,
    WEB,
    Manager,
    ServiceError,
    Unit,
    environment,
)
from orylunex.config_cli import choose_database
from orylunex.core.db import Database, DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.files import why_no_database
from orylunex.core.text import in_columns
from orylunex.service_orbit import add as add_orbit
from orylunex.service_orbit import answers as orbit_answers
from orylunex.service_orbit import check_socket, say_stop, turn_off
from orylunex.service_orbit import start as start_orbit
from orylunex.service_parts import (
    NAMES,
    UNSEEN,
    Service,
    address,
    check_apart,
    check_free,
    check_package,
    check_variables,
    is_mcp_server,
    launch,
    named,
    no_answer,
    program,
    system_manager,
    whole,
)
from orylunex.service_status import (
    Installed,
    add_mcp,
    check_named,
    how_to_add_mcp,
    how_to_add_orbit,
    installed,
    is_there,
    runs,
    status,
)

MCP_FAILED = 3
"""The exit code when the web app runs and only the MCP server does not. `orylunex upgrade` reads it."""


def add_service_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    service = sub.add_parser(
        "service",
        help="Run the web app in the background, and the MCP server and the teams of AI agents if you want, with"
        " launchd on macOS and systemd on Linux: they start them by themselves, and again after a crash",
    )
    commands = service.add_subparsers(dest="service_command", metavar="COMMAND", required=True)

    def add(name: str, about: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=about, description=about)

    install = add(
        "install", "Start orylunex serve in the background, now and from now on, with the settings of config.toml"
    )
    install.add_argument(
        "--mcp",
        action="store_true",
        help="Run the MCP server in the background too, which AI agents use. One that is there already is kept, also"
        " without this option",
    )
    install.add_argument(
        "--orbit",
        action="store_true",
        help="Run what a team of AI agents needs in the background too, with the MCP server: an admin starts and stops"
        " the team of a project on its page Orbit. One that is there already is kept, also without this option",
    )
    add(
        "status",
        "What runs, where, and on which database (exit code 1: something installed does not run or answer)",
    )
    add("start", "Start again what does not run")
    add("stop", "Stop everything until the next start, or until you log in or the machine starts")
    add("restart", "Restart everything, after a change of config.toml or an upgrade")
    logs = add("logs", "Show the last lines of the log")
    logs.add_argument("-f", "--follow", action="store_true", help="Go on with what comes, until Ctrl-C")
    add("uninstall", "Stop everything and remove it, the MCP server too. The data, config.toml and the log stay")


def run_service_command(args: argparse.Namespace) -> int:
    try:
        web, mcp, orbit = system_manager(WEB), system_manager(MCP), system_manager(ORBIT)
        for manager in (web, mcp, orbit):
            manager.check()
        return COMMANDS[args.service_command](args, web, mcp, orbit)
    except ServiceError as exc:
        say_error(exc)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. How the service is now: orylunex service status", file=sys.stderr)
        return 130


def say_error(exc: ServiceError) -> None:
    print(f"Error: {exc}", file=sys.stderr)


def install(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    if args.orbit:
        args.mcp = True  # its teams ask the MCP server for their work
        check_socket()
    has_orbit = is_there(orbit, other=args.orbit)
    code = install_two(args, web, mcp, [orbit] if has_orbit else [])
    if has_orbit or args.orbit:
        return add_orbit(orbit, whole(args.db)) or code
    return code


def install_two(args: argparse.Namespace, web: Manager, mcp: Manager, also: list[Manager]) -> int:
    """`also`: what stops with them, and starts again after them."""
    choose_database(args)
    db = whole(args.db)
    refused = why_no_database(db)
    if refused is not None:
        raise ServiceError(refused)
    present = web.installed()
    if present is not None and present.db != db:
        raise ServiceError(
            f"the service runs {present.db} already. To run {db} instead: orylunex service uninstall first"
        )
    has_mcp = is_there(mcp, other=args.mcp)
    file = config_file.read(db)
    check_variables(file, db)
    command = program()
    app = Service(web, Unit(command, db, UNSEEN), file)
    agents = Service(mcp, Unit(command, db, UNSEEN, MCP), file)
    in_terminal = args.mcp and not has_mcp and is_mcp_server(file)
    adds = args.mcp and not has_mcp and not in_terminal
    try:
        if adds or has_mcp:
            check_apart(file)
        if adds:
            check_package()
            check_free(agents)
        if web.pid() is None:
            check_free(app)
    except ServiceError as exc:
        raise ServiceError(f"{exc}. Nothing was changed") from None
    try:
        web.write(app.unit)  # refused by some systems, for the characters in a path
        if has_mcp:
            mcp.write(agents.unit)
    except ServiceError as exc:
        raise ServiceError(f"{exc}. What runs goes on" if runs(web) or runs(mcp) else str(exc)) from None
    stop_to_start([web, *([mcp] if has_mcp else []), *also])
    failed = None
    try:
        answers = started(app, "Orylunex runs in the background")
    except (ServiceError, KeyboardInterrupt) as exc:
        if has_mcp:
            start_later(agents)
        start_quietly(also)
        if adds and isinstance(exc, ServiceError):
            raise ServiceError(f"{exc}\n\nThe MCP server was not added. Once Orylunex runs: {add_mcp(db)}") from None
        raise
    if adds or has_mcp:
        try:
            if adds:
                mcp.write(agents.unit)
            start_mcp(agents, "The MCP server runs in the background", wait=answers)
        except ServiceError as exc:
            failed = exc
    print(f"\n{in_columns([('Database', str(db)), ('Command', str(command))])}\n\n{web.starting()}")
    if has_mcp and args.mcp:
        print("\nThe MCP server was in the background already. It is kept.")
    if in_terminal:
        print(f"\nAn MCP server runs already at {address(MCP, file)}, so none was added. To have it in the background,")
        print(f"stop that one in its terminal, then type again:  {add_mcp(db)}")
    if not (args.mcp or has_mcp):
        print(how_to_add_mcp(db))
    if not (args.orbit or also):
        print(how_to_add_orbit(db))
    if present is None and not has_admin(db):
        print(f"\nThe first time, choose the admin's name and password:  orylunex{named(db)} account setup")
    if failed is not None:
        return mcp_failed(failed)
    return 0


def has_admin(db: Path) -> bool:
    """False also when it cannot be told: orylunex account setup says it then."""
    try:
        with closing(Database.open_existing(db, write=False)) as database:
            return AccountService(AccountRepository(database), ActorRepository(database)).is_set_up()
    except (DatabaseNotReadyError, IncompatibleDatabaseError, sqlite3.Error, OSError):
        return False


def start(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    code = start_two(args, web, mcp)
    unit = orbit.installed() if is_there(orbit) else None
    if unit is None and code == 0 and (app := web.installed()) is not None:
        print(how_to_add_orbit(app.db))
    if unit is None or (orbit.pid() is not None and not orbit_answers(unit.db)):
        return code
    failed = start_orbit(orbit, unit.db)  # also without the MCP server: it waits for that
    return code or failed


def start_two(args: argparse.Namespace, web: Manager, mcp: Manager) -> int:
    services = read(installed(args, web, mcp))
    idle = [service for service in services if service.manager.pid() is None]
    if idle and idle[0].part == WEB:
        try:
            check_free(idle[0])
        except ServiceError as exc:
            began = [start_later(agents) for agents in idle[1:]]
            said = "The MCP server was started without it" if any(began) else "Nothing was changed"
            raise ServiceError(f"{exc}. {said}") from None
    for service in idle:
        service.manager.stop()  # launchd may still hold one that waits for its next try
    if not idle:
        silent = [(service.part, note) for service in services if (note := no_answer(service.part, service.file))]
        if silent:
            say_error(ServiceError("\n".join(note for _, note in silent)))
            return MCP_FAILED if silent[0][0] == MCP else 1
        print("It runs already. After a change of config.toml: orylunex service restart")
    code = bring_up(idle, "runs in the background")
    if code == 0 and all(service.part != MCP for service in services):
        print(how_to_add_mcp(services[0].unit.db))
    return code


def restart(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    services = read(installed(args, web, mcp, orbit))  # a mistake in the file is said here, and what runs goes on
    if len(services) > 1:
        check_apart(services[0].file)
    stop_to_start([service.manager for service in services])
    teams = [service for service in services if service.part == ORBIT]
    try:
        code = bring_up(services, "restarted")
    except (ServiceError, KeyboardInterrupt):
        start_quietly([service.manager for service in teams])
        raise
    return max([code, *(start_orbit(service.manager, service.unit.db) for service in teams)])


def stop(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    units = dict(installed(args, web, mcp, orbit))
    there = [manager for manager in (web, mcp, orbit) if is_there(manager)]
    stop_all(there)
    print("Orylunex is stopped. To start it: orylunex service start")
    if len(units) < len(there):
        option = " --orbit" if orbit in there else " --mcp" if mcp in there else ""
        db = next(iter(units.values())).db
        print(f"The file of a part is gone. To have it again: orylunex{named(db)} service install{option}")
    return 0


def logs(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    managers = [manager for manager, _ in installed(args, web, mcp, orbit)]
    command = managers[0].logs_command([manager.part for manager in managers], follow=args.follow)
    try:
        return subprocess.run(command, check=False, env=environment()).returncode
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        raise ServiceError(f"the log cannot be shown: {exc.strerror}") from None


def uninstall(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    """Everything there is, also one whose file is gone and that goes on. One that stays does not keep the other."""
    there: list[tuple[Manager, Unit | None]] = []
    stays = []
    for manager in (orbit, mcp, web):
        try:
            unit = manager.installed()
            if unit is not None or runs(manager):
                there.append((manager, unit))
        except ServiceError as exc:
            stays.append(str(exc))
    dbs = [unit.db for _, unit in reversed(there) if unit is not None]
    if dbs:
        check_named(args, dbs[0])
    removed = []
    for manager, _ in there:
        try:
            if manager is orbit:
                say_stop(orbit)
            manager.remove()
            removed.append(NAMES[manager.part])
        except ServiceError as exc:
            stays.append(f"{NAMES[manager.part]} is still in the background: {exc}")
    if removed:
        data = f"The data stays: {dbs[0]}" if dbs else "The data stays"
        names = ", ".join(reversed(removed)).replace(", The", ", the")
        print(f"Removed from the background: {' and '.join(names.rsplit(', ', 1))}. {data}", flush=True)
    if NAMES[ORBIT] in removed and dbs:
        turn_off(dbs[0])
    if stays:
        raise ServiceError("\n".join(stays))
    if not removed:
        print("There is no service.")
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace, Manager, Manager, Manager], int]] = {
    "install": install,
    "start": start,
    "restart": restart,
    "stop": stop,
    "status": status,
    "logs": logs,
    "uninstall": uninstall,
}


def read(found: Installed) -> list[Service]:
    return [Service(manager, unit, config_file.read(unit.db)) for manager, unit in found]


def stop_all(managers: list[Manager]) -> None:
    """The last first: orbit uses the MCP server, which uses what the web app has. Each is tried, then it raises what
    was refused."""
    refused = []
    for manager in reversed(managers):
        try:
            if manager.part == ORBIT:
                say_stop(manager)
            manager.stop()
        except ServiceError as exc:
            refused.append(str(exc))
    if refused:
        raise ServiceError("\n".join(refused))


def stop_to_start(managers: list[Manager]) -> None:
    """For a new start of them all. When one does not stop, what did is started again."""
    try:
        stop_all(managers)
    except ServiceError:
        for manager in managers:
            with suppress(ServiceError):  # said is why one could not be stopped
                if manager.pid() is None:
                    manager.start()
        raise


def bring_up(services: list[Service], done: str) -> int:
    """Starts these stopped parts, the web app first: it makes the database, and brings it to a new version. When it
    fails, the MCP server is started all the same, and tries by itself until it can work."""
    agents = next((service for service in services if service.part == MCP), None)
    answers = True
    for service in services:
        if service.part == WEB:
            try:
                answers = started(service, f"{NAMES[WEB]} {done}")
            except (ServiceError, KeyboardInterrupt):
                if agents is not None:
                    start_later(agents)
                raise
    if agents is not None:
        try:
            start_mcp(agents, f"{NAMES[MCP]} {done}", wait=answers)
        except ServiceError as exc:
            return mcp_failed(exc)
    return 0


def started(service: Service, done: str) -> bool:
    """Starts a stopped part, waits for it, and says how it went. False: it does not answer yet. What is said here comes
    before a failure that follows, also in the file or pipe of another command."""
    answers = launch(service)
    where = address(service.part, service.file)
    if answers:
        print(f"{done}: {where}", flush=True)
    else:
        why = "a large database may still be upgrading. " if service.part == WEB else ""
        print(f"{NAMES[service.part]} runs, but does not answer yet at {where}: {why}See", flush=True)
        print("orylunex service logs", flush=True)
    return answers


def start_mcp(agents: Service, done: str, *, wait: bool) -> None:
    check_apart(agents.file)  # it could take the address of the web app at the next start of the machine
    if wait:
        started(agents, done)
        return
    agents.manager.start()
    print("The MCP server follows by itself once Orylunex answers. To look: orylunex service status", flush=True)


def start_later(agents: Service) -> bool:
    """Beside a web app that failed, whose failure is what is said. Whether it was started."""
    try:
        check_apart(agents.file)
        agents.manager.stop()  # launchd may still hold one that waits for its next try
        agents.manager.start()
    except ServiceError:
        return False
    return True


def start_quietly(managers: Sequence[Manager]) -> None:
    """Beside something that failed, which is what is said."""
    for manager in managers:
        with suppress(ServiceError):
            manager.start()


def mcp_failed(exc: ServiceError) -> int:
    say_error(exc)
    return MCP_FAILED
