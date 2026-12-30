"""`orylunex restore`: puts a backup in the place of the data of now (backups/restore.py), once a person said yes."""

import argparse
import shlex
import sqlite3
import sys
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

from orylunex import config, config_file
from orylunex.background.system import MCP, ServiceError
from orylunex.backups.models import BackupError, CopyFacts, HalfDoneError, StoredFile
from orylunex.backups.restore import Plan, Restore, Restored, backups_of
from orylunex.backups.restore_files import give_to_owner_of
from orylunex.config_cli import choose_settings
from orylunex.core.clock import utcnow
from orylunex.core.files import lock_of, mcp_lock_of, opened_elsewhere, take, why_no_database
from orylunex.core.migrations import SCHEMA_VERSION
from orylunex.core.text import printable
from orylunex.service_parts import named, system_manager, whole

MOST_SHOWN = 10

ABOUT = (
    "Put a backup in the place of the data of now, which is kept in a folder of its own. It asks before it changes"
    " anything. Without a backup: list those there are"
)
IN_USE = (
    "{db} is in use. Stop Orylunex first: orylunex service stop, or Ctrl-C in its terminal. Stop"
    " orylunex mcp in a terminal and orylunex orbit too, and close the AI agents that use it"
)
CANNOT_TELL = "It cannot be seen here whether something still uses the database. Make sure that nothing does."
WHAT_CHANGES = """\
- What was added or changed since the last change of the backup is no longer in Orylunex.
- What was taken away since comes back: people you removed, agents you paused or disabled, old passwords, old tokens of
  agents.
- What was given since no longer works: new passwords, new tokens, the orbit files with them.
- Questions and decisions that were answered since wait again.
- Everybody signs in again, and open invite and password links end.
- What is in the trash stays there as long as if it was deleted today.
- Code that agents committed or merged stays in the repository."""


def add_restore_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    restore = sub.add_parser("restore", help=ABOUT, description=ABOUT)
    restore.add_argument("backup", type=Path, nargs="?", help="The database file of the backup")


