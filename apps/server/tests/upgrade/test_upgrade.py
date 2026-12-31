"""`orylunex upgrade` (orylunex/upgrade_cli.py, upgrade/): what it refuses, in which order it works, and that Orylunex
runs again whatever fails. GitHub, uv and the service of the system are stood in for; the scripts and files are real."""

import hashlib
import http.server
import os
import re
import signal
import sys
import threading
from contextlib import closing
from pathlib import Path

import pytest
from databases import Org, held_open, titles

from orylunex import config_file, upgrade_cli
from orylunex.background.system import MCP, WEB, NotOursError, ServiceError, Unit
from orylunex.backups import copies as copies_module
from orylunex.backups import files as files_module
from orylunex.backups.repository import files_of_copy
from orylunex.backups.restore import backups_of
from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.core.files import lock_of, mcp_lock_of, take
from orylunex.runner.state import locks_folder
from orylunex.upgrade import installation as installation_module
from orylunex.upgrade import release as release_module
from orylunex.upgrade.release import SUMS, Release

ROOT = Path(__file__).parents[4]

# What install.sh of a release does here: it puts a command into the folders of uv that says its version, and writes
# down that somebody started the service with it.
SCRIPT = """\
echo "installs offline=${UV_OFFLINE:-} from=$ORYLUNEX_INSTALL_FROM" >> "$HOME/said"
[ -e "$HOME/offline-fails" ] && [ -n "${UV_OFFLINE:-}" ] && exit 1
case "$UV_TOOL_DIR" in "$HOME/uv/tools") [ -e "$HOME/fails" ] && { echo "the disk is full"; exit 1; };; esac
mkdir -p "$UV_TOOL_DIR/orylunex/bin" "$UV_TOOL_BIN_DIR"
cat > "$UV_TOOL_DIR/orylunex/bin/orylunex" <<'END'
PROGRAM
END
chmod +x "$UV_TOOL_DIR/orylunex/bin/orylunex"
cat > "$UV_TOOL_DIR/orylunex/uv-receipt.toml" <<END
[tool]
requirements = [{ name = "orylunex", path = "${ORYLUNEX_INSTALL_FROM#file://}/orylunex-VERSION-py3-none-any.whl" }]
entrypoints = [{ name = "orylunex", install-path = "$UV_TOOL_BIN_DIR/orylunex" }]
END
ln -sf "$UV_TOOL_DIR/orylunex/bin/orylunex" "$UV_TOOL_BIN_DIR/orylunex"
case "$UV_TOOL_DIR" in "$HOME/uv/tools") [ -e "$HOME/breaks" ] && rm "$UV_TOOL_DIR/orylunex/bin/orylunex";; esac
exit 0
"""


def program(version):
    return f"""\
#!/bin/sh
[ "$1" = --version ] && echo "orylunex {version}" && exit 0
echo "{version}: $*" >> "$HOME/said"
[ -e "$HOME/mcp-fails" ] && echo "Error: the MCP server did not stay up" && exit 3
[ ! -e "$HOME/does-not-start" ]
"""


class Service:
    """A service of the system."""

    def __init__(self, home, unit, part=WEB):
        self.home, self.unit, self.file, self.part = home, unit, home / f"unit-{part.name}", part
        self.process: int | None = 7
        self.waits = self.unreachable = False

    def check(self):
        if self.unreachable:
            raise ServiceError("log in there")

    def installed(self):
        return self.unit

    def pid(self):
        return self.process

    def retrying(self):
        return self.waits

    def stop(self):
        if self.process or self.waits:
            with (self.home / "said").open("a") as said:
                said.write("stop\n" if self.part == WEB else "stop mcp\n")
        self.process, self.waits = None, False


