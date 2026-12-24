import argparse
import errno
import ipaddress
import os
import shlex
import socket
import sqlite3
import sys
from collections.abc import Callable
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from orylunex import config
from orylunex.accounts.cli import add_account_commands, run_account_command
from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.cli import add_actor_commands, run_actor_command
from orylunex.actors.connection import CREDENTIAL_VARIABLE
from orylunex.actors.models import Actor, actor_ref
from orylunex.actors.repository import ActorRepository
from orylunex.actors.service import ActorService, NotAllowedError
from orylunex.core.db import Database, DatabaseNotReadyError, IncompatibleDatabaseError
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.files import readable_by_others, take
from orylunex.projects.repository import ProjectRepository
from orylunex.runner.cli import add_orbit_command, run_orbit_command
from orylunex.sample import NotEmptyError, add_sample_data
from orylunex.services import build_services

if TYPE_CHECKING:  # the assistant is imported when `orylunex mcp` runs
    from orylunex.assistant.features import Features

# The most changes an agent may be allowed per day (`--max-changes`).
MAX_CHANGES_LIMIT = 5000


def _port(text: str) -> int:
    if not text.isdecimal() or int(text) > config.MAX_PORT:
        raise argparse.ArgumentTypeError(f"a port is 0 to {config.MAX_PORT}")
    return int(text)


def _host(text: str) -> str:
    if not text.strip():  # which would be every network
        raise argparse.ArgumentTypeError("an address or a host name")
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orylunex", description="Orylunex: tasks and projects")
    parser.add_argument("--version", action="version", version=f"orylunex {version('orylunex')}")
    parser.add_argument(
        "--db", type=Path, help="SQLite database file (default: ORYLUNEX_DB, or ~/.orylunex/orylunex.db)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the web app")
    serve.add_argument("--host", type=_host, default=os.environ.get("ORYLUNEX_HOST") or "127.0.0.1")
    serve.add_argument("--port", type=_port, default=config.web_port(), help="The port to listen on (default 8764)")
    serve.add_argument("--reload", action="store_true", help="Auto-reload on code changes (development)")

    sub.add_parser("sample", help="Fill an empty database with sample projects, tasks and schedules, to try the app")

    backup = sub.add_parser(
        "backup",
        help="Copy the database to a new file, safely while the server runs (the attachment folder is plain files"
        " that never change: copy it as it is)",
    )
    backup.add_argument("destination", type=Path, help="The new database file")

    assistant = sub.add_parser(
        "mcp",
        help="Let AI agents work on the plans over MCP, as agents added with orylunex actor add. stdio: the agent"
        f" starts this command itself, as --as ID with the token in {CREDENTIAL_VARIABLE}. http: one server for many"
        " agents, each request naming its agent and carrying its token",
    )
    assistant.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    assistant.add_argument(
        "--as",
        dest="actor",
        metavar="ID",
        help="stdio only, and needed there: the agent's id (e.g. act_7f3k9q2x, from orylunex actor list); its roles"
        " in its projects say what it may do",
    )
    assistant.add_argument(
        "--host",
        type=_host,
        default=os.environ.get("ORYLUNEX_MCP_HOST") or "127.0.0.1",
        help="http: the address to listen on (default 127.0.0.1)",
    )
    assistant.add_argument(
        "--port",
        type=_port,
        default=config.mcp_port(),
        help="http: the port to listen on (default 8765); the endpoint is /mcp",
    )
    assistant.add_argument(
        "--max-changes",
        type=int,
        metavar="N",
        help=f"Changes each agent may make per day, counted by item (1-{MAX_CHANGES_LIMIT}, default 200)",
    )
    add_actor_commands(sub)
    add_account_commands(sub)
    add_orbit_command(sub)
    return parser


