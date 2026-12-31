"""The two parts of `orylunex service`, the web app and the MCP server: where each answers, what is in its way, and its
start. The commands are in service_cli.py, what the system does for them in background/."""

import http.client
import importlib.util
import ipaddress
import json
import os
import platform
import re
import shlex
import shutil
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from orylunex import config, config_file
from orylunex.background.launchd import Launchd
from orylunex.background.system import MCP, ORBIT, RETRY_SECONDS, WEB, Manager, Part, ServiceError, Unit
from orylunex.background.systemd import Systemd
from orylunex.core.files import lock_of, take

ANSWER_WITHIN = 30.0  # seconds to wait for the first answer
STARTED_WITHIN = 3.0  # seconds to wait for a process at all

# What a session may hold: the services read config.toml, and their --db.
UNSEEN = ("ORYLUNEX_DB", "ORYLUNEX_TOKEN", *(setting.variable for setting in config_file.SETTINGS))

NAMES = {WEB: "Orylunex", MCP: "The MCP server", ORBIT: "Orbit"}


def system_manager(part: Part = WEB) -> Manager:
    name = platform.system()
    if name == "Darwin":
        return Launchd(part)
    if name == "Linux":
        return Systemd(part)
    raise ServiceError("orylunex service works on macOS and Linux only. Use orylunex serve instead")


@dataclass(frozen=True)
class Service:
    """A part that is in the system."""

    manager: Manager
    unit: Unit
    file: config_file.ConfigFile

    @property
    def part(self) -> Part:
        return self.manager.part


def listens_on(part: Part, values: Mapping[str, str]) -> tuple[str, int]:
    if part == MCP:
        return config.mcp_host(values), config.mcp_port(values)
    return config.web_host(values), config.web_port(values)


def address(part: Part, file: config_file.ConfigFile) -> str:
    return config.address_of(*listens_on(part, file.values))


def hosts(part: Part, file: config_file.ConfigFile) -> list[str]:
    """What has to be free. On macOS, another program can hold this machine's own address beside one that listens on
    every network."""
    host, _ = listens_on(part, file.values)
    return list(dict.fromkeys((host, config.reached_at(host))))


def address_problem(part: Part, file: config_file.ConfigFile) -> str | None:
    from orylunex.core import serving

    _, port = listens_on(part, file.values)
    for host in hosts(part, file):
        try:
            serving.check_address(host, port)
        except OSError as exc:
            return f"cannot listen on {host}, port {port}: {serving.why_not(exc)}"
    return None


def check_apart(file: config_file.ConfigFile) -> None:
    """Raises when the settings give both parts one address."""
    port = config.web_port(file.values)
    if port == config.mcp_port(file.values) and set(hosts(WEB, file)) & set(hosts(MCP, file)):
        raise ServiceError(f"port and mcp_port are both {port}. Give one of them another number in {file.path}")


def check_package() -> None:
    """Raises when the MCP server could not start for want of its package."""
    if importlib.util.find_spec("mcp") is None:
        raise ServiceError(
            "the MCP server needs the package mcp. install.sh of the release installs it with Orylunex: run it again."
            " In a clone: uv sync --extra mcp"
        )


def check_free(service: Service) -> None:
    """Raises when the part could not start now. Changes nothing."""
    taken = address_problem(service.part, service.file)
    if taken is not None:
        raise ServiceError(f"{taken}. {what_to_do(service)}")
    if service.part == MCP:
        return
    db = service.unit.db
    lock = lock_of(db)
    if not lock.exists():
        return
    try:
        held = take(lock)
    except BlockingIOError:
        raise ServiceError(f"Orylunex serves {db} already. Stop that one first") from None
    if held is not None:
        held.close()


def what_to_do(service: Service) -> str:
    """About an address that is taken."""
    if service.part == MCP:
        return (
            "If an MCP server runs there in a terminal, stop that one. If another program uses that port, write another"
            f" mcp_port in {service.file.path}"
        )
    return "If Orylunex runs there already, stop it first"


