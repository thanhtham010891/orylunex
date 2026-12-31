"""`orylunex upgrade`: installs the newest release in the place of this one, once a person said yes.

What can fail is tried while Orylunex still runs: the new version is downloaded, installed elsewhere and started there.
Then the service stops, for the copy of the data and an installation that needs no network. Whatever happens after the
stop, the service is started again. From the installation on, this process is the old version, whose files are gone: it
imports nothing more, and leaves the rest to the command of the new one."""

import argparse
import os
import shlex
import shutil
import signal
import sqlite3
import sys
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from types import FrameType

from orylunex import config, config_file
from orylunex.attachments.storage import FileStore
from orylunex.background.system import MCP, ORBIT, WEB, Manager, NotOursError, Part, ServiceError, Unit
from orylunex.backups.before_upgrade import CopyBeforeUpgrade
from orylunex.backups.folder import BackupFolder
from orylunex.backups.models import BackupError
from orylunex.config_cli import choose_settings
from orylunex.core.clock import utcnow
from orylunex.core.db import DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.files import lock_of, mcp_lock_of, opened_elsewhere, take
from orylunex.core.text import in_columns
from orylunex.service_cli import MCP_FAILED
from orylunex.service_orbit import ORBIT_FAILED, is_held, teams_at_work
from orylunex.service_parts import named, system_manager, whole
from orylunex.service_status import runs
from orylunex.upgrade import release as releases
from orylunex.upgrade.installation import Installation, current, run_apart
from orylunex.upgrade.models import ReleaseError, UpgradeError
from orylunex.upgrade.release import Release, changes, parsed

ABOUT = (
    "Install the newest version. It asks first, makes a backup, and starts the service again if it ran. When something"
    " is in the way, it says so and changes nothing"
)
WORK = ".orylunex-upgrade"
SERVED = (
    "Orylunex runs, and not as the service. Stop it where it was started, such as with Ctrl-C in its terminal, then run"
    " this again"
)
USED = (
    "{db} is in use. Stop orylunex mcp in a terminal and close the AI agents that use it, and any other program that"
    " has the database open. Then run this again"
)
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class LeftError(Exception):
    """It was stopped or failed after the service was stopped: how everything is now."""


def add_upgrade_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    upgrade = sub.add_parser("upgrade", help=ABOUT, description=ABOUT)
    upgrade.add_argument(
        "--yes",
        action="store_true",
        help="Do not ask. A version that needs something done first still asks for that",
    )


def run_upgrade_command(args: argparse.Namespace) -> int:
    try:
        return upgrade(args)
    except LeftError as exc:
        say(f"\nError: {exc}")
    except ReleaseError as exc:
        say(f"Error: {exc}. Nothing was changed.\nTo try it by hand, stop Orylunex, then run:")
        say(f"  {Installation.here().by_hand(None)}")
    except (UpgradeError, ServiceError, BackupError, DatabaseNotReadyError, IncompatibleDatabaseError) as exc:
        say(f"Error: {exc}. Nothing was changed.")
    except OSError as exc:
        say(f"Error: {f'{exc.filename}: ' if exc.filename else ''}{exc.strerror}. Nothing was changed.")
    except sqlite3.Error as exc:
        say(f"Error: the database cannot be read ({exc}). Nothing was changed.")
    except EOFError:
        say("\nNo answer could be read, so nothing was changed. Run it in a terminal, or add --yes.")
    except KeyboardInterrupt:
        say("\nNothing was changed.")
    return 1


def say(text: str) -> None:
    """A terminal that was closed must not keep the service from being started again."""
    with suppress(OSError):
        print(text, file=sys.stderr, flush=True)


@dataclass(frozen=True)
class Place:
    """What is upgraded: the installation, and the database that is copied before."""

    installation: Installation
    db: Path
    environ: Mapping[str, str]
    """The settings Orylunex runs with there."""
    runs: tuple[Manager, ...]
    """The services of the system that run, or that it starts again and again: the web app first."""
    parts: frozenset[Part] = frozenset()
    """Those that are services, also when they are stopped."""

    @property
    def copy(self) -> CopyBeforeUpgrade | None:
        """None: there is no database yet."""
        if not self.db.exists():
            return None
        server = config.load(self.db, environ=self.environ)
        folder = BackupFolder(self.db, server.backups_folder, chosen=server.backups_elsewhere)
        return CopyBeforeUpgrade(folder, FileStore(server.files_dir))


