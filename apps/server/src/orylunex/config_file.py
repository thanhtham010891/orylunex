"""The optional file of settings, `config.toml` in the folder of the database: found, read and checked here. Its values
fill the variables of `config.py` that are not set, so everything else reads one place."""

import ipaddress
import os
import re
import stat
import sys
import tomllib
from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from orylunex import config
from orylunex.core.errors import InvalidError
from orylunex.core.machine import clean_mcp_url

FILE_NAME = "config.toml"

TOML_HINT = 'Text goes in quotes, as in host = "127.0.0.1"; numbers, true and false do not'
LABEL = r"[A-Za-z0-9_-]{1,63}"  # a part of a host name

EXPECTED = {
    str: "text in quotes",
    int: "a whole number, without quotes",
    bool: "true or false, without quotes",
    list: 'a list of texts, such as ["plan.example.com"]',
}


@dataclass(frozen=True)
class Setting:
    """A key of the file. Its variable has the same name, after ORYLUNEX_ and in capitals."""

    key: str
    kind: type
    read: Callable[[Mapping[str, str], Path], object]
    """Its value, from the variables and the path of the database. SettingError: the variable holds what it cannot."""

    @property
    def variable(self) -> str:
        return f"ORYLUNEX_{self.key.upper()}"


SETTINGS = (  # in the order `orylunex config` prints them
    Setting("files", str, lambda environ, db: config.files_dir(db, environ)),
    Setting("max_files_mb", int, lambda environ, _: config.max_files_mb(environ)),
    Setting("max_attachment_mb", int, lambda environ, _: config.max_attachment_mb(environ)),
    Setting("max_audio_mb", int, lambda environ, _: config.max_audio_mb(environ)),
    Setting("backups_kept", int, lambda environ, _: config.backups_kept(environ)),
    Setting("backups_folder", str, lambda environ, db: config.backups_folder(db, environ)),
    Setting("host", str, lambda environ, _: config.web_host(environ)),
    Setting("port", int, lambda environ, _: config.web_port(environ)),
    Setting("mcp_host", str, lambda environ, _: config.mcp_host(environ)),
    Setting("mcp_port", int, lambda environ, _: config.mcp_port(environ)),
    Setting("mcp_url", str, lambda environ, _: config.mcp_url(environ)),
    Setting("secure_cookies", bool, lambda environ, _: config.secure_cookies(environ)),
    Setting("trusted_proxy", str, lambda environ, _: config.trusted_proxy(environ)),
    Setting("allowed_hosts", list, lambda environ, _: config.named_hosts(environ)),
    Setting("speech", bool, lambda environ, _: config.speech(environ)),
    Setting("orbit_sessions", int, lambda environ, _: config.orbit_sessions(environ)),
    Setting("full_tracebacks", bool, lambda environ, _: config.full_tracebacks(environ)),
    Setting("scheduler_interval", int, lambda environ, _: config.scheduler_interval(environ)),
    Setting("slow_request_ms", int, lambda environ, _: config.slow_request_ms(environ)),
    Setting("read_connections", int, lambda environ, _: config.read_connections(environ)),
)
BY_KEY = {setting.key: setting for setting in SETTINGS}

ELSEWHERE = {
    "db": "db cannot be set here, as this file is found next to the database: use --db or ORYLUNEX_DB",
    "token": "token cannot be set here, as this file holds no secret: an agent's token goes in ORYLUNEX_TOKEN",
}


@dataclass(frozen=True)
class ConfigFile:
    path: Path
    exists: bool
    values: Mapping[str, str]
    """The text of each variable the file sets."""

    def fill(self, environ: MutableMapping[str, str]) -> frozenset[str]:
        """Sets the variables that are not set, or empty, and returns their names."""
        missing = {name: text for name, text in self.values.items() if not environ.get(name, "").strip()}
        environ.update(missing)
        return frozenset(missing)


