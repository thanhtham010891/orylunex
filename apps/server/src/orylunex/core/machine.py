"""What names things on the owner's machine: its repository, a branch, a check command, the address of the agents'
server. Checked the same way wherever they are read."""

import ipaddress
import re
import shlex
import socket
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

from orylunex.core.errors import InvalidError

MAX_REPOSITORY = 500
MAX_BRANCH = 100
MAX_CHECK_COMMAND = 190
MAX_MCP_URL = 300
MAX_CONFIG_DIR = 500

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
_PLAIN_INSTALL = ("npm", "pnpm")


def no_control(value: str, what: str) -> str:
    if _CONTROL.search(value):
        raise InvalidError(f"{what} has a control character")
    return value


def clean_repository(value: str) -> str:
    """An absolute folder: not `/`, its final `/` removed."""
    no_control(value, "The repository folder")
    folder = value.rstrip("/")
    if not value.startswith("/") or not folder:
        raise InvalidError("The repository folder is an absolute path, not /")
    if len(value) > MAX_REPOSITORY:
        raise InvalidError(f"The repository folder has at most {MAX_REPOSITORY} characters")
    return folder


def clean_config_dir(value: str) -> str:
    """The folder of a Claude Code login, absolute or in the home folder (`~/.claude-work`); empty: the usual one."""
    folder = no_control(value, "The Claude Code folder").strip().rstrip("/").rstrip()
    if value.strip() and (not folder.startswith(("/", "~/")) or len(folder) > MAX_CONFIG_DIR):
        raise InvalidError(f"The Claude Code folder starts with / or ~/, and has at most {MAX_CONFIG_DIR} characters")
    if {".", ".."} & set(folder.split("/")):  # it is compared, as text, with the folders the sessions may read
        raise InvalidError("The Claude Code folder is written without . or .. between its /")
    return folder


def clean_branch(value: str) -> str:
    """A branch name git accepts."""
    wrong = (
        not 1 <= len(value) <= MAX_BRANCH
        or not _BRANCH.fullmatch(value)
        or any(part in value for part in ("..", "//", "@{"))
        or value.startswith(("/", ".", "-"))
        or value.endswith(("/", ".", ".lock"))
        or "/." in value
        or f"{value}/".startswith("orylunex/")  # the branches of the team
    )
    if wrong:
        raise InvalidError(
            f"The base branch is 1-{MAX_BRANCH} letters, digits, '.', '_', '/' or '-', as git allows,"
            " and is not orylunex, nor begins with orylunex/"
        )
    return value


def clean_check_command(value: str) -> str:
    """The repository's check command, allowed to the sessions as `Bash({check}:*)`: none of `(`, `)`
    and `,`, which would end that pattern. Empty: no check command is allowed."""
    no_control(value, "The check command")
    value = value.strip()
    if len(value) > MAX_CHECK_COMMAND or any(c in value for c in "(),"):
        raise InvalidError(f"The check command has at most {MAX_CHECK_COMMAND} characters, and none of ( ) ,")
    return value


def clean_mcp_url(value: str) -> str:
    """The address of `orylunex mcp --transport http`: http or https, a host, nothing after it."""
    no_control(value, "The MCP address")
    url = value.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        port = parts.port  # a wrong port raises
    except ValueError:
        port, parts = -1, urlsplit("")
    if (
        len(url) > MAX_MCP_URL
        or parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.path
        or parts.query
        or parts.fragment
        or parts.username is not None
        or port == -1
        or any(c in url for c in " ?#")  # an empty query or fragment too
    ):
        raise InvalidError("The MCP address is http:// or https://, a host and maybe a port, with nothing after")
    return url


def clean_setup(text: str, runs_scripts: bool = False) -> tuple[str, ...]:
    """The setup command, without a shell. Unless the owner said that it runs scripts, only an install that is known
    not to is taken: another one may run code of the repository outside the sandbox."""
    words = tuple(one_command(text, "setup"))
    if words and not runs_scripts:
        plain = words[0] in _PLAIN_INSTALL and len(words) > 1 and words[1] in ("install", "i", "ci")
        if not plain or "--ignore-scripts" not in words[2:] or "--" in words:
            raise InvalidError(
                "setup: without setup_runs_scripts, it is `npm install` or `pnpm install` with --ignore-scripts"
            )
        if words[-1] != "--ignore-scripts":  # the last one holds, whatever else says that scripts run
            words = (*words, "--ignore-scripts")
    return words


def one_command(text: str, what: str) -> list[str]:
    """The words of a command that needs no shell."""
    if re.search(r"[;&|<>`$\n]", text):
        raise InvalidError(f"{what} is one command, without ; & | < > ` or $")
    try:
        return shlex.split(text)
    except ValueError:
        raise InvalidError(f"{what} is not a command") from None


def on_this_machine(server: str) -> bool:
    """Whether an address is this machine's own: also by its name, or by its address on a network."""
    return is_this_machine(urlsplit(server).hostname or "")


def is_this_machine(host: str) -> bool:
    if host == "localhost":
        return True
    with suppress(ValueError):
        if ipaddress.ip_address(host).is_loopback:
            return True
    try:
        found = socket.getaddrinfo(host, 0, type=socket.SOCK_DGRAM)
    except (OSError, UnicodeError):
        return False
    return any(_is_ours(family, address) for family, _, _, _, address in found)


def _is_ours(family: int, address: Any) -> bool:
    """Only an address of this machine can be bound. Nothing is sent."""
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as tried:
            tried.bind(address)
    except OSError:
        return False
    return True