class World:
    def __init__(self, home, monkeypatch):
        self.home, self.monkeypatch = home, monkeypatch
        self.org = Org(home / ".orylunex")
        self.key = self.org.add("Old", b"old file")[0]
        self.tool = home / "uv/tools/orylunex"
        (self.tool / "bin").mkdir(parents=True)
        self.program = self.tool / "bin/orylunex"
        self.program.write_text(program("0.2.2"))
        self.program.chmod(0o755)
        self.commands = home / "commands"
        self.commands.mkdir()
        (self.commands / "orylunex").symlink_to(self.program)
        self.receipt()
        self.service = Service(home, Unit(self.commands / "orylunex", self.org.path))
        self.mcp = Service(home, None, MCP)
        self.mcp.process = None
        self.releases: dict[str, dict[str, bytes]] = {}
        self.newest = "0.3.0"
        self.release("0.3.0")
        self.asked: list[str] = []
        self.answers = ["yes"]

    def receipt(self, requirement='{ name = "orylunex", extras = ["mcp"], url = "https://x/y.whl" }'):
        (self.tool / "uv-receipt.toml").write_text(
            f"[tool]\nrequirements = [{requirement}]\n"
            f'entrypoints = [{{ name = "orylunex", install-path = "{self.commands}/orylunex" }}]\n'
        )

    def release(self, version, steps="# none\n0.2.0\n", says=None):
        files = {
            "install.sh": SCRIPT.replace("PROGRAM\n", program(says or version)).replace("VERSION", version).encode(),
            "constraints.txt": b"",
            f"orylunex-{version}-py3-none-any.whl": b"wheel",
            "steps-first.txt": steps.encode(),
        }
        sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items())
        self.releases[version] = {**files, SUMS: sums.encode()}

    def curl(self, *arguments):
        """As `release.curl`, which has tests of its own."""
        address = arguments[-1]
        self.asked.append(address)
        if address.endswith("/latest"):
            return f"https://github.com/o/r/releases/tag/v{self.newest}"
        version, name = re.search(r"/download/v([^/]+)/(.+)$", address).groups()
        Path(arguments[arguments.index("--output") + 1]).write_bytes(self.releases[version][name])
        return ""

    def answer(self, question):
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    @property
    def said(self):
        """What happened, in its order."""
        file = self.home / "said"
        return [re.sub(r" from=.*", "", line) for line in file.read_text().splitlines()] if file.exists() else []

    def flag(self, name):
        (self.home / name).touch()

    @property
    def copies(self):
        return sorted(self.org.folder.glob("backups/orylunex-*/*.before-upgrade-*.db"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    home = tmp_path.resolve() / "home"
    home.mkdir()
    for setting in config_file.SETTINGS:
        monkeypatch.delenv(setting.variable, raising=False)
    for name in ("ORYLUNEX_DB", "UV_OFFLINE", "UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "XDG_DATA_HOME", "XDG_BIN_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)
    made = World(home, monkeypatch)
    monkeypatch.setattr(sys, "prefix", str(made.tool))
    monkeypatch.setattr(upgrade_cli, "current", lambda: "0.2.2")
    monkeypatch.setattr(upgrade_cli, "system_manager", lambda part: made.mcp if part == MCP else made.service)
    monkeypatch.setattr(release_module, "curl", made.curl)
    monkeypatch.setattr(installation_module, "find_uv", lambda: Path("/usr/bin/uv"))
    monkeypatch.setattr("builtins.input", made.answer)
    return made


OFFLINE = "installs offline=1"
STARTED = "service start"


def test_it_tries_the_new_version_then_stops_copies_installs_and_starts(world, capfd):
    assert main(["upgrade"]) == 0
    assert world.said == ["installs offline=", "stop", OFFLINE, f"0.3.0: {STARTED}"]
    assert (
        f'url = "{release_module.REPOSITORY}/releases/download/v0.3.0/' in (world.tool / "uv-receipt.toml").read_text()
    )
    (copy,) = world.copies
    assert copy.name.startswith("orylunex.before-upgrade-0.2.2-") and titles(copy) == ["Old"]
    assert (copy.parent / "files" / world.key).read_bytes() == b"old file"
    out, err = capfd.readouterr()
    assert "Installed  Orylunex 0.2.2" in out and "blob/v0.3.0/CHANGELOG.md" in out and str(copy.parent) in out
    assert f"restore {copy}\n  orylunex service start" in err
    way = f"download/v0.2.2/install.sh | UV_TOOL_DIR={world.tool.parent} UV_TOOL_BIN_DIR={world.commands} sh\n"
    assert way in err  # another terminal may know nothing of the folders
    assert (world.commands / "orylunex").resolve() == world.program and world.program.read_text() == program("0.3.0")
    assert not list((world.home / "uv").glob(".orylunex-upgrade-*"))  # nothing of the trial is left
    assert backups_of(world.org.path, copy.parent.parent)[0][0][0] == copy  # orylunex restore lists it
    with take(lock_of(world.org.path)) as one, take(mcp_lock_of(world.org.path)) as other:
        assert one and other


def test_the_daily_backup_never_deletes_the_copy_or_its_files(world):
    assert main(["upgrade", "--yes"]) == 0
    (copy,) = world.copies
    found = copies_module.Copies(copy.parent, "orylunex")
    found.remove_old(copies_module.date(2040, 1, 1), 1)
    assert found.daily() == [] and found.names() == {world.key} and copy.exists()


def test_no_daily_backups_and_a_folder_of_ones_own(world, tmp_path):
    (tmp_path / "disk").mkdir()
    (world.org.folder / "config.toml").write_text(f'backups_kept = 0\nbackups_folder = "{tmp_path}/disk"')
    assert main(["upgrade", "--yes"]) == 0
    assert len(list(tmp_path.glob("disk/orylunex-*/orylunex.before-upgrade-0.2.2-*.db"))) == 1


def test_the_newest_already(world, capsys):
    for newest in ("0.2.2", "0.2.1"):
        world.newest = newest
        assert main(["upgrade"]) == 0
        assert "nothing to do" in capsys.readouterr().out
    assert world.said == [] and world.service.process


@pytest.mark.parametrize("answers", [["no"], [""], []])
def test_without_a_yes_nothing_changes(world, answers, capsys):
    world.answers = answers
    assert main(["upgrade"]) == 1
    assert "othing was changed" in "".join(capsys.readouterr())
    assert world.said == [] and not any(a.endswith(".whl") for a in world.asked)


def test_steps_to_do_first_are_asked_for_apart(world, capsys):
    world.newest = "0.4.0"
    world.release("0.4.0", steps="# why\n0.2.0\n0.2.2\n0.3.0  # agents\n0.4.0\n0.5.0\n")
    assert main(["upgrade", "--yes"]) == 1
    out, err = capsys.readouterr()
    assert "at 0.3.0, 0.4.0." in out and "--yes does not answer for that" in err and world.said == []
    world.answers = ["no", "yes"]
    assert main(["upgrade"]) == 1 and world.said == []
    world.answers = ["yes", "yes"]
    assert main(["upgrade"]) == 0


@pytest.mark.parametrize("name", ["install.sh", "constraints.txt", "orylunex-0.3.0-py3-none-any.whl"])
def test_a_damaged_file_stops_it_while_orylunex_runs(world, name, capsys):
    world.releases["0.3.0"][name] += b"x"
    assert main(["upgrade"]) == 1
    err = capsys.readouterr().err
    assert f"{name} of the release 0.3.0 came damaged" in err and "by hand" not in err
    assert world.said == []


def test_a_file_the_release_does_not_name(world, capsys):
    world.releases["0.3.0"][SUMS] = b"<html>"
    assert main(["upgrade"]) == 1
    assert "names no steps-first.txt" in capsys.readouterr().err


def test_a_version_that_does_not_run_here_is_found_before_the_stop(world, capsys):
    world.release("0.3.0", says="9.9.9")
    assert main(["upgrade"]) == 1
    err = capsys.readouterr().err
    assert "cannot run here" in err and "by hand" not in err  # by hand it would replace the one that works
    assert "stop" not in world.said and world.copies == []


def test_what_uses_the_database_is_in_the_way(world, capsys):
    orbit = locks_folder() / "p.lock"
    for lock, shared, said in ((mcp_lock_of(world.org.path), True, "Stop orylunex mcp"), (orbit, False, "Orbit runs")):
        with take(lock, shared=shared):
            assert main(["upgrade"]) == 1
        assert said in capsys.readouterr().err
    assert world.said == []


def test_serve_in_a_terminal_is_never_ended(world, capsys):
    world.service.unit = world.service.process = None
    with take(lock_of(world.org.path)):
        assert main(["upgrade"]) == 1
    assert "Ctrl-C in its terminal" in capsys.readouterr().err
    with held_open(world.org.path):
        assert main(["upgrade"]) == 1
    assert "is in use" in capsys.readouterr().err and world.said == []


def test_an_older_mcp_is_seen_once_the_service_stopped(world, capfd):
    with held_open(world.org.path):
        assert main(["upgrade"]) == 1
    err = capfd.readouterr().err
    assert "is in use" in err and "0.2.2 is still installed" in err and "It runs again" in err
    assert world.said == ["installs offline=", "stop", f"0.2.2: {STARTED}"] and world.copies == []


def with_mcp(world):
    """The MCP server in the background too, holding its lock until it is stopped."""
    world.mcp.unit, world.mcp.process = world.service.unit, 8
    lock = take(mcp_lock_of(world.org.path), shared=True)
    stop = world.mcp.stop

    def stop_and_let_go():
        stop()
        lock.close()

    world.mcp.stop = stop_and_let_go


def test_the_mcp_server_of_the_system_is_stopped_first_and_is_not_in_the_way(world, capfd):
    with_mcp(world)
    assert main(["upgrade"]) == 0
    assert world.said == ["installs offline=", "stop mcp", "stop", OFFLINE, f"0.3.0: {STARTED}"]
    err = capfd.readouterr().err
    assert "0.3.0 is installed" in err and "--transport http" not in err and "orylunex orbit" not in err


def test_a_forgotten_mcp_of_an_agent_is_found_while_the_web_app_still_runs(world, capfd):
    with_mcp(world)
    with take(mcp_lock_of(world.org.path), shared=True):
        assert main(["upgrade"]) == 1
    assert world.said == ["installs offline=", "stop mcp", f"0.2.2: {STARTED}"] and world.service.process
    err = capfd.readouterr().err
    assert "is in use" in err and "It runs again." in err


def test_only_the_mcp_server_does_not_come_back(world, capfd):
    """The upgrade is done all the same, and it says what is wrong."""
    with_mcp(world)
    world.flag("mcp-fails")
    assert main(["upgrade"]) == 0
    err = capfd.readouterr().err
    assert "the MCP server did not stay up" in err and "Orylunex runs, but the MCP server does not" in err
    assert "It did not start" not in err


def test_after_a_failure_the_mcp_server_that_stays_away_is_said(world, capfd):
    with_mcp(world)
    world.flag("fails")
    world.flag("mcp-fails")
    assert main(["upgrade"]) == 1
    assert "It runs again, but the MCP server does not: orylunex service status" in capfd.readouterr().err


def test_the_mcp_server_alone_is_not_called_orylunex(world, capfd):
    with_mcp(world)
    world.service.unit = world.service.process = None
    world.flag("mcp-fails")
    assert main(["upgrade"]) == 0
    err = capfd.readouterr().err
    assert "The MCP server does not run" in err and "Orylunex runs" not in err and "orylunex serve" in err


def test_both_stopped_are_started_with_one_command(world, capfd):
    with_mcp(world)
    world.service.process = None
    world.mcp.stop()
    (world.home / "said").unlink()
    assert main(["upgrade"]) == 0
    assert "Start both when you want: orylunex service start" in capfd.readouterr().err


def test_a_stopped_mcp_server_alone_is_started_after_the_web_app(world, capfd):
    with_mcp(world)
    world.mcp.stop()
    world.service.unit = world.service.process = None
    assert main(["upgrade"]) == 0
    err = capfd.readouterr().err
    assert err.index("serve\n") < err.index("Then the MCP server: orylunex service start")


def test_an_mcp_server_without_its_file_and_one_of_somebody_else(world, capsys, monkeypatch):
    world.mcp.process = 8
    assert main(["upgrade"]) == 1
    assert "First run orylunex service install" in capsys.readouterr().err

    def foreign():
        raise NotOursError("made by hand")

    monkeypatch.setattr(world.mcp, "installed", foreign)
    assert main(["upgrade"]) == 0
    assert "stop mcp" not in world.said


def test_an_mcp_server_of_another_installation_is_named(world, capsys):
    world.mcp.unit = Unit(Path("/opt/orylunex"), world.org.path, part=MCP)
    assert main(["upgrade"]) == 1
    err = capsys.readouterr().err
    assert "/opt/orylunex" in err and "orylunex service install" in err and world.said == []


def test_a_stopped_service_stays_stopped(world, capfd):
    world.service.process = None
    assert main(["upgrade"]) == 0
    assert world.said == ["installs offline=", OFFLINE] and len(world.copies) == 1
    assert "or orylunex service start" in capfd.readouterr().err


def test_a_service_that_waits_for_its_next_try_is_started(world):
    world.service.process, world.service.waits = None, True
    assert main(["upgrade"]) == 0
    assert world.said[-1] == f"0.3.0: {STARTED}"


def test_without_a_service_and_without_data(world, capfd):
    world.service.unit = world.service.process = None
    assert main(["--db", str(world.home / "none.db"), "upgrade"]) == 0
    out, err = capfd.readouterr()
    assert "nothing is copied" in out and "serve\n" in err and "service start" not in err
    assert not (world.home / "none.db").exists() and world.copies == []


def test_the_service_decides_what_is_upgraded(world, capsys):
    assert main(["--db", "other.db", "upgrade"]) == 1
    assert "Run this without --db" in capsys.readouterr().err
    world.service.unit = Unit(Path("/opt/orylunex"), world.org.path)
    assert main(["upgrade"]) == 1
    assert "/opt/orylunex upgrade" in capsys.readouterr().err
    world.service.unreachable = True
    assert main(["--db", str(world.org.path), "upgrade"]) == 0  # no service was ever made here
    world.service.file.touch()
    assert main(["upgrade"]) == 1
    assert "log in there" in capsys.readouterr().err


@pytest.mark.parametrize(
    "requirement",
    [
        '{ name = "orylunex", editable = "/x" }',
        '{ name = "orylunex", git = "https://x" }',
        '{ name = "orylunex", directory = "/x" }',
        '{ name = "orylunex" }, { name = "more" }',
    ],
)
def test_what_install_sh_did_not_install_is_not_replaced(world, requirement, capsys):
    world.receipt(requirement)
    assert main(["upgrade"]) == 1
    assert "in another way" in capsys.readouterr().err and world.asked == []


def test_an_installation_without_uv(world, capsys, monkeypatch):
    receipt = world.tool / "uv-receipt.toml"
    whole = receipt.read_text()
    monkeypatch.setattr(sys, "prefix", str(world.tool.with_name("other")))
    (world.tool.with_name("other")).mkdir()
    (world.tool.with_name("other") / "uv-receipt.toml").write_text(whole)
    assert main(["upgrade"]) == 1
    assert "in another way" in capsys.readouterr().err
    monkeypatch.setattr(sys, "prefix", str(world.tool))
    receipt.write_text("[tool]")
    assert main(["upgrade"]) == 1
    said = capsys.readouterr().err
    assert "does not say how" in said and "releases/latest/download/install.sh | sh" in said
    receipt.unlink()
    assert main(["upgrade"]) == 1
    assert "git pull" in capsys.readouterr().err  # the tests run from a clone

    class Known:
        def read_text(self, name):
            return None

    monkeypatch.setattr(installation_module, "distribution", lambda name: Known())
    for folder, said in (
        ("/h/pipx/venvs/orylunex", "pipx upgrade"),
        ("/h/uv/archive-v0/x", "uvx orylunex@latest"),
        ("/h/venv", "/h/venv/bin/python -m pip"),
    ):
        assert said in installation_module.why_not(Path(folder))


def test_a_disk_without_room_is_said_before_the_stop(world, capsys, monkeypatch):
    monkeypatch.setattr(files_module, "MIN_FREE_DISK_BYTES", 1 << 62)
    assert main(["upgrade"]) == 1
    assert "not enough free space" in capsys.readouterr().err and world.said == []


def test_an_installation_that_needs_the_network_again(world):
    world.flag("offline-fails")
    assert main(["upgrade"]) == 0
    assert world.said == ["installs offline=", "stop", OFFLINE, "installs offline=", f"0.3.0: {STARTED}"]


def test_a_failed_installation_starts_the_old_version_again(world, capfd):
    world.flag("fails")
    assert main(["upgrade"]) == 1
    err = capfd.readouterr().err
    assert "the disk is full" in err and "0.2.2 is still installed" in err and str(world.copies[0]) in err
    assert world.said[-1] == f"0.2.2: {STARTED}"


def test_an_installation_that_is_broken_says_how_to_repair_it(world, capfd):
    world.flag("breaks")
    assert main(["upgrade"]) == 1
    err = capfd.readouterr().err
    assert "cannot be started now" in err and "download/v0.2.2/install.sh | UV" in err and STARTED in err


def test_a_new_version_that_does_not_stay_up_says_the_way_back(world, capfd):
    world.flag("does-not-start")
    assert main(["upgrade"]) == 1
    err = capfd.readouterr().err
    assert "It did not start" in err and f"restore {world.copies[0]}" in err


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_a_stop_during_the_backup_starts_orylunex_again(world, number, monkeypatch, capfd):
    monkeypatch.setattr(copies_module.Copies, "write", lambda *args: os.kill(os.getpid(), number))
    first = signal.signal(number, signal.default_int_handler)  # a test runner in the background may ignore it
    before = signal.getsignal(number)
    assert main(["upgrade"]) == 1
    assert "it was stopped" in capfd.readouterr().err
    assert world.said[-1] == f"0.2.2: {STARTED}" and signal.getsignal(number) is before
    signal.signal(number, first)


def test_a_stop_during_the_installation_waits_for_its_end(world, monkeypatch):
    real = installation_module.install

    def install(*args, **more):
        if more:
            os.kill(os.getpid(), signal.SIGHUP)
        return real(*args, **more)

    monkeypatch.setattr(installation_module, "install", install)
    assert main(["upgrade"]) == 0


def test_a_closed_terminal_does_not_keep_it_stopped(world, monkeypatch):
    def closed(*args, **options):
        if world.service.process is None:
            raise OSError(5, "Input/output error")

    monkeypatch.setattr("builtins.print", closed)
    assert main(["upgrade", "--yes"]) == 1
    assert world.said[-1] == f"0.2.2: {STARTED}"


def test_two_at_once_and_what_a_killed_one_left(world, capsys):
    left = world.home / "uv/.orylunex-upgrade-abc"
    left.mkdir()
    with take(world.home / "uv/.orylunex-upgrade.lock"):
        assert main(["upgrade"]) == 1
    assert "another orylunex upgrade" in capsys.readouterr().err and left.exists()
    assert main(["upgrade"]) == 0 and not left.exists()


def test_a_second_copy_of_one_day_replaces_none(world):
    world.flag("fails")
    for _ in range(2):
        assert main(["upgrade", "--yes"]) == 1
    first, second = world.copies
    assert {second.stem, first.stem} == {second.stem.removesuffix("-2"), f"{second.stem.removesuffix('-2')}-2"}


def test_lost_files_are_said(world, capfd):
    world.org.store.delete(world.key)
    assert main(["upgrade"]) == 0
    assert "1 attached files are lost" in capfd.readouterr().err
    assert len(files_of_copy(world.copies[0])) == 1


def test_a_database_this_version_cannot_read(world, capsys):
    with closing(Database(world.org.path)) as db, db.transaction() as conn:
        conn.execute("PRAGMA user_version = 9999")
    assert main(["upgrade"]) == 1
    assert "newer version" in capsys.readouterr().err and world.said == []


def test_curl_and_what_it_says(monkeypatch, tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(folder))
    with pytest.raises(release_module.ReleaseError, match="curl cannot be run"):
        release_module.newest()
    fake = folder / "curl"
    fake.write_text('#!/bin/sh\necho "no network" >&2\nexit 6\n')
    fake.chmod(0o755)
    with pytest.raises(release_module.ReleaseError, match="no network"):
        release_module.newest()
    fake.write_text("#!/bin/sh\necho https://github.com/login\n")
    with pytest.raises(release_module.ReleaseError, match="does not say which"):
        release_module.newest()
    fake.write_text('#!/bin/sh\necho "$@" > "$0.said"\necho https://github.com/moved/r/releases/tag/v1.20.3\n')
    assert release_module.newest() == "1.20.3"
    assert "--location" in (folder / "curl.said").read_text() and "url_effective" in (folder / "curl.said").read_text()
    with pytest.raises(release_module.ReleaseError, match="not the version"):
        release_module.parsed("1.0.0rc1")


def test_uv_is_found_where_install_sh_looks(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("UV_INSTALL_DIR", "XDG_BIN_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    with pytest.raises(installation_module.UpgradeError, match="uv is not found"):
        installation_module.find_uv()
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/uv").touch(mode=0o755)
    assert installation_module.find_uv() == tmp_path / "bin/uv"


def test_the_versions_with_steps_are_in_the_changelog(world, tmp_path):
    text = (ROOT / "scripts/steps-first.txt").read_text()
    world.release("0.3.0", steps=text)
    named = Release("0.3.0", tmp_path).steps_first("0.0.1")
    assert named and all(f"\n## {version} " in (ROOT / "CHANGELOG.md").read_text() for version in named)


def test_the_newest_already_is_said_also_while_serve_runs(world, capsys):
    world.service.unit = world.service.process = None
    world.newest = "0.2.2"
    with take(lock_of(world.org.path)):
        assert main(["upgrade"]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_a_service_left_stopped_by_a_killed_upgrade_is_said(world, capsys):
    world.newest, world.service.process = "0.2.2", None
    assert main(["upgrade"]) == 0
    assert "The service is stopped. To start it" in capsys.readouterr().out


def test_a_service_that_is_still_ending_is_waited_for(world, monkeypatch, capfd):
    """Else `service start` finds it running, and it ends right after."""
    real = world.service.stop
    calls = []

    def stop():
        calls.append(1)
        if len(calls) == 1:
            os.kill(os.getpid(), signal.SIGINT)
        real()

    monkeypatch.setattr(world.service, "stop", stop)
    first = signal.signal(signal.SIGINT, signal.default_int_handler)  # a test runner in the background may ignore it
    try:
        assert main(["upgrade"]) == 1
    finally:
        signal.signal(signal.SIGINT, first)
    assert world.said[-2:] == ["stop", f"0.2.2: {STARTED}"] and "It runs again" in capfd.readouterr().err


def test_a_service_that_cannot_be_stopped_is_not_called_running(world, monkeypatch, capfd):
    def stop():
        raise ServiceError("bootout did not stop it")

    monkeypatch.setattr(world.service, "stop", stop)
    assert main(["upgrade"]) == 1
    assert "It may not run" in capfd.readouterr().err


def test_two_signals_in_a_row_and_one_that_nohup_ignores(world, monkeypatch):
    def killed(*args):
        for _ in range(3):
            os.kill(os.getpid(), signal.SIGTERM)

    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        monkeypatch.setattr(copies_module.Copies, "write", killed)
        assert main(["upgrade"]) == 1
        assert world.said[-1] == f"0.2.2: {STARTED}"
        monkeypatch.undo()
        with upgrade_cli.Signals():
            os.kill(os.getpid(), signal.SIGHUP)
    finally:
        signal.signal(signal.SIGHUP, before)


def test_what_it_runs_needs_no_terminal(tmp_path):
    done = installation_module.run_apart(["sh", "-c", "cat; echo said >&2; ps -o pgid= -p $$; echo $$"])
    said, group, process = done.stdout.split()
    assert (said, group) == ("said", process)
    assert installation_module.run_apart([str(tmp_path / "none")]).returncode == 127
    assert "within 0 seconds" in installation_module.run_apart(["sleep", "9"], within=0.1).stdout


def test_versions_are_numbers(world, monkeypatch):
    monkeypatch.setattr(upgrade_cli, "current", lambda: "0.9.1")
    world.newest = "0.10.0"
    world.release("0.10.0")
    assert main(["upgrade"]) == 0
    assert world.said[-1] == f"0.10.0: {STARTED}"


def test_places_that_cannot_be_written_to_are_said_before_the_stop(world, capsys, monkeypatch):
    """uv deletes the old version before it finds out."""
    deep = world.tool / "lib/orylunex/__pycache__"  # as `sudo orylunex` leaves it
    deep.mkdir(parents=True)
    for place in (world.commands, world.tool, world.tool / "bin", world.tool.parent, deep):
        place.chmod(0o555)
        try:
            assert main(["upgrade"]) == 1
        finally:
            place.chmod(0o755)
        assert f"{place} cannot be written to" in capsys.readouterr().err
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert main(["upgrade"]) == 1
    assert "without sudo" in capsys.readouterr().err and world.asked == []


def test_the_folder_of_the_tools_may_be_alone_on_its_disk(world):
    world.tool.parent.parent.chmod(0o555)
    try:
        assert main(["upgrade"]) == 0
    finally:
        world.tool.parent.parent.chmod(0o755)


def test_nobody_gets_to_the_database_from_the_stop_to_the_new_version(world, monkeypatch):
    held = []

    def install(*args, **more):
        if more:
            for lock in (lock_of(world.org.path), mcp_lock_of(world.org.path)):
                with pytest.raises(BlockingIOError):
                    take(lock)
                held.append(lock)
        return real(*args, **more)

    real = installation_module.install
    monkeypatch.setattr(installation_module, "install", install)
    assert main(["upgrade"]) == 0 and len(held) == 2


def test_an_old_version_that_does_not_start_again_is_said(world, capfd):
    world.flag("fails")
    world.flag("does-not-start")
    assert main(["upgrade"]) == 1
    assert "It may not run: orylunex service status" in capfd.readouterr().err


def test_a_new_version_that_cannot_be_had_leaves_the_way_by_hand(world, capsys):
    world.releases["0.3.0"][SUMS] = b"\xff\xfe"
    assert main(["upgrade"]) == 1
    assert "releases/latest/download/install.sh | UV_TOOL_DIR=" in capsys.readouterr().err


def test_uv_is_told_where_a_release_comes_from(tmp_path):
    """Its receipt would lead to the deleted download, and `uv tool upgrade` fail."""
    release = Release("0.3.0", tmp_path.resolve())
    place = installation_module.Installation(tmp_path, tmp_path)
    receipt = tmp_path / "uv-receipt.toml"
    rest = '\nentrypoints = [{ name = "orylunex", install-path = "/b/orylunex" }]\n'
    for quote in ('"', "'", '"""'):  # uv writes the path as it was given, also through a link
        path = f"{quote}/a link/{release.wheel}{quote}"
        receipt.write_text(f'requirements = [{{ name = "orylunex", path = {path} }}]{rest}')
        place._name_source(release)
        url = release.address(release.wheel)
        assert receipt.read_text() == f'requirements = [{{ name = "orylunex", url = "{url}" }}]{rest}'


def test_the_usual_place_needs_no_words(world, monkeypatch):
    usual = world.home / ".local"
    place = installation_module.Installation(usual / "share/uv/tools/orylunex", usual / "bin")
    assert place.by_hand("0.2.2").endswith("/releases/download/v0.2.2/install.sh | sh")
    monkeypatch.setenv("XDG_DATA_HOME", "/elsewhere")  # another terminal may not have it
    assert "UV_TOOL_DIR=" in place.by_hand("0.2.2")


@pytest.fixture
def server(monkeypatch):
    """Answers curl itself: /moved leads to an address without https."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code = 302 if "moved" in self.path else 200 if self.path.endswith("there") else 404
            self.send_response(code)
            self.send_header("Location", "/there")
            self.end_headers()
            self.wfile.write(b"text")

        def log_message(self, *args):
            pass

    made = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=made.serve_forever)
    thread.start()
    monkeypatch.setenv("no_proxy", "*")
    yield f"http://127.0.0.1:{made.server_port}"
    made.shutdown()
    thread.join()
    made.server_close()


def test_curl_takes_no_error_page_and_no_address_without_https(server, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".curlrc").write_text("include\n")
    file = tmp_path / "file"
    release_module.curl("--output", str(file), f"{server}/there")
    assert file.read_bytes() == b"text"
    for path in ("none", "moved"):
        with pytest.raises(release_module.ReleaseError):
            release_module.curl("--output", str(file), f"{server}/{path}")


def test_what_later_releases_must_keep(capsys):
    """An `orylunex upgrade` of any version from 0.2.2 on relies on these."""
    with pytest.raises(SystemExit):
        main(["--version"])
    assert re.fullmatch(r"orylunex \d+\.\d+\.\d+\n", capsys.readouterr().out)
    with pytest.raises(SystemExit) as done:
        main(["service", "start", "--help"])
    assert done.value.code == 0
    script, build = (ROOT / "install.sh").read_text(), (ROOT / "scripts/release.sh").read_text()
    assert "ORYLUNEX_INSTALL_FROM" in script and '"$from/constraints.txt"' in script
    assert '"$from/orylunex-$VERSION-py3-none-any.whl"' in script.replace("orylunex[mcp] @ ", "")
    names = 'constraints.txt install.sh "orylunex-$version-py3-none-any.whl" steps-first.txt >SHA256SUMS'
    assert f"shasum -a 256 {names}" in build