def read(db: Path) -> ConfigFile:
    """The file next to `db`, wholly checked, the keys nobody uses now too. SettingError names the file and the first
    mistake."""
    path = db.parent.absolute() / FILE_NAME
    try:
        content = _content(path)
    except (FileNotFoundError, NotADirectoryError):
        if path.is_symlink():
            raise config.SettingError(f"{path} is a link to a file that does not exist") from None
        return ConfigFile(path, exists=False, values={})
    except OSError as exc:
        raise config.SettingError(f"{path} cannot be read: {exc.strerror}") from None
    try:
        table = tomllib.loads(content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise config.SettingError(f"{path} is not a text file in UTF-8") from None
    except (ValueError, RecursionError) as exc:
        raise config.SettingError(f"{path} is not valid TOML: {exc}. {TOML_HINT}") from None
    values = {}
    for key, value in table.items():
        try:
            setting = _setting(key, value)
            values[setting.variable] = _text(setting, value, path.parent)
        except ValueError as exc:
            raise config.SettingError(f"{path}: {exc}") from None
    return ConfigFile(path, exists=True, values=values)


def _content(path: Path) -> bytes:
    """Of the very file that was checked, opened once: a name can lead to another one a moment later. Opened without
    waiting, as a pipe of that name would block every command."""
    without_waiting = getattr(os, "O_NONBLOCK", 0)
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | without_waiting)) as file:
        about = os.fstat(file.fileno())
        if not stat.S_ISREG(about.st_mode):
            raise config.SettingError(f"{path} is not a file")
        if _planted(path, about):
            raise config.SettingError(f"{path} belongs to another user, in a folder everybody can write to")
        return file.read()


def _planted(path: Path, about: os.stat_result) -> bool:
    """Whether another user may have put it, or a link of that name, beside a database that is, for example, in /tmp: it
    could send the agents, with their tokens, to an address of theirs."""
    if sys.platform == "win32" or not path.parent.stat().st_mode & 0o002:
        return False
    return not {about.st_uid, path.lstat().st_uid} <= {os.geteuid(), 0}


def _setting(key: str, value: object) -> Setting:
    if key in BY_KEY:
        return BY_KEY[key]
    meant = key.lower().removeprefix("orylunex_")
    if meant in ELSEWHERE:
        raise ValueError(ELSEWHERE[meant])
    shown = key if re.fullmatch(r"[\w-]+", key) else repr(key)
    if isinstance(value, dict):
        raise ValueError(f"{shown} is not a setting: the file has no sections, only lines such as port = 8764")
    near = get_close_matches(meant, BY_KEY, 1, cutoff=0.75)
    raise ValueError(f"{shown} is not a setting." + (f" Did you mean {near[0]}?" if near else ""))


def _text(setting: Setting, value: Any, folder: Path) -> str:
    """`value` as its variable holds it. ValueError: it cannot be one, by the check of the variable or by the
    stricter ones of the file."""
    key = setting.key
    fits = type(value) is setting.kind  # by its very type: true is an int too
    parts = value if fits and setting.kind is list else [value]
    if not fits or (setting.kind is list and not all(isinstance(part, str) for part in parts)):
        raise ValueError(f"{key} must be {EXPECTED[setting.kind]}")
    for part in parts:
        if isinstance(part, str) and not part.strip():
            raise ValueError(f"{key} must not be empty: leave the line out instead")
        if isinstance(part, str) and any(ord(c) < 32 or ord(c) == 127 for c in part):
            raise ValueError(f"{key} must not hold a line break or another control character")
    if key in ("files", "backups_folder"):
        return str(folder / _at_home(key, value))
    if key == "mcp_url":
        try:
            return clean_mcp_url(value)
        except InvalidError as exc:
            raise ValueError(f"{key}: {exc}") from None
    if key == "allowed_hosts":
        return ",".join(_host(key, name, named=True) for name in parts)
    if key in ("host", "mcp_host"):
        return _host(key, value, named=False)
    text = str(int(value)) if setting.kind is bool else str(value)
    try:
        setting.read({setting.variable: text}, folder / "any.db")
    except config.SettingError as exc:
        raise ValueError(key + str(exc).removeprefix(setting.variable)) from None
    return text


def _at_home(key: str, value: str) -> Path:
    try:
        return Path(value).expanduser()
    except RuntimeError:  # ~name, of nobody here
        raise ValueError(f"{key}: there is no home folder for {value}") from None


def _host(key: str, name: str, *, named: bool) -> str:
    """A host name, or an IP address as browsers write it. `named`: people reach the server by it, so it is neither
    every network nor an address with a zone."""
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        # Digits and dots alone are an address, a wrong one.
        if re.fullmatch(LABEL + rf"(\.{LABEL})*", name) and not re.fullmatch(r"[\d.]+", name):
            return name
        shown = "an entry" if "@" in name else name  # it may hold a password
        raise ValueError(
            f"{key}: {shown} must be a host name or an IP address alone: no http://, port, path, brackets or *"
        ) from None
    if named and address.is_unspecified:
        raise ValueError(f"{key}: {name} is every network, not a name: write the address people type")
    if named and "%" in name:
        raise ValueError(f"{key}: {name} must be without the part from %, which browsers do not send")
    return str(address)