WEB_UI_WARNING = (
    "Warning: the web UI listens on {host}. Serve it only on a private network or behind HTTPS: passwords and sessions"
    " cross the network as sent."
)
AGENTS_WARNING = (
    "Warning: the server of the agents listens on {host}. Serve it only on a private network or behind HTTPS: the"
    " agents' tokens cross the network as sent."
)
PROXY_WARNING = (
    "Warning: ORYLUNEX_TRUSTED_PROXY names a proxy, but ORYLUNEX_SECURE_COOKIES is off. If people reach that proxy over"
    " HTTPS, set ORYLUNEX_SECURE_COOKIES=1: browsers then send the session over HTTPS only."
)
MCP_MISSING = (
    "Error: this command needs the package mcp. install.sh of the release installs it with Orylunex: run it again. In a"
    " clone: uv sync --extra mcp"
)
LOCAL_DB_NOTE = (
    "Note: this uses {used}, not the {local} of this folder. To use that one, put --db {local} right after orylunex."
)
ADDRESS_ERROR = "Error: cannot listen on {host}, port {port}: {why}. Nothing was changed."
ADDRESS_TAKEN = " If Orylunex runs there already, stop it first; or choose another port with --port."
SERVED_ERROR = "Error: Orylunex serves {db} already. Nothing was changed. Stop that one first."
NO_NAME_WARNING = (
    "Warning: on {host} it answers other machines only by the names in ORYLUNEX_ALLOWED_HOSTS, which is not set. Set it"
    " to the address people type, or listen on that address: --host 192.168.1.20"
)
READABLE_WARNING = "Warning: {path} can be read by other users of this machine. Run: chmod {mode:o} {quoted}"


def is_loopback(host: str) -> bool:
    """`localhost`, or an IP address of the loopback; any other host name is not."""
    if host.strip().lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip().strip("[]")).is_loopback
    except ValueError:
        return False


def warn_if_exposed(host: str, db_path: Path) -> None:
    """Says on standard error that the web UI listens beyond the loopback, that a proxy is named without secure
    cookies, and which of its files other users of the machine can read. Never refuses to start, never changes a
    mode."""
    if not is_loopback(host):
        print(WEB_UI_WARNING.format(host=host), file=sys.stderr)
        if config.allowed_hosts({**os.environ, "ORYLUNEX_HOST": host}) == config.LOCAL_HOSTS:
            print(NO_NAME_WARNING.format(host=host), file=sys.stderr)
    if config.trusted_proxy() is not None and not config.secure_cookies():
        print(PROXY_WARNING, file=sys.stderr)
    for path in (db_path, db_path.parent, config.files_dir(db_path)):
        mode = readable_by_others(path)
        if mode is not None:
            print(READABLE_WARNING.format(path=path, mode=mode, quoted=shlex.quote(str(path))), file=sys.stderr)


def choose_database(args: argparse.Namespace) -> None:
    """Without --db, the file of ORYLUNEX_DB or the default one. With the default, says on standard error that the
    current folder holds a database too: it is neither opened nor moved."""
    if args.db is not None:
        return
    args.db = config.database_path()
    if not os.environ.get("ORYLUNEX_DB") and config.LOCAL_DB.is_file():
        print(LOCAL_DB_NOTE.format(used=args.db, local=config.LOCAL_DB), file=sys.stderr)


def serve(args: argparse.Namespace) -> int:
    from orylunex.core import serving

    config.load(args.db)  # a setting that cannot be is said here, not in a traceback of uvicorn's
    if args.db.is_dir():
        print(f"Error: {args.db} is a folder, not a database file", file=sys.stderr)
        return 1
    try:
        # Before the upgrade: whoever holds the port may be the version before, still writing to the file.
        serving.check_address(args.host, args.port)
    except OSError as exc:
        # asyncio wraps the system's words in its own, except for a name that is not found.
        if isinstance(exc, socket.gaierror):
            why = str(exc.strerror)
        else:  # without a number, asyncio found no address it could try
            why = os.strerror(exc.errno) if exc.errno else "this machine does not have that address"
        hint = ADDRESS_TAKEN if exc.errno == errno.EADDRINUSE else ""
        print(ADDRESS_ERROR.format(host=args.host, port=args.port, why=why) + hint, file=sys.stderr)
        return 1
    try:
        # The address does not tell: 0.0.0.0 and 127.0.0.1 can hold one port side by side.
        lock = take(args.db.with_name(f"{args.db.name}.lock"))
    except BlockingIOError:
        print(SERVED_ERROR.format(db=args.db), file=sys.stderr)
        return 1
    with lock or nullcontext():
        return serve_alone(args)