def launch(service: Service) -> bool:
    """Starts the stopped part and waits until it answers. False: it runs, and does not answer yet."""
    manager, file, name = service.manager, service.file, NAMES[service.part]
    taken = address_problem(service.part, file)  # another program that answers there must not pass for this one
    try:
        manager.start()
    except ServiceError as exc:
        raise ServiceError(f"{exc}\n{name} is stopped now. To try again: orylunex service start") from None
    if taken is not None:
        what = f" {what_to_do(service)}" if service.part == MCP else ""
        raise ServiceError(f"{name}: {taken}. The service tries again every {RETRY_SECONDS} seconds.{what}")
    begun = time.monotonic()
    first = None
    while (waited := time.monotonic() - begun) < ANSWER_WITHIN:
        pid = manager.pid()
        first = first or pid
        if pid != first or (pid is None and waited > STARTED_WITHIN):
            ends = "" if service.part == MCP else "; orylunex service uninstall ends that"  # of the web app too
            raise ServiceError(
                f"{name} did not stay up. The system tries again every {RETRY_SECONDS} seconds{ends}. Its last lines:"
                f"\n\n{manager.last_lines().rstrip()}"
            )
        if pid is not None and answers(service.part, file):
            return True
        time.sleep(0.2)
    return False


def answers(part: Part, file: config_file.ConfigFile) -> bool:
    answer = first_answer(part, file)
    return answer is not None and answer[0] < 500


def no_answer(part: Part, file: config_file.ConfigFile) -> str:
    """What to say of a part whose process is there, but which does not answer: it just started, or it fails and is
    started again and again. Empty when it answers."""
    if is_mcp_server(file) if part == MCP else answers(part, file):
        return ""
    return (
        f"{NAMES[part]} does not answer at {address(part, file)}. If it just started, look again in a moment. If it"
        " stays so, orylunex service logs says why"
    )


def is_mcp_server(file: config_file.ConfigFile) -> bool:
    """Whether an MCP server of Orylunex answers where the settings put it: it refuses a caller without a name, in words
    of its own. Which database it uses is not said."""
    answer = first_answer(MCP, file)
    if answer is None or answer[0] not in (401, 429):
        return False
    try:
        return bool(json.loads(answer[1]) == {"error": "unauthorized"})
    except ValueError:
        return False


def first_answer(part: Part, file: config_file.ConfigFile) -> tuple[int, bytes] | None:
    connection = http.client.HTTPConnection(address(part, file).removeprefix("http://"), timeout=2)
    try:
        connection.request("GET", "/mcp" if part == MCP else "/")
        answer = connection.getresponse()
        return answer.status, answer.read(200)
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def named(db: Path) -> str:
    """The option that names `db`, for a command to type; none for the default."""
    return "" if db == config.default_db() else f" --db {shlex.quote(str(db))}"


def whole(path: Path) -> Path:
    """From the root, without `..`; a link is not followed."""
    try:
        return Path(os.path.abspath(path))
    except FileNotFoundError:
        raise ServiceError("the current folder does not exist any more: go to another one") from None


def program() -> Path:
    """The command as it was started, its link not followed; else the one of the PATH."""
    started = whole(Path(sys.argv[0]))
    parts = started.parts
    of_pipx_run = "pipx" in parts and "venvs" not in parts
    if of_pipx_run or any(re.fullmatch(r"(archive|environments)-v\d+", part) for part in parts):
        raise ServiceError(
            "uvx and pipx run keep the command for a while only. Install Orylunex first: the README says how"
        )
    if started.name == "orylunex" and os.access(started, os.X_OK):
        return started
    found = shutil.which("orylunex")
    if found is None:
        raise ServiceError("the command orylunex is not found: type its full path")
    return whole(Path(found))


def check_variables(file: config_file.ConfigFile, db: Path) -> None:
    """Refuses variables of this terminal that say something else than the file: the service does not see them, and
    could, for example, look for the attachments in another folder."""
    lines = []
    for setting in config_file.SETTINGS:
        here = setting.read(os.environ, db)
        if not os.environ.get(setting.variable, "").strip():
            continue
        if isinstance(here, Path):
            here = here.absolute()
        if plain(here) != plain(setting.read(file.values, db)):
            value = list(here) if isinstance(here, tuple) else str(here) if isinstance(here, Path) else here
            lines.append(f"  {setting.key} = {json.dumps(value, ensure_ascii=False)}")
    if lines:
        folder = "" if file.path.parent.is_dir() else " (make its folder first)"
        raise ServiceError(
            f"the service would not see the ORYLUNEX_ variables of this terminal. In {file.path}{folder},"
            " write these lines, in place of those with the same name, then run this again:\n" + "\n".join(lines)
        )


def plain(value: object) -> object:
    """Names and addresses as they are compared, however they are written."""
    if isinstance(value, tuple):
        return frozenset(plain(name) for name in value)
    if not isinstance(value, str):
        return value
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return value.lower()
