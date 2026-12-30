"""The installation this command runs from, a tool of uv that install.sh made; and what puts another version there."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from importlib.metadata import distribution, version
from pathlib import Path

from orylunex.upgrade.models import UpgradeError
from orylunex.upgrade.release import REPOSITORY, SCRIPT, Release

RECEIPT = "uv-receipt.toml"
NOT_A_WHEEL = {"directory", "editable", "git"}
PLACES = ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR")


def current() -> str:
    return version("orylunex")


def why_not(folder: Path) -> str:
    """How an Orylunex is upgraded that install.sh did not install."""
    source = json.loads(distribution("orylunex").read_text("direct_url.json") or "{}")
    if source.get("dir_info", {}).get("editable"):
        return "it runs from a clone of the repository: git pull there, then follow its README"
    if "pipx" in folder.parts:
        return "pipx installed it: stop it, then pipx upgrade orylunex"
    if any(part.startswith(("archive-v", "environments-v")) for part in folder.parts):
        return "uvx runs it without an installation: uvx orylunex@latest gets the newest"
    return f"install.sh did not install it. Stop it, then use what did, such as {folder}/bin/python -m pip"


@dataclass(frozen=True)
class Installation:
    folder: Path
    """The environment uv made for Orylunex."""
    commands: Path
    """The folder uv put the command `orylunex` in."""

    @classmethod
    def here(cls) -> "Installation":
        """UpgradeError: this is none that install.sh can replace."""
        folder = Path(sys.prefix)
        try:
            receipt = tomllib.loads((folder / RECEIPT).read_text(encoding="utf-8"))["tool"]
            needed = {tool["name"]: tool for tool in receipt["requirements"]}
            command = next(Path(made["install-path"]) for made in receipt["entrypoints"] if made["name"] == "orylunex")
        except FileNotFoundError:
            raise UpgradeError(f"this Orylunex cannot upgrade itself: {why_not(folder)}") from None
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            again = f"curl -LsSf {REPOSITORY}/releases/latest/download/{SCRIPT} | sh"
            raise UpgradeError(
                f"{folder / RECEIPT} does not say how Orylunex was installed. If install.sh did it, stop Orylunex and"
                f' run "{again}" yourself'
            ) from None
        if folder.name != "orylunex" or needed.keys() != {"orylunex"} or needed["orylunex"].keys() & NOT_A_WHEEL:
            raise UpgradeError(
                "uv installed this Orylunex in another way than install.sh does, such as with more packages beside it."
                " Stop it, then upgrade it as you installed it"
            )
        return cls(folder, command.parent)

    @property
    def program(self) -> Path:
        return self.folder / "bin" / "orylunex"

    def check(self) -> None:
        """UpgradeError: another user has to do it. uv deletes the old version before it finds that out."""
        if self.folder.stat().st_uid != os.geteuid():
            raise UpgradeError(f"{self.folder} belongs to {owner_of(self.folder)}. Run this as that user, without sudo")
        inside = (Path(folder) for folder, _, _ in os.walk(self.folder))
        for path in (self.folder.parent, self.commands, *inside):
            if not os.access(path, os.W_OK | os.X_OK):
                raise UpgradeError(f"{path} cannot be written to by you, and the new version goes there")

    def by_hand(self, version: str | None) -> str:
        """The command that installs a version in this place, for a terminal that may know nothing of it. None: the
        newest."""
        release = f"download/v{version}" if version else "latest/download"
        usual = Path.home() / ".local"
        moved = any(os.environ.get(name) for name in ("XDG_DATA_HOME", "XDG_BIN_HOME", *PLACES))
        places = ""
        if moved or (self.folder.parent, self.commands) != (usual / "share" / "uv" / "tools", usual / "bin"):
            folders = zip(PLACES, (self.folder.parent, self.commands), strict=True)
            places = "".join(f"{name}={shlex.quote(str(folder))} " for name, folder in folders)
        return f"curl -LsSf {REPOSITORY}/releases/{release}/{SCRIPT} | {places}sh"

    def is_run_by(self, program: Path) -> bool:
        return os.path.realpath(program) == os.path.realpath(self.program)

    def version_now(self) -> str | None:
        return version_of(self.program)

    def try_out(self, release: Release, folder: Path) -> None:
        """Installs the downloaded release into `folder`, and starts it there: every library is downloaded then."""
        why = install(release, folder / "tools", folder / "bin")
        found = version_of(folder / "bin" / "orylunex")
        if why is not None or found != release.version:
            raise UpgradeError(f"Orylunex {release.version} cannot run here:\n{why or 'it does not start'}")

    def replace(self, release: Release) -> str | None:
        """Installs the release in the place of this one: after `try_out`, without a network. Why that failed, or None.
        Nothing may be imported afterwards: the files of this version are gone."""
        why = install(release, self.folder.parent, self.commands, UV_OFFLINE="1")
        if why is not None:
            why = install(release, self.folder.parent, self.commands)
        if why is None:
            self._name_source(release)
        return why

    def _name_source(self, release: Release) -> None:
        """uv wrote down the downloaded wheel, which is deleted, and `uv tool upgrade` would look for it. The address is
        what it writes for install.sh by itself."""
        receipt = self.folder / RECEIPT
        path = rf', path = ("""|"|\')[^\n]*?{re.escape(release.wheel)}\1'
        with suppress(OSError, UnicodeError):
            text = receipt.read_text(encoding="utf-8")
            draft = receipt.with_name(f".{RECEIPT}")
            draft.write_text(re.sub(path, f', url = "{release.address(release.wheel)}"', text), "utf-8")
            draft.replace(receipt)