def serve_alone(args: argparse.Namespace) -> int:
    """Upgrades the database and serves it, no other `serve` doing so."""
    from orylunex.core import serving
    from orylunex.core.logs import log_config

    try:
        # Before uvicorn, which would print a refusal as a traceback.
        copy = Database.upgrade_file(args.db)
    except IncompatibleDatabaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error) as exc:
        print(f"Error: {args.db} could not be copied and upgraded: {exc}", file=sys.stderr)
        return 1
    if copy is not None:
        print(f"Upgraded {args.db}. As it was before: {copy}", file=sys.stderr)
    warn_if_exposed(args.host, args.db)
    # Through the environment, not as arguments: with --reload, uvicorn builds the app in a process of its own.
    os.environ["ORYLUNEX_DB"] = str(args.db)
    os.environ["ORYLUNEX_HOST"] = args.host  # the app answers to the address it listens on (config.allowed_hosts)
    serving.run(
        "orylunex.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_config=log_config(config.full_tracebacks()),
        # The default of 5 seconds is shorter than reading a page: the next click would open new connections first.
        timeout_keep_alive=75,
        proxy_headers=False,  # an address is the peer's, or what the named proxy says (core/limits.client_address)
    )
    return 0


def mcp(args: argparse.Namespace) -> int:
    """Everything printed here goes to standard error: standard output is the protocol's."""
    try:
        from orylunex.assistant import server
    except ModuleNotFoundError as exc:
        if (exc.name or "").split(".")[0] not in ("mcp", "mcp_types"):
            raise
        print(MCP_MISSING, file=sys.stderr)
        return 1
    from orylunex.assistant.errors import ToolError
    from orylunex.assistant.gateway import AgentGateway, Credentials
    from orylunex.assistant.ledger import DEFAULT_MAX_CHANGES
    from orylunex.assistant.policy import StdioPolicy

    if args.transport == "http":
        return mcp_http(args)

    # A token pasted with a space or a line break around it is still the token.
    token = os.environ.get(CREDENTIAL_VARIABLE, "").strip()
    if not token:
        print(
            f"Error: set {CREDENTIAL_VARIABLE} to the token of agent {args.actor}."
            f" A new one: orylunex actor token {args.actor}",
            file=sys.stderr,
        )
        return 1
    gateway = AgentGateway(
        StdioPolicy(args.db),
        args.max_changes or DEFAULT_MAX_CHANGES,
        agent_features(config.files_dir(args.db)),
    )
    credentials = Credentials(args.actor, token)
    try:
        try:
            first = gateway.session(credentials)
        except DatabaseNotReadyError as exc:
            print(f"Error: {exc}. Start the web app once with it: orylunex --db {args.db} serve", file=sys.stderr)
            return 1
        except (IncompatibleDatabaseError, NotAllowedError, ToolError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        server.serve_stdio(gateway, credentials, first)
    except KeyboardInterrupt:
        pass
    finally:
        gateway.close()
    return 0


def mcp_http(args: argparse.Namespace) -> int:
    """One server for many agents: every request is authenticated (assistant/http.py)."""
    from orylunex.assistant import http
    from orylunex.assistant.gateway import AgentGateway
    from orylunex.assistant.ledger import DEFAULT_MAX_CHANGES
    from orylunex.assistant.policy import SharedPolicy

    try:
        Database.open_existing(args.db, write=True).close()  # refused here rather than at the first request
    except DatabaseNotReadyError as exc:
        print(f"Error: {exc}. Start the web app once with it: orylunex --db {args.db} serve", file=sys.stderr)
        return 1
    except IncompatibleDatabaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not is_loopback(args.host):
        print(AGENTS_WARNING.format(host=args.host), file=sys.stderr)
    # The server answers to the address it listens on.
    allowed_hosts = config.allowed_hosts({**os.environ, "ORYLUNEX_HOST": args.host})
    gateway = AgentGateway(
        SharedPolicy(args.db),
        args.max_changes or DEFAULT_MAX_CHANGES,
        agent_features(config.files_dir(args.db)),
    )
    try:
        http.serve_http(gateway, args.host, args.port, allowed_hosts, config.full_tracebacks())
    except KeyboardInterrupt:
        pass
    finally:
        gateway.close()
    return 0


def agent_features(files_dir: Path) -> Callable[[Database, Actor], "Features"]:
    """The services of the features over a database, recording their changes as the agent's."""
    from orylunex.assistant.features import Features

    def build(db: Database, agent: Actor) -> "Features":
        services = build_services(
            db, files_dir=files_dir, via="assistant", actor=actor_ref(agent), max_files_bytes=config.max_files_bytes()
        )
        return Features(
            actors=services.actors,
            attachments=services.attachments,
            tasks=services.tasks,
            queries=services.task_queries,
            projects=services.projects,
            ordering=services.ordering,
            dependencies=services.dependencies,
            mentions=services.mentions,
            comments=services.comments,
            questions=services.questions,
            reports=services.reports,
            timeline=services.timeline_queries,
            shift=services.shift,
            settings=services.settings,
            team=services.team,
            clock=services.clock,
        )

    return build


def on_served_database(args: argparse.Namespace, run: Callable[[Database], None]) -> int:
    """Runs a command that changes actors, on a database the web app made: it may be serving it."""
    try:
        db = Database.open_existing(args.db, write=True)
    except DatabaseNotReadyError as exc:
        print(f"Error: {exc}. Start the web app once with it: orylunex --db {args.db} serve", file=sys.stderr)
        return 1
    except IncompatibleDatabaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    try:
        run(db)
    except (InvalidError, ConflictError, NotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except sqlite3.IntegrityError:
        # Another command, a request, or an agent's connection changed the same actor at the same moment.
        print("Error: the actors changed meanwhile: run the command again", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


def actor(args: argparse.Namespace) -> int:
    def run(db: Database) -> None:
        projects = ProjectRepository(db)
        actors = ActorService(ActorRepository(db), project_exists=lambda i: projects.get(i) is not None)
        run_actor_command(args, actors, config.mcp_url())

    return on_served_database(args, run)


def account(args: argparse.Namespace) -> int:
    def run(db: Database) -> None:
        accounts = AccountService(AccountRepository(db), ActorRepository(db))
        run_account_command(args, accounts, f"http://127.0.0.1:{config.web_port()}")

    return on_served_database(args, run)


def sample(args: argparse.Namespace, db: Database) -> int:
    try:
        made = add_sample_data(db, config.files_dir(args.db))
    except NotEmptyError as exc:
        print(
            f"Error: {exc}. Nothing was added to {args.db}. To try the sample data next to your own, use another"
            " folder: orylunex --db sample/sample.db sample, then orylunex --db sample/sample.db serve",
            file=sys.stderr,
        )
        return 1
    finally:
        db.close()
    print(f"Added {made['projects']} projects, {made['tasks']} tasks and {made['schedules']} schedules to {args.db}")
    return 0


def backup(args: argparse.Namespace) -> int:
    """Copy a database that exists, as it is: never created, upgraded or written to (a server may be using it). One of
    an earlier schema too: a new version is installed before it upgrades the file."""
    try:
        db = Database.open_existing(Path(args.db), write=False, older=True)
    except (DatabaseNotReadyError, IncompatibleDatabaseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    try:
        db.backup(args.destination)
    except (OSError, sqlite3.DatabaseError) as exc:  # OSError: also a drive that cannot hold hard links
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"Backed up {args.db} to {args.destination}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return run_command(argv)
    except config.SettingError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def run_command(argv: list[str] | None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "mcp" and args.max_changes is not None and not 1 <= args.max_changes <= MAX_CHANGES_LIMIT:
        parser.error(f"--max-changes is 1 to {MAX_CHANGES_LIMIT}")
    if args.command == "mcp" and args.transport == "http" and args.actor is not None:
        parser.error("--as is for stdio: over http, each request names its agent (X-Orylunex-Agent)")
    if args.command == "mcp" and args.transport == "stdio" and args.actor is None:
        parser.error("the following arguments are required: --as")
    if args.command == "orbit":  # it reaches Orylunex over HTTP, and opens no database
        return run_orbit_command(args)
    choose_database(args)
    if args.command == "serve":
        return serve(args)
    if args.command == "mcp":
        return mcp(args)
    if args.command == "actor":
        return actor(args)
    if args.command == "account":
        return account(args)
    if args.command == "backup":
        return backup(args)
    try:
        db = Database(args.db)
    except IncompatibleDatabaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return sample(args, db)


if __name__ == "__main__":
    sys.exit(main())
