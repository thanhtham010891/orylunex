"""Settings read from the environment. All but ORYLUNEX_DB can also be in `config.toml`, in the folder of the database,
under the name after ORYLUNEX_ in lowercase: `config_file.py` fills the variables that are not set from it.

ORYLUNEX_DB     SQLite database file (default: ~/.orylunex/orylunex.db)
ORYLUNEX_FILES  directory of attachment files (default: attachments/ next to the database)
ORYLUNEX_MAX_FILES_MB        megabytes all attachment files may take together (default 10240; 0: no limit)
ORYLUNEX_MAX_ATTACHMENT_MB   megabytes one attached file may have, from 1 to 100 (default 10)
ORYLUNEX_MAX_AUDIO_MB        the same for a file of sound, from 1 to 500 (default 50)
ORYLUNEX_BACKUPS_KEPT        how many daily backups are kept (default 7; 0: none is made)
ORYLUNEX_BACKUPS_FOLDER      an existing folder the daily backups go to, such as one on another disk (default: backups/
                             next to the database, which is made)
ORYLUNEX_SCHEDULER_INTERVAL  seconds between two passes of the scheduler (default 60; 0: only at startup)
ORYLUNEX_SLOW_REQUEST_MS     requests that take at least this long are logged (default 200; 0 logs every request)
ORYLUNEX_READ_CONNECTIONS    read-only connections, so that reads run in parallel (default 2; 0: the writer's is used)
ORYLUNEX_SPEECH              1 to turn recordings into text in the browser, in the languages that `orylunex speech
                             install` fetched (default: 0)
ORYLUNEX_ORBIT_SESSIONS      sessions of Claude Code the orbits of all projects have at once (default 6; 0: none starts)
ORYLUNEX_FULL_TRACEBACKS     1 to log errors with their messages, which can quote what people wrote: for development
                             (default: 0, the type and the place of an error only)
ORYLUNEX_HOST                the address the server listens on (default 127.0.0.1; set by `orylunex serve --host`)
ORYLUNEX_PORT                its port (default 8764; `orylunex serve --port`)
ORYLUNEX_ALLOWED_HOSTS       other names the server answers to, comma-separated (default: none)
ORYLUNEX_SECURE_COOKIES      1 when it is served over HTTPS behind a proxy: the session's cookie is then sent over
                             HTTPS only, and browsers are told to use nothing else for a year (default: 0)
ORYLUNEX_TRUSTED_PROXY       the address of the proxy in front of it, e.g. 127.0.0.1: the password attempts of a
                             request from it count for the address it adds last to X-Forwarded-For (default: none)
ORYLUNEX_MCP_HOST            the address `orylunex mcp --transport http` listens on (default 127.0.0.1)
ORYLUNEX_MCP_PORT            its port (default 8765)
ORYLUNEX_MCP_URL             the base URL agents reach it at, without a path, e.g. http://10.8.0.1:8765: Settings →
                             Agents and `orylunex actor` then show the HTTP settings of an agent (default: none)
"""

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from orylunex.attachments.checks import SizeLimits

# Where the default once was, and where a clone keeps its development data: never opened without being named.
LOCAL_DB = Path("data/orylunex.db")


class SettingError(ValueError):
    """A variable that holds what it cannot; the message names it."""


def default_db() -> Path:
    """The same file whatever folder a command starts in, outside any clone."""
    return Path.home() / ".orylunex" / "orylunex.db"


def _integer(environ: Mapping[str, str], name: str, default: int, maximum: int | None = None, minimum: int = 0) -> int:
    """The integer in `name`, from `minimum` to `maximum`; `default` when it is not set."""
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if value < minimum or (maximum is not None and value > maximum):
        expected = "a non-negative integer" if maximum is None else f"an integer between {minimum} and {maximum}"
        raise SettingError(f"{name} must be {expected}")
    return value


def _flag(environ: Mapping[str, str], name: str) -> bool:
    raw = environ.get(name, "").strip()
    if raw not in ("", "0", "1"):
        raise SettingError(f"{name} must be 1 or 0")
    return raw == "1"


def database_path(environ: Mapping[str, str] = os.environ) -> Path:
    named = environ.get("ORYLUNEX_DB")
    return Path(named) if named else default_db()


def files_dir(db_path: Path | str, environ: Mapping[str, str] = os.environ) -> Path:
    named = environ.get("ORYLUNEX_FILES", "")
    return Path(named) if named.strip() else Path(db_path).parent / "attachments"


DEFAULT_MAX_FILES_MB = 10 * 1024


def max_files_mb(environ: Mapping[str, str] = os.environ) -> int:
    """Megabytes all attachment files may take together; 0: no limit."""
    return _integer(environ, "ORYLUNEX_MAX_FILES_MB", DEFAULT_MAX_FILES_MB)