def run_restore_command(args: argparse.Namespace) -> int:
    was_named = args.db is not None
    choose_settings(args)
    try:
        has_service = check_service(args.db, was_named=was_named)
        if args.backup is None:
            return list_backups(args.db)
        return restore(args.db, args.backup, has_service=has_service)
    except HalfDoneError as exc:
        say_error(str(exc))
    except (BackupError, ServiceError) as exc:
        say_error(f"{exc}. Nothing was changed.")
    except OSError as exc:
        say_error(f"{f'{exc.filename}: ' if exc.filename else ''}{exc.strerror}. Nothing was changed.")
    except sqlite3.Error as exc:
        say_error(f"the backup could not be made ready ({exc}). Nothing was changed.")
    except EOFError:
        print(
            "\nNo answer could be read, so nothing was changed. Run it in a terminal (with Docker: -it)",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        print("\nNothing was changed.", file=sys.stderr)
    return 1


def say_error(text: str) -> None:
    print(f"Error: {printable(text)}", file=sys.stderr)


def list_backups(db: Path) -> int:
    folder, command = config.backups_folder(db), f"orylunex{named(whole(db))} restore <file>"
    found, unreadable = backups_of(db, folder)
    if config.named_backups_folder() is not None and not folder.is_dir():
        print(f"The folder of the daily backups, {folder}, is not there. Is its disk connected?\n")
    if unreadable:
        print(f"These cannot be read: {', '.join(printable(str(path)) for path in unreadable)}\n")
    if not found:
        print(f"Orylunex has made no backup of {db} that is still there. If you have one elsewhere: {command}")
        return 1
    print("Backups that Orylunex made, by the last change in them:\n")
    for path, facts in found:
        print(f"{moment(facts.newest):16}  {printable(shlex.quote(str(path)))}")
    print(f"\nTo go back to one, or to one you made yourself: {command}")
    return 0


def restore(db: Path, backup: Path, *, has_service: bool) -> int:
    refused = why_no_database(db)
    if refused is not None:
        raise BackupError(refused)
    try:
        locks = [take(lock_of(db)), take(mcp_lock_of(db))]
    except BlockingIOError:
        raise BackupError(IN_USE.format(db=db)) from None
    give_to_owner_of(db if db.exists() else lock_of(db).parent, [lock_of(db), mcp_lock_of(db)])
    with locks[0] or nullcontext(), locks[1] or nullcontext():
        used = opened_elsewhere(db) if db.exists() else False
        if used:
            raise BackupError(IN_USE.format(db=db))
        work = Restore(db, config.files_dir(db), utcnow())
        found, left = work.remove_unfinished()
        if found:
            print("A restore before this one was stopped before it replaced the database. What it left is removed.")
        for folder in left:
            print(f"But for what is nowhere else any more, which is in {folder}")
        try:
            print("Checking the backup...", flush=True)
            plan = work.prepare(backup)
            if not agreed(plan, work, can_tell=used is False and None not in locks):
                work.cancel()
                print("Nothing was changed.")
                return 1
        except BaseException:
            work.cancel()
            raise
        try:
            tell(plan, work.carry_out(plan), work, db, has_service=has_service)
        except (KeyboardInterrupt, OSError):
            if work.done is None:
                raise
            kept = f" The data of before is in {work.done.aside}." if work.done.aside else ""
            print(f"\nThe backup is in place.{kept}", file=sys.stderr)
    return 0


def check_service(db: Path, *, was_named: bool) -> bool:
    """Whether the service runs this database. Raises when it runs another one that was perhaps meant, or keeps the
    attached files elsewhere than this terminal says."""
    try:
        unit = system_manager().installed()
    except ServiceError:
        return False
    if unit is None:
        return False
    if unit.db != whole(db):
        if was_named:
            return False
        raise ServiceError(
            f"the service runs {unit.db}, not {whole(db)}. Say which one you mean:"
            f" orylunex --db {shlex.quote(str(unit.db))} restore ..."
        )
    its = config.files_dir(unit.db, config_file.read(unit.db).values).absolute()
    here = config.files_dir(db).absolute()
    if its != here:
        raise ServiceError(
            f"the service has its attached files in {its}, and ORYLUNEX_FILES says {here}. Unset that variable first"
        )
    return True


def mcp_in_background() -> bool:
    try:
        return system_manager(MCP).installed() is not None
    except ServiceError:
        return False


def agreed(plan: Plan, work: Restore, *, can_tell: bool) -> bool:
    """Says what will happen, and asks."""
    print(f"\nBackup    {printable(str(plan.backup))}\n          its last change: {moment(plan.of_backup.newest)}")
    print(f"Database  {work.database}")
    if plan.there:
        print(f"          its last change: {moment(plan.of_now.newest) if plan.of_now else 'it cannot be read'}")
    else:
        print("          there is none now")
    print(f"Files     {work.files_dir}")
    added = sum(len(files) for files in plan.found.values())
    if added:
        print(f"          added from the backup: {added}")
    if plan.lost:
        print(f"          missing or damaged, here and beside the backup: {names(plan.of_backup, plan.lost)}")
    if plan.gone:
        print(f"          {plan.gone} of the data of now are not there. If they are on another disk, connect it first")
    if plan.there:
        print(f"\nThe backup takes the place of the data of now:\n\n{WHAT_CHANGES}\n")
        print("The data of now is not deleted: it goes into a new folder beside the database.")
        print("Close every other program that has the database open, such as sqlite3 or a database viewer.")
    if not can_tell:
        print(CANNOT_TELL)
    return input("\nType yes to restore: ").strip().lower() == "yes"


def tell(plan: Plan, done: Restored, work: Restore, db: Path, *, has_service: bool) -> None:
    option = named(whole(db))
    print(f"\nRestored {db}.")
    if done.lost:
        print(f"These attached files are missing or damaged: {names(plan.of_backup, done.lost)}")
        print(f"If you have them elsewhere, copy them into {work.files_dir}")
    if done.aside is not None and plan.of_now is not None:
        print(f"The data of before is in {done.aside}. Delete it when you no longer need it. To go back to it:")
        print(f"  orylunex{option} restore {shlex.quote(str(done.aside / work.database.name))}")
    elif done.aside is not None:
        print(f"The data of before is in {done.aside}. It could not be read, so orylunex restore cannot go back to it.")
        print(
            "New tasks can get numbers that were used already. If you use orylunex orbit, move state.json out of the"
            " folder of the project in ~/.orylunex/orbit before you start it, and delete the branches it made for tasks"
            " that are gone."
        )
    if plan.gone:
        print(f"{plan.gone} attached files of before were not there, so they are not in it.")
    if plan.of_now is not None and plan.of_now.schema > SCHEMA_VERSION:
        print("Going back to it needs the newer version of Orylunex that made it.")
    if plan.of_backup.schema < SCHEMA_VERSION:
        print("The backup is of an older version. The next start upgrades it.")
    print(f"Start Orylunex again: {'orylunex service start' if has_service else f'orylunex{option} serve'}")
    if mcp_in_background():
        too = "It starts the MCP server too." if has_service else "Then the MCP server: orylunex service start"
        print(f"{too}\nAfter it, start orylunex orbit, if you use it.")
    else:
        print("After it, start orylunex mcp --transport http and orylunex orbit, if you use them.")


def moment(at: datetime | None) -> str:
    return at.astimezone().strftime("%Y-%m-%d %H:%M") if at else "none known"


def names(facts: CopyFacts, files: list[StoredFile]) -> str:
    shown = [printable(facts.files[file]) for file in files[:MOST_SHOWN]]
    more = f" and {len(files) - MOST_SHOWN} more" if len(files) > MOST_SHOWN else ""
    return f"{', '.join(shown)}{more}"
