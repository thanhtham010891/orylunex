"""What `orylunex service` has in the system, and how it is: read only."""

import argparse
from contextlib import suppress
from pathlib import Path

from orylunex import config, config_file
from orylunex.background.system import ORBIT, RETRY_SECONDS, WEB, Manager, NotOursError, ServiceError, Unit
from orylunex.core.text import in_columns
from orylunex.service_orbit import answers as orbit_answers
from orylunex.service_parts import NAMES, address, is_mcp_server, named, no_answer, whole

NONE = "there is no service. To make one: orylunex service install"
Installed = list[tuple[Manager, Unit]]
"""The parts there are, the web app first."""


def installed(args: argparse.Namespace, web: Manager, *others: Manager) -> Installed:
    """What there is. Its database is the one it was made for, whatever ORYLUNEX_DB says now. Somebody else's file in
    the place of the MCP server is no reason to leave the web app: `status` and `install --mcp` say it."""
    found = []
    for manager in (web, *others):
        try:
            unit = manager.installed()
        except NotOursError:
            if manager is web:
                raise
            continue
        if unit is not None:
            found.append((manager, unit))
    if not found:
        raise ServiceError(NONE)
    check_named(args, found[0][1].db)
    return found


def check_named(args: argparse.Namespace, db: Path) -> None:
    if args.db is not None and whole(args.db) != db:
        raise ServiceError(f"the service runs {db}, not {whole(args.db)}")


def is_there(manager: Manager, *, other: bool = False) -> bool:
    """Whether this part is in the system, also one whose file is gone and that goes on. Somebody else's file is no
    part; `other`: it is raised."""
    try:
        return manager.installed() is not None or runs(manager)
    except NotOursError:
        if other:
            raise
        return False


def runs(manager: Manager) -> bool:
    return manager.pid() is not None or manager.retrying()


def how_to_add_mcp(db: Path) -> str:
    return f"The MCP server for AI agents can run in the background too, instead of in a terminal: {add_mcp(db)}"


def how_to_add_orbit(db: Path) -> str:
    return (
        "A team of AI agents can work on a project too, started on its page Orbit:"
        f" orylunex{named(db)} service install --orbit"
    )


def add_mcp(db: Path) -> str:
    return f"orylunex{named(db)} service install --mcp"


def status(args: argparse.Namespace, web: Manager, mcp: Manager, orbit: Manager) -> int:
    found = installed(args, web, mcp, orbit)
    units = dict(found)
    first = found[0][1].db
    parts, notes, good = [], [], web in units
    names = {web: "Web app", mcp: "MCP server"} | ({orbit: "Orbit"} if orbit in units else {})
    for manager, name in names.items():
        unit = units.get(manager)
        state, note = state_of(manager, unit) if unit else absent(manager, first)
        parts.append((name, state, "" if unit is None else where(manager, unit)))
        notes += [note] * bool(note)
        good = good and (unit is None or (state.startswith("running") and not note))
        if unit is not None and unit.db != first:
            again = add_mcp(first) if manager is mcp else f"orylunex{named(first)} service install"
            notes.append(f"{NAMES[manager.part]} is on another database, {unit.db}. To give it this one: {again}")
    files = [("File" if i == 0 else "", str(manager.file)) for i, manager in enumerate(units)]
    print(f"{in_columns(parts)}\n\n{in_columns([('Database', str(first)), *files])}\n")
    begins = {manager: manager.starting() for manager in units}
    if len(set(begins.values())) > 1:
        begins = {manager: f"{names[manager]}: {said}" for manager, said in begins.items()}
    print("\n".join(dict.fromkeys([*notes, *begins.values()])))
    return 0 if good else 1


def where(manager: Manager, unit: Unit) -> str:
    if manager.part == ORBIT:
        return ""  # nobody but the web app talks to it
    try:
        return address(manager.part, config_file.read(unit.db))
    except config.SettingError as exc:
        return f"unknown: {exc}"


def state_of(manager: Manager, unit: Unit) -> tuple[str, str]:
    """A word or two for the table, and what there is to say of it below."""
    pid = manager.pid()
    if pid is not None:
        with suppress(config.SettingError):  # said where its address is
            orbit = manager.part == ORBIT
            if note := orbit_answers(unit.db) if orbit else no_answer(manager.part, config_file.read(unit.db)):
                return f"running, process {pid}, no answer", f"{note}."
        return f"running, process {pid}", ""
    if manager.retrying():
        again = f"the system tries again every {RETRY_SECONDS} seconds. orylunex service logs says why"
        return "failed", f"{NAMES[manager.part]} failed: {again}"
    return "stopped", "To start what is stopped: orylunex service start"


def absent(manager: Manager, db: Path) -> tuple[str, str]:
    """The same for a part that is not installed."""
    try:
        if is_there(manager, other=True):
            return "running, file is gone", f"To give it its file again: orylunex{named(db)} service install"
    except NotOursError as exc:
        return "not installed", f"{exc}."
    if manager.part == WEB:
        return "not installed", f"To have the web app in the background: orylunex{named(db)} service install"
    with suppress(config.SettingError):
        if is_mcp_server(config_file.read(db)):
            return "in a terminal", f"To have the MCP server in the background, stop it there, then: {add_mcp(db)}"
    return "not installed", how_to_add_mcp(db)