def upgrade(args: argparse.Namespace) -> int:
    place = look(args)
    now = current()
    parsed(now)
    with working_folder(place.installation) as folder:
        new = releases.newest()
        if parsed(new) <= parsed(now):
            print(f"Orylunex {now} is installed, and the newest version is {new}. There is nothing to do.")
            if place.parts and not place.runs:
                print("The service is stopped. To start it: orylunex service start")
            return 0
        check_unused(place)
        copy = place.copy
        backups = copy.check() if copy else None
        release = Release(new, folder / "release")
        steps = release.steps_first(now)
        if not agreed(place, now, new, steps, backups, yes=args.yes):
            print("Nothing was changed.")
            return 1
        print(f"\nDownloading Orylunex {new}, and trying it...", flush=True)
        release.download()
        place.installation.try_out(release, folder)
        return Replacement(place, release, now).run()


def look(args: argparse.Namespace) -> Place:
    """What is there, looked at only."""
    installation = Installation.here()
    installation.check()
    (web, unit), (mcp, of_mcp) = there_is(WEB), there_is(MCP)
    environ: Mapping[str, str]
    if unit is None:
        choose_settings(args)
        db, environ = whole(args.db), os.environ
    else:
        if args.db is not None and whole(args.db) != unit.db:
            raise UpgradeError(f"the service runs {unit.db}, not {whole(args.db)}. Run this without --db")
        if not installation.is_run_by(unit.program):
            raise UpgradeError(
                f"the service runs another installation. Upgrade that one: {shlex.quote(str(unit.program))} upgrade"
            )
        db, environ = unit.db, config_file.read(unit.db).values
    if of_mcp is not None and not installation.is_run_by(of_mcp.program):
        raise UpgradeError(
            f"the MCP server in the background is of another installation, {of_mcp.program}. To give it this one:"
            f" orylunex{named(db)} service install"
        )
    if mcp is not None and of_mcp is None and runs(mcp):
        first = "install" if unit else "uninstall"  # writes it again, or ends it
        raise UpgradeError(f"the MCP server runs, and its file is gone. First run orylunex service {first}")
    orbit, of_orbit = there_is(ORBIT)
    if of_orbit is not None and not installation.is_run_by(of_orbit.program):
        raise UpgradeError(f"orbit in the background is of another installation, {of_orbit.program}")
    managers = [m for m, there in ((web, unit), (mcp, of_mcp), (orbit, of_orbit)) if m and there]
    running = tuple(manager for manager in managers if runs(manager))
    return Place(installation, db, environ, running, frozenset(manager.part for manager in managers))


def there_is(part: Part) -> tuple[Manager | None, Unit | None]:
    """None twice also for somebody else's file in the place of the MCP server."""
    manager = reachable_manager(part)
    try:
        return manager, manager.installed() if manager else None
    except NotOursError:
        if part == WEB:
            raise
        return None, None


def reachable_manager(part: Part) -> Manager | None:
    """None: no service can run here. ServiceError: one may, and cannot be asked."""
    try:
        manager = system_manager(part)
    except ServiceError:
        return None
    try:
        manager.check()
    except ServiceError:
        if manager.file.exists():
            raise
        return None
    return manager


def check_unused(place: Place) -> None:
    """Raises when something that runs is in the way."""
    if teams := teams_at_work():
        raise UpgradeError(teams)
    if not place.db.exists():
        return
    ours = {manager.part for manager in place.runs}
    if not ours & {MCP, ORBIT} and is_held(mcp_lock_of(place.db)):  # beside ours, one is seen once ours has stopped
        raise UpgradeError(USED.format(db=place.db))
    if WEB not in ours and is_held(lock_of(place.db)):
        raise UpgradeError(SERVED)
    if not ours and opened_elsewhere(place.db):
        raise UpgradeError(USED.format(db=place.db))


@contextmanager
def working_folder(installation: Installation) -> Iterator[Path]:
    """On the disk of the installations: the new version is started from it, which a folder for temporary files may
    not allow, and its files are not copied twice."""
    where = installation.folder.parent.parent
    if not os.access(where, os.W_OK | os.X_OK):
        where = installation.folder.parent
    try:
        lock = take(where / f"{WORK}.lock")
    except BlockingIOError:
        raise UpgradeError("another orylunex upgrade runs already") from None
    try:
        for left in where.glob(f"{WORK}-*"):  # by one that was killed
            shutil.rmtree(left, ignore_errors=True)
        folder = Path(tempfile.mkdtemp(prefix=f"{WORK}-", dir=where))
        try:
            (folder / "release").mkdir()
            yield folder
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    finally:
        if lock is not None:
            lock.close()