def max_files_bytes(environ: Mapping[str, str] = os.environ) -> int | None:
    """Bytes all attachment files may take together; None: no limit."""
    return max_files_mb(environ) * 1024 * 1024 or None


MEGABYTE = 1024 * 1024
# A file is checked and sent as a whole in memory.
MAX_ATTACHMENT_MB = 100
MAX_AUDIO_MB = 500


def max_attachment_mb(environ: Mapping[str, str] = os.environ) -> int:
    """Megabytes one attached file may have, sound aside."""
    return _integer(environ, "ORYLUNEX_MAX_ATTACHMENT_MB", SizeLimits.file // MEGABYTE, MAX_ATTACHMENT_MB, 1)


def max_audio_mb(environ: Mapping[str, str] = os.environ) -> int:
    """Megabytes one file of sound may have."""
    return _integer(environ, "ORYLUNEX_MAX_AUDIO_MB", SizeLimits.audio // MEGABYTE, MAX_AUDIO_MB, 1)


def size_limits(environ: Mapping[str, str] = os.environ) -> SizeLimits:
    return SizeLimits(file=max_attachment_mb(environ) * MEGABYTE, audio=max_audio_mb(environ) * MEGABYTE)


DEFAULT_BACKUPS_KEPT = 7
MAX_BACKUPS_KEPT = 365


def backups_kept(environ: Mapping[str, str] = os.environ) -> int:
    """How many daily backups are kept; 0: none is made, and none deleted."""
    return _integer(environ, "ORYLUNEX_BACKUPS_KEPT", DEFAULT_BACKUPS_KEPT, MAX_BACKUPS_KEPT)


def named_backups_folder(environ: Mapping[str, str] = os.environ) -> Path | None:
    """ORYLUNEX_BACKUPS_FOLDER, or None when it is not set."""
    named = environ.get("ORYLUNEX_BACKUPS_FOLDER", "").strip()
    return Path(named).absolute() if named else None


def backups_folder(db_path: Path | str, environ: Mapping[str, str] = os.environ) -> Path:
    """Where the daily backups go: the folder that is named, or one beside the database file itself, whatever links
    lead to it."""
    return named_backups_folder(environ) or Path(os.path.realpath(db_path)).parent / "backups"


DEFAULT_SCHEDULER_INTERVAL = 60
MAX_SCHEDULER_INTERVAL = 3600


def scheduler_interval(environ: Mapping[str, str] = os.environ) -> int:
    """Seconds between two passes of the scheduler; 0 runs it only at startup."""
    return _integer(environ, "ORYLUNEX_SCHEDULER_INTERVAL", DEFAULT_SCHEDULER_INTERVAL, MAX_SCHEDULER_INTERVAL)


DEFAULT_ORBIT_SESSIONS = 6
MAX_ORBIT_SESSIONS = 50


def orbit_sessions(environ: Mapping[str, str] = os.environ) -> int:
    """How many sessions of Claude Code the orbits of all projects have at once; 0: none starts."""
    return _integer(environ, "ORYLUNEX_ORBIT_SESSIONS", DEFAULT_ORBIT_SESSIONS, MAX_ORBIT_SESSIONS)


def speech(environ: Mapping[str, str] = os.environ) -> bool:
    """Whether recordings can be turned into text."""
    return _flag(environ, "ORYLUNEX_SPEECH")


DEFAULT_SLOW_REQUEST_MS = 200


def slow_request_ms(environ: Mapping[str, str] = os.environ) -> int:
    """Requests that take at least this many milliseconds are logged with what they asked of SQLite."""
    return _integer(environ, "ORYLUNEX_SLOW_REQUEST_MS", DEFAULT_SLOW_REQUEST_MS)


def full_tracebacks(environ: Mapping[str, str] = os.environ) -> bool:
    """Whether errors are logged with their messages (core/logs.py)."""
    return _flag(environ, "ORYLUNEX_FULL_TRACEBACKS")


DEFAULT_READ_CONNECTIONS = 2  # measured best with scripts/load.py
MAX_READ_CONNECTIONS = 32


def read_connections(environ: Mapping[str, str] = os.environ) -> int:
    """Read-only connections the server keeps at most, so that reads run in parallel (core/db.py); 0 reads through
    the writer's connection."""
    return _integer(environ, "ORYLUNEX_READ_CONNECTIONS", DEFAULT_READ_CONNECTIONS, MAX_READ_CONNECTIONS)


def secure_cookies(environ: Mapping[str, str] = os.environ) -> bool:
    """Whether the session's cookie is sent over HTTPS only, and browsers are told to use nothing else (core/http.py):
    when Orylunex is served behind a TLS proxy."""
    return _flag(environ, "ORYLUNEX_SECURE_COOKIES")


def trusted_proxy(environ: Mapping[str, str] = os.environ) -> str | None:
    """The address of the one proxy whose X-Forwarded-For is believed, or None: then no proxy header is."""
    raw = environ.get("ORYLUNEX_TRUSTED_PROXY", "").strip()
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        raise SettingError("ORYLUNEX_TRUSTED_PROXY must be one IP address, e.g. 127.0.0.1") from None


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _names_a_host(address: str) -> bool:
    """False for no address and for the unspecified one (0.0.0.0, ::): listening on every network names no host."""
    try:
        return not ipaddress.ip_address(address).is_unspecified
    except ValueError:
        return address != ""


MAX_PORT = 65535


def can_be_host(text: str) -> bool:
    """False for an empty text, which would be every network, and for one the system cannot look up at all."""
    try:
        text.encode("idna")
    except UnicodeError:
        return False
    return text.strip() != ""


def _host(environ: Mapping[str, str], name: str) -> str:
    """The address to listen on in `name`; this machine alone when it is not set."""
    host = environ.get(name, "").strip() or "127.0.0.1"
    if not can_be_host(host):
        raise SettingError(f"{name} must be an address or a host name")
    return host


def web_host(environ: Mapping[str, str] = os.environ) -> str:
    return _host(environ, "ORYLUNEX_HOST")


def mcp_host(environ: Mapping[str, str] = os.environ) -> str:
    return _host(environ, "ORYLUNEX_MCP_HOST")


def web_port(environ: Mapping[str, str] = os.environ) -> int:
    """The port of the web app, next to the one of the agents."""
    return _integer(environ, "ORYLUNEX_PORT", 8764, MAX_PORT)


def mcp_port(environ: Mapping[str, str] = os.environ) -> int:
    return _integer(environ, "ORYLUNEX_MCP_PORT", 8765, MAX_PORT)


def reached_at(host: str) -> str:
    """Where this machine itself reaches a server that listens on `host`: not at the address of every network."""
    if _names_a_host(host):
        return host
    return "::1" if ":" in host else "127.0.0.1"


def address_of(host: str, port: int) -> str:
    """Where this machine reaches that server, as a browser takes it."""
    host = reached_at(host)
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"


def web_address(environ: Mapping[str, str] = os.environ) -> str:
    """Where a browser of this machine opens the web app."""
    return address_of(web_host(environ), web_port(environ))


def mcp_url(environ: Mapping[str, str] = os.environ) -> str | None:
    """ORYLUNEX_MCP_URL without a final slash, or None when it is not set."""
    url = environ.get("ORYLUNEX_MCP_URL", "").strip().rstrip("/")
    return url or None


def named_hosts(environ: Mapping[str, str] = os.environ) -> tuple[str, ...]:
    """The names in ORYLUNEX_ALLOWED_HOSTS, lowercase."""
    names = (name.strip().lower() for name in environ.get("ORYLUNEX_ALLOWED_HOSTS", "").split(","))
    return tuple(name for name in names if name)


def allowed_hosts(environ: Mapping[str, str] = os.environ) -> frozenset[str]:
    """The host names the server answers to: the local ones, the
    address it listens on unless that is every network, and ORYLUNEX_ALLOWED_HOSTS. Lowercase, without ports."""
    listening = environ.get("ORYLUNEX_HOST", "").strip().strip("[]").lower()
    return LOCAL_HOSTS | {name for name in (*named_hosts(environ), listening) if _names_a_host(name)}


@dataclass(frozen=True)
class ServerConfig:
    """What the web app reads from the environment, read and checked once, when it is built."""

    db_path: Path
    files_dir: Path
    read_connections: int
    max_files_bytes: int | None
    size_limits: SizeLimits
    backups_kept: int
    backups_folder: Path
    backups_elsewhere: bool  # whether somebody chose that folder
    trusted_proxy: str | None
    scheduler_interval: int
    slow_request_ms: int
    allowed_hosts: frozenset[str]
    secure_cookies: bool
    mcp_url: str | None
    speech: bool


def load(
    db_path: Path | str | None = None,
    files_dir_path: Path | str | None = None,
    environ: Mapping[str, str] = os.environ,
) -> ServerConfig:
    """The configuration of the web app; the paths given win over those of the environment. ValueError names the first
    variable that cannot be read."""
    db = Path(db_path or database_path(environ))
    return ServerConfig(
        db_path=db,
        files_dir=Path(files_dir_path or files_dir(db, environ)),
        read_connections=read_connections(environ),
        max_files_bytes=max_files_bytes(environ),
        size_limits=size_limits(environ),
        backups_kept=backups_kept(environ),
        backups_folder=backups_folder(db, environ),
        backups_elsewhere=named_backups_folder(environ) is not None,
        trusted_proxy=trusted_proxy(environ),
        scheduler_interval=scheduler_interval(environ),
        slow_request_ms=slow_request_ms(environ),
        allowed_hosts=allowed_hosts(environ),
        secure_cookies=secure_cookies(environ),
        mcp_url=mcp_url(environ),
        speech=speech(environ),
    )