def owner_of(path: Path) -> str:
    try:
        return path.owner()
    except (KeyError, OSError):
        return "another user"


def find_uv() -> Path:
    """As install.sh looks for it, which would ask to install it."""
    environ = os.environ
    folders = [environ.get("UV_INSTALL_DIR"), environ.get("XDG_BIN_HOME"), Path.home() / ".local" / "bin"]
    if data := environ.get("XDG_DATA_HOME"):
        folders.insert(2, Path(data).parent / "bin")
    found = shutil.which("uv") or next((f for d in folders if d and (f := shutil.which("uv", path=str(d)))), None)
    if found is None:
        raise UpgradeError("uv is not found, which installs Orylunex: https://docs.astral.sh/uv/")
    return Path(found)


def install(release: Release, tools: Path, commands: Path, **more: str) -> str | None:
    """Runs the install.sh of the release on its downloaded files. What it says when it fails."""
    environ: Mapping[str, str] = {
        **os.environ,
        "PATH": f"{find_uv().parent}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
        "ORYLUNEX_INSTALL_FROM": release.folder.as_uri(),
        "UV_TOOL_DIR": str(tools),
        "UV_TOOL_BIN_DIR": str(commands),
        **more,
    }
    done = run_apart(["sh", str(release.folder / SCRIPT)], environ)
    return None if done.returncode == 0 else done.stdout.strip()


def run_apart(
    command: list[str], environ: Mapping[str, str] | None = None, *, within: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Neither Ctrl-C nor a terminal that is closed reaches it: this command knows what to do then, and Python does not
    even start on a terminal that is gone."""
    try:
        return subprocess.run(
            command,
            env=environ,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
            start_new_session=True,
            timeout=within,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(command, 127, f"{command[0]}: {exc.strerror}")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, f"{command[0]} did not end within {within:.0f} seconds")


def version_of(program: Path) -> str | None:
    """None: it does not start."""
    done = run_apart([str(program), "--version"], within=60)
    found = re.search(r"^orylunex (\S+)$", done.stdout, re.MULTILINE)
    return found[1] if done.returncode == 0 and found else None