def agreed(place: Place, now: str, new: str, steps: list[str], backups: Path | None, *, yes: bool) -> bool:
    rows = [("Installed", f"Orylunex {now}"), ("Newest", f"Orylunex {new}"), ("Changes", changes(new))]
    if backups is None:
        rows.append(("Database", f"there is none yet at {place.db}, so nothing is copied"))
    else:
        rows += [("Database", str(place.db)), ("Backup", f"goes into {backups}")]
    print(f"\n{in_columns(rows)}")
    print(
        "\nOrylunex stops for a moment, for the backup and the new version, and is started again."
        if place.runs
        else "\nOrylunex does not run now. It is not started afterwards."
    )
    print(
        "Stop these first, if you use them, as they are not seen from here: orylunex orbit on other machines, and"
        " Orylunex on another database."
    )
    if steps:
        print(
            f"\nBEFORE this upgrade, you have to do something yourself. Read it in the changes, at {', '.join(steps)}."
        )
        if yes:
            raise UpgradeError("--yes does not answer for that. Run this without it")
        if input("Is it done? Type yes: ").strip().lower() != "yes":
            return False
    return yes or input("\nType yes to upgrade: ").strip().lower() == "yes"


class Replacement:
    """From the stop of the service to its next start."""

    def __init__(self, place: Place, release: Release, now: str):
        self._place, self._release, self._now = place, release, now
        self._copy: Path | None = None
        self._stopped: list[Manager] = []

    def run(self) -> int:
        new = self._release.version
        with Signals() as signals:
            try:
                with ExitStack() as locks:
                    self._stop(locks)
                    self._make_copy()
                    print(f"Installing Orylunex {new}...", flush=True)
                    signals.ignore()
                    why = self._place.installation.replace(self._release)
                    if why is not None or self._place.installation.version_now() != new:
                        raise UpgradeError(f"Orylunex {new} could not be installed:\n{why or 'it does not start'}\n")
            except BaseException as exc:
                signals.ignore()
                raise LeftError(self._undone(exc)) from exc
            say(f"Orylunex {new} is installed.")
            code = self._start()
            say(self._last_words(code))
        return 0 if code in (0, MCP_FAILED, ORBIT_FAILED) else 1

    def _stop(self, locks: ExitStack) -> None:
        """And keeps everybody else from the database until the new version is there. The MCP server first: a forgotten
        `orylunex mcp` is then found while the web app still runs."""
        db = self._place.db
        if self._place.runs:
            print("Stopping Orylunex...", flush=True)
        teams = [manager for manager in self._place.runs if manager.part == ORBIT]
        if teams and (said := teams_at_work()):  # an admin may have pressed Start since
            raise UpgradeError(said)
        for manager in teams:
            self._stopped.append(manager)
            manager.stop()
        for part, lock_file in ((MCP, mcp_lock_of(db)), (WEB, lock_of(db))):
            for manager in self._place.runs:
                if manager.part == part:
                    self._stopped.append(manager)
                    manager.stop()
            if not db.exists():
                continue
            try:
                lock = take(lock_file)
            except BlockingIOError:
                raise UpgradeError(USED.format(db=db)) from None
            if lock is not None:
                locks.enter_context(lock)
        if db.exists() and opened_elsewhere(
            db
        ):  # by an `orylunex mcp` from before 0.2.2, for example, which takes no lock
            raise UpgradeError(USED.format(db=db))

    def _make_copy(self) -> None:
        copy = self._place.copy
        if copy is not None:
            print("Making a backup...", flush=True)
            self._copy = copy.make(self._now, utcnow().astimezone().date(), warn_of_missing)

    def _undone(self, exc: BaseException) -> str:
        """Starts what there is again, and says how it is."""
        there = self._place.installation.version_now()
        if there is None:
            start = "\n  orylunex service start" if self._place.runs else ""
            return (
                f"{reason(exc)}\nOrylunex cannot be started now. Your data is as it was. To install the version you"
                f" had:\n\n  {self._place.installation.by_hand(self._now)}{start}"
            )
        state = self._start_again()
        still = "still " if there == self._now else ""
        return (
            f"{reason(exc)}\nOrylunex {there} is {still}installed, and your data is as it was."
            f"{f' {state}' if self._place.runs else ''}{f'\nA backup is in {self._copy}' if self._copy else ''}"
        )

    def _start_again(self) -> str:
        """What was stopped, and how it is then."""
        if not self._place.runs:
            return ""
        say("\nStarting Orylunex again...")
        ended = True
        for manager in self._stopped:
            try:
                manager.stop()  # it may still be ending: one that runs is not started
            except ServiceError as exc:
                say(str(exc))
                ended = False
        code = self._start()
        silent = {0: "", MCP_FAILED: "the MCP server", ORBIT_FAILED: "orbit"}.get(code)
        if silent is None or not ended:
            return "It may not run: orylunex service status"
        return f"It runs again, but {silent} does not: orylunex service status" if silent else "It runs again."

    def _start(self) -> int:
        """Whatever does not run, with the command that is installed now. Its exit code; 0 also when nothing ran
        before."""
        if not self._place.runs:
            return 0
        # It waits up to 30 seconds for each of the three, and up to 30 for the end of one.
        done = run_apart([str(self._place.installation.program), "service", "start"], within=270)
        say(done.stdout.strip())
        return done.returncode

    def _last_words(self, code: int) -> str:
        lines = []
        if code == MCP_FAILED:
            web = "Orylunex runs, but the" if WEB in self._place.parts else "The"
            lines.append(f"\n{web} MCP server does not run. Why is above, and in: orylunex service logs")
        elif code == ORBIT_FAILED:
            lines.append("\nOrylunex runs, but orbit does not. Why is above, and in: orylunex service logs")
        elif code != 0:
            lines.append("\nIt did not start. Why is above, and in: orylunex service logs")
        named_db = named(self._place.db)
        if self._place.parts == {WEB, MCP} and not self._place.runs:
            lines.append("Start both when you want: orylunex service start")
        elif not self._place.runs or WEB not in self._place.parts:
            or_service = ", or orylunex service start" if WEB in self._place.parts else ""
            lines.append(f"Start it when you want: orylunex{named_db} serve{or_service}")
            if MCP in self._place.parts and not self._place.runs:
                lines.append("Then the MCP server: orylunex service start")
        if MCP in self._place.parts:
            lines.append("Then start orylunex orbit again, if you use it.")
        else:
            lines.append("Then start orylunex mcp --transport http and orylunex orbit again, if you use them.")
        lines.append(f"\nTo go back to {self._now}:\n")
        lines.append(self._between_stop_and_start(self._place.installation.by_hand(self._now)))
        if self._copy is not None:
            back = f"orylunex{named_db} restore {shlex.quote(str(self._copy))}"
            lines.append(
                "\nIf it does not start then, as a newer version made the database, go back to the backup too. What was"
                f" changed since is lost:\n\n{self._between_stop_and_start(back)}"
                "\n\nDelete that backup when you no longer need it."
            )
        return "\n".join(lines)

    def _between_stop_and_start(self, command: str) -> str:
        if self._place.parts:
            return f"  orylunex service stop\n  {command}\n  orylunex service start"
        return f"  (stop Orylunex)\n  {command}\n  (start it again)"


def warn_of_missing(files: int) -> None:
    say(f"{files} attached files are lost or damaged, so they are not in the backup.")


def reason(exc: BaseException) -> str:
    if isinstance(exc, KeyboardInterrupt):
        return "it was stopped."
    if isinstance(exc, OSError) and exc.strerror:
        return f"{f'{exc.filename}: ' if exc.filename else ''}{exc.strerror}."
    return f"{str(exc).rstrip()}."


class Signals:
    """What ends a command, also a terminal that is closed. The first raises KeyboardInterrupt, and none is heard after
    it or after `ignore`: two in a row must not end this process while the service is stopped."""

    def __enter__(self) -> "Signals":
        self._before = {number: signal.getsignal(number) for number in SIGNALS}
        for number, was in self._before.items():
            if was is not signal.SIG_IGN:  # as nohup has it
                signal.signal(number, self._heard)
        return self

    def __exit__(self, *_: object) -> None:
        for number, was in self._before.items():
            signal.signal(number, was)

    def _heard(self, number: int, frame: FrameType | None) -> None:
        self.ignore()
        raise KeyboardInterrupt

    def ignore(self) -> None:
        for number in SIGNALS:
            signal.signal(number, signal.SIG_IGN)
