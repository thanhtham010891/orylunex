"""Where a command's settings come from: its options, the environment, then the file next to the database; and
`orylunex config`, which prints them."""

import argparse
import os
import sys
from collections.abc import Collection

from orylunex import config, config_file
from orylunex.core.text import in_columns
from orylunex.speech_cli import speech_note

LOCAL_DB_NOTE = (
    "Note: this uses {used}, not the {local} of this folder. To use that one, put --db {local} right after orylunex."
)


def add_config_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    about = (
        "Show each setting a command started here would use, and where it comes from: a variable, config.toml in the"
        " folder of the database, or the default. It also checks that file. It cannot know the variables and options"
        " of a server that runs already"
    )
    sub.add_parser("config", help=about, description=about)


def choose_settings(args: argparse.Namespace) -> int | None:
    """Finds the database, reads the file next to it, and settles where `serve` and `mcp` listen. For `orylunex config`,
    prints it all: its exit code; None for the other commands. SettingError: nothing was touched."""
    source = choose_database(args)
    file = config_file.read(args.db)
    filled = file.fill(os.environ)
    if args.command == "config":
        show(args, source, file, filled)
        return 0
    agents = args.command == "mcp" and args.transport == "http"
    if agents or args.command == "serve":
        if args.host is None:
            args.host = config.mcp_host() if agents else config.web_host()
        if args.port is None:
            args.port = config.mcp_port() if agents else config.web_port()
    return None


def choose_database(args: argparse.Namespace) -> str:
    """Without --db, the file of ORYLUNEX_DB or the default one; returns which of the three it was. With the default,
    says on standard error that the current folder holds a database too: it is neither opened nor moved."""
    if args.db is not None:
        return "--db"
    args.db = config.database_path()
    if os.environ.get("ORYLUNEX_DB"):
        return "ORYLUNEX_DB"
    if config.LOCAL_DB.is_file():
        print(LOCAL_DB_NOTE.format(used=args.db, local=config.LOCAL_DB), file=sys.stderr)
    return "default"


def show(args: argparse.Namespace, source: str, file: config_file.ConfigFile, filled: Collection[str]) -> None:
    rows = []
    for setting in config_file.SETTINGS:
        origin = "default"
        if setting.variable in filled:
            origin = config_file.FILE_NAME
        elif os.environ.get(setting.variable, "").strip():
            origin = setting.variable
        rows.append((setting.key, _shown(setting.read(os.environ, args.db)), origin))
    where = str(file.path) if file.exists else f"none (it would be {file.path})"
    print(in_columns([("Database", f"{args.db.absolute()}  ({source})"), ("File", where)]))
    print(f"\n{in_columns(rows)}")
    if note := speech_note(args):
        print(f"\nNote: {note}")


def _shown(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, tuple):
        value = ", ".join(value)
    return "none" if value in (None, "") else str(value)
