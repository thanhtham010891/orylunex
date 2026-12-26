"""`orylunex service`, over stand-ins for launchd and systemd: no command of the system is ever run."""

import os
import platform
import plistlib
import re
import shlex
import socket
import subprocess
from pathlib import Path

import pytest

from orylunex import service_cli
from orylunex.background import launchd, system, systemd
from orylunex.background.system import ServiceError, Unit
from orylunex.cli import main
from orylunex.config_file import SETTINGS
from orylunex.core import serving
from orylunex.core.files import take

ODD = '/home/ana/my "da$HOME %h\\t/$$x'


class FakeSystem:
    """Answers launchctl, systemctl, loginctl, journalctl and tail as they would for one service."""

    def __init__(self, home):
        self.home = home
        self.known = None  # the unit file, as systemd last read it
        self.trying = False
        self.asked: list[str] = []
        self.process: int | None = None  # that of the service
        self.next = 100
        self.loaded = False
        self.reachable = True
        self.crashes = False
        self.lingers_on_request = True
        self.lingers = False
        self.enabled = False
        self.folder = home / ".config"  # that of systemd
        self.elsewhere = ""  # a unit of the same name, in another folder of systemd

    def run(self, command, **options):
        line = " ".join(command)
        self.asked.append(line)
        code, out = self.answer(line)
        return subprocess.CompletedProcess(command, code, out, "" if code == 0 else "refused by the test")

    def answer(self, line: str) -> tuple[int, str]:
        if re.search(r"launchctl print gui/\d+$|UnitPath", line):
            folders = f'"{self.folder}/systemd/user.control" /run/user/1/systemd/user.control /etc/systemd/user\n'
            return (0 if self.reachable else 1), folders
        if "FragmentPath" in line:
            return 0, f"{self.elsewhere}\n"
        if "UnitFileState" in line:
            return 0, "enabled\n" if self.enabled else "disabled\n"
        if re.search("--user (enable|disable)", line):
            self.enabled = "enable " in line
        file = service_file(self.home)
        if "bootstrap" in line and (self.loaded or file is None):
            return 5, ""  # as launchd: "Input/output error"
        if "daemon-reload" in line:
            self.known = file and file.read_text()
        if "--user start" in line and (self.known is None or self.known != file.read_text()):
            return 5, ""
        if "ActiveState" in line:
            return 0, "activating\n" if self.trying else "inactive\n"
        if "launchctl print" in line:
            return (0 if self.loaded else 113), f"\tstate = x\n\tpid = {self.process}\n" if self.process else ""
        if "--property=MainPID" in line:
            return 0, f"{self.process or 0}\n"
        if "bootstrap" in line or "--user start" in line:
            self.loaded = True
            self.next += 1
            self.process = None if self.crashes else self.next
            self.trying = self.crashes
        elif "bootout" in line or "--user stop" in line or "disable --now" in line:
            self.loaded, self.process, self.trying = False, None, False
        elif "enable-linger" in line:
            self.lingers = self.lingers_on_request
        elif line.startswith(("journalctl", "tail")):
            return 0, "the last words\n"
        return 0, ""

    @property
    def changes(self) -> list[str]:
        return [line for line in self.asked if not re.search(r"print|show|journalctl|tail", line)]

    def since(self, count: int) -> list[str]:
        """The changes after the first `count`, the user and the folders left out."""
        told = (re.sub(r"gui/\d+(/local.orylunex)?|/\S+", "", line) for line in self.changes[count:])
        return [line.split(" enable-linger")[0].strip() for line in told]


@pytest.fixture(params=["Darwin", "Linux"])
def fake(request, tmp_path, monkeypatch):
    made = FakeSystem(tmp_path)
    monkeypatch.setattr(subprocess, "run", made.run)
    monkeypatch.setattr(platform, "system", lambda: request.param)
    monkeypatch.setattr(service_cli, "answers", lambda file: made.process is not None)
    monkeypatch.setattr(service_cli, "address_problem", lambda file: None)
    monkeypatch.setattr(service_cli, "STARTED_WITHIN", 0.0)
    monkeypatch.setattr(launchd, "STOP_WITHIN", 0.3)
    monkeypatch.setattr(systemd, "lingers", lambda name: made.lingers)
    real = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda self: str(self) == "/run/systemd/system" or real(self))
    for setting in SETTINGS:
        monkeypatch.delenv(setting.variable, raising=False)
    for name in ("ORYLUNEX_DB", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    command = tmp_path / "bin" / "orylunex"
    command.parent.mkdir()
    command.touch(mode=0o755)
    monkeypatch.setattr("sys.argv", [str(command)])
    monkeypatch.chdir(tmp_path)
    return made


@pytest.fixture
def org(tmp_path):
    folder = tmp_path / ".orylunex"
    folder.mkdir(mode=0o700)
    return folder


def service_file(home: Path) -> Path | None:
    places = (home / "Library/LaunchAgents/local.orylunex.plist", home / ".config/systemd/user/orylunex.service")
    return next((place for place in places if place.exists()), None)


def service(*args):
    return main(["service", *args])


def test_install_starts_it_and_says_what_comes_next(fake, tmp_path, capsys):
    assert service("install") == 0
    out = capsys.readouterr().out
    assert "in the background: http://127.0.0.1:8764" in out
    assert "orylunex account setup" in out
    assert fake.process is not None
    assert service("status") == 0
    out = capsys.readouterr().out
    assert f"running, process {fake.process}" in out
    assert str(tmp_path / ".orylunex/orylunex.db") in out
    assert str(service_file(tmp_path)) in out


def test_install_again_replaces_it_and_keeps_one(fake, tmp_path, org):
    assert service("install") == 0
    first = fake.process
    (org / "orylunex.db").touch()
    assert service("install") == 0
    assert fake.process != first


def test_the_settings_come_from_the_file(fake, org, capsys):
    (org / "config.toml").write_text('host = "192.168.1.20"\nport = 9000')
    assert service("install") == 0
    assert "http://192.168.1.20:9000" in capsys.readouterr().out


def test_variables_the_service_would_not_see_are_refused(fake, tmp_path, org, capsys, monkeypatch):
    (org / "config.toml").write_text("max_files_mb = 5\nscheduler_interval = 7")
    monkeypatch.setenv("ORYLUNEX_PORT", "9000")
    monkeypatch.setenv("ORYLUNEX_FILES", "papers")
    monkeypatch.setenv("ORYLUNEX_SECURE_COOKIES", "1")
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "a.example, b.example")
    monkeypatch.setenv("ORYLUNEX_SCHEDULER_INTERVAL", "8")
    monkeypatch.setenv("ORYLUNEX_MAX_FILES_MB", "5")  # as the file says
    monkeypatch.setenv("ORYLUNEX_MCP_PORT", "8765")  # as the default
    monkeypatch.setenv("ORYLUNEX_TOKEN", "a-secret")
    assert service("install") == 1
    err = capsys.readouterr().err
    lines = [line.strip() for line in err.splitlines()[1:]]
    assert lines == [
        f'files = "{tmp_path}/papers"',
        "port = 9000",
        "secure_cookies = true",
        'allowed_hosts = ["a.example", "b.example"]',
        "scheduler_interval = 8",
    ]
    assert "a-secret" not in err
    assert (fake.changes, service_file(tmp_path)) == ([], None)
    # Written as it says, they are the file's, and nothing is in the way.
    (org / "config.toml").write_text("\n".join(["max_files_mb = 5", *lines]))
    assert service("install") == 0


def test_a_database_that_is_served_is_refused(fake, tmp_path, org, capsys):
    held = take(org / "orylunex.db.lock")
    try:
        assert service("install") == 1
    finally:
        held.close()
    assert "Stop that one first. Nothing was changed" in capsys.readouterr().err
    assert (fake.changes, service_file(tmp_path)) == ([], None)


def test_a_database_that_is_served_through_a_link_is_refused(fake, tmp_path, org, capsys):
    (tmp_path / "real.db").touch()
    (org / "orylunex.db").symlink_to(tmp_path / "real.db")
    held = take(tmp_path / "real.db.lock")
    try:
        assert service("install") == 1
    finally:
        held.close()
    assert "Stop that one first" in capsys.readouterr().err


def test_an_address_that_is_taken_is_refused(fake, tmp_path, org, capsys, monkeypatch):
    monkeypatch.undo()  # the real check of the address; what follows is set again
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", fake.run)
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        (org / "config.toml").write_text(f"port = {port}")
        file = service_cli.config_file.read(org / "orylunex.db")
        with pytest.raises(ServiceError, match=f"port {port}: Address already in use.*Nothing was changed"):
            service_cli.check_free(file, org / "orylunex.db")
    service_cli.check_free(file, org / "orylunex.db")
    assert sorted(p.name for p in org.iterdir()) == ["config.toml"]


def test_a_mistake_in_the_file_leaves_what_runs(fake, org, capsys):
    assert service("install") == 0
    before, asked = fake.process, len(fake.changes)
    (org / "config.toml").write_text("secure_cookie = true")
    for command in ("restart", "install"):
        assert service(command) == 1
        assert "Did you mean secure_cookies?" in capsys.readouterr().err
    assert (fake.process, len(fake.changes)) == (before, asked)
    assert service("status") == 0
    assert "unknown: " in capsys.readouterr().out


def test_stop_start_and_restart(fake, capsys):
    assert service("install") == 0
    first = fake.process
    assert service("start") == 0
    assert "runs already" in capsys.readouterr().out
    assert fake.process == first
    assert service("restart") == 0
    assert fake.process not in (None, first)
    assert service("stop") == 0
    assert fake.process is None
    assert service("status") == 1
    assert "stopped" in capsys.readouterr().out
    assert service("start") == 0
    assert fake.process is not None


def test_one_that_does_not_stay_up_says_its_last_words(fake, capsys):
    fake.crashes = True
    assert service("install") == 1
    err = capsys.readouterr().err
    assert "did not stay up" in err
    assert err.endswith("the last words\n")


def test_one_that_is_slow_is_no_failure(fake, capsys, monkeypatch):
    monkeypatch.setattr(service_cli, "answers", lambda file: False)
    monkeypatch.setattr(service_cli, "ANSWER_WITHIN", 0.3)
    assert service("install") == 0
    assert "does not answer yet" in capsys.readouterr().out


def test_another_program_at_the_new_address_does_not_pass_for_it(fake, capsys, monkeypatch):
    assert service("install") == 0
    monkeypatch.setattr(service_cli, "address_problem", lambda file: "cannot listen on 127.0.0.1, port 80: taken")
    assert service("restart") == 1
    assert "port 80: taken. The service tries again" in capsys.readouterr().err


def test_uninstall_leaves_the_data(fake, tmp_path, org, capsys):
    (org / "config.toml").write_text("port = 9000")
    (org / "orylunex.db").write_text("data")
    assert service("install") == 0
    assert service("uninstall") == 0
    assert (fake.process, service_file(tmp_path)) == (None, None)
    assert {"config.toml", "orylunex.db"} <= {p.name for p in org.iterdir()}
    assert service("uninstall") == 0
    assert "There is no service." in capsys.readouterr().out


@pytest.mark.parametrize("command", ["status", "start", "stop", "restart", "logs"])
def test_without_a_service(fake, capsys, command):
    assert service(command) == 1
    assert "orylunex service install" in capsys.readouterr().err
    assert fake.changes == []


def test_it_keeps_its_database(fake, tmp_path, capsys, monkeypatch):
    """Whatever ORYLUNEX_DB says later; --db can only name the same one."""
    monkeypatch.setenv("ORYLUNEX_DB", "a/o.db")
    assert service("install") == 0
    monkeypatch.setenv("ORYLUNEX_DB", "b/o.db")
    capsys.readouterr()
    assert service("restart") == 0
    assert main(["--db", "x/../a/o.db", "service", "status"]) == 0
    assert f"Database  {tmp_path}/a/o.db" in capsys.readouterr().out
    before = fake.process
    for command in ("restart", "stop", "uninstall", "install"):
        assert main(["--db", "b/o.db", "service", command]) == 1
        assert f"{tmp_path}/a/o.db" in capsys.readouterr().err
    assert fake.process == before


@pytest.mark.parametrize(
    "text", ["", "not a service", "<plist><dict></plist>", "[Service]\nExecStart=/bin/orylunex serve"]
)
def test_a_file_somebody_else_made_is_left_alone(fake, tmp_path, capsys, text):
    assert service("install") == 0
    path = service_file(tmp_path)
    path.write_text(text)
    asked = len(fake.changes)
    for command in ("install", "uninstall", "status"):
        assert service(command) == 1
        assert "was not made by orylunex service install" in capsys.readouterr().err
    assert (path.read_text(), len(fake.changes)) == (text, asked)


def test_where_the_services_cannot_be_reached(fake, capsys):
    fake.reachable = False
    assert service("install") == 1
    assert "log in" in capsys.readouterr().err
    assert fake.changes == []


def test_other_systems(fake, capsys, monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    assert service("install") == 1
    assert "Use orylunex serve instead" in capsys.readouterr().err


def test_logs(fake, tmp_path, capsys):
    assert service("install") == 0
    (tmp_path / "Library/Logs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "Library/Logs/orylunex.log").touch()
    assert service("logs") == 0
    assert "100" in fake.asked[-1]
    assert service("logs", "-f") == 0
    assert "-F" in fake.asked[-1] or "--follow" in fake.asked[-1]


def test_the_command_is_kept_as_a_link(fake, tmp_path, capsys, monkeypatch):
    """What it leads to moves with an upgrade."""
    link = tmp_path / "links" / "orylunex"
    link.parent.mkdir()
    link.symlink_to(tmp_path / "bin" / "orylunex")
    monkeypatch.setattr("sys.argv", ["links/orylunex"])
    assert service("install") == 0
    assert f"Command:  {link}" in capsys.readouterr().out


UNIT = Unit(Path("/home/ana/a $HOME %h/orylunex"), Path(f"{ODD}/o.db"), ("ORYLUNEX_DB", "ORYLUNEX_PORT"))


def test_the_plist_says_the_service_again(fake, tmp_path):
    manager = launchd.Launchd()
    manager.write(UNIT)
    assert manager.installed() == UNIT
    made = plistlib.loads(manager.file.read_bytes())
    assert made["ProgramArguments"] == ["/home/ana/a $HOME %h/orylunex", "--db", f"{ODD}/o.db", "serve"]
    log = str(tmp_path / "Library/Logs/orylunex.log")
    assert made == {
        "Label": "local.orylunex",
        "ProgramArguments": UNIT.arguments,
        # The last two hide what the session may hold.
        "EnvironmentVariables": {"PATH": UNIT.search_path, "ORYLUNEX_DB": "", "ORYLUNEX_PORT": ""},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "ExitTimeOut": 20,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }
    assert launchd.EXIT_WITHIN > serving.STOP_WITHIN
    assert manager.file.stat().st_mode & 0o777 == 0o644


def test_the_unit_file_says_the_service_again(fake):
    text = systemd.unit_file(UNIT)
    assert systemd.unit_of(text) == UNIT
    # As systemd 252 read it for real: $ is doubled in the options, not in the path of the program or in PATH.
    assert 'ExecStart="/home/ana/a $HOME %%h/orylunex" "--db" ' in text
    assert '"/home/ana/my \\"da$$HOME %%h\\\\t/$$$$x/o.db" "serve"' in text
    assert (
        text.partition("[Unit]")[2]
        == """
Description=Orylunex
StartLimitIntervalSec=0

[Service]
ExecStart="/home/ana/a $HOME %%h/orylunex" "--db" "/home/ana/my \\"da$$HOME %%h\\\\t/$$$$x/o.db" "serve"
Environment="PATH=/home/ana/a $HOME %%h:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
UnsetEnvironment=ORYLUNEX_DB ORYLUNEX_PORT
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
"""
    )


def test_a_long_log_makes_room_on_macos(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(launchd, "MAX_LOG_BYTES", 3)
    manager = launchd.Launchd()
    manager.log.parent.mkdir(parents=True)
    manager.write(UNIT)
    manager.log.write_text("abc")
    manager.start()
    assert manager.log.read_text() == "abc"
    manager.stop()
    manager.log.write_text("abcd")
    manager.start()
    assert not manager.log.exists()
    assert manager.log.with_name("orylunex.log.1").read_text() == "abcd"


@pytest.mark.parametrize("allowed", [True, False])
def test_linger(fake, capsys, allowed):
    """Before the first start, which may fail: a later one says nothing of it."""
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    fake.lingers_on_request, fake.crashes = allowed, True
    assert service("install") == 1
    assert sum("--no-ask-password enable-linger" in line for line in fake.changes) == 1
    capsys.readouterr()
    assert service("status") == 1
    assert ("sudo loginctl enable-linger" in capsys.readouterr().out) == (not allowed)


def test_a_refusal_of_the_system_is_said(fake, capsys, monkeypatch):
    answer = fake.answer
    monkeypatch.setattr(
        fake, "answer", lambda line: (5, "") if re.search("bootstrap|--user start", line) else answer(line)
    )
    assert service("install") == 1
    assert "failed: refused by the test" in capsys.readouterr().err


def test_a_command_the_system_does_not_have(monkeypatch):
    def missing(*args, **options):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(ServiceError, match="systemctl: No such file or directory"):
        system.tell("systemctl", "--user", "start", "orylunex")


def test_an_answer_is_waited_for_at_the_address_of_the_file(org):
    """Over real HTTP: an answer of any kind but a failure of the server."""
    import http.server
    import threading

    statuses = [200, 404, 500]

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(statuses.pop(0))
            self.end_headers()

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Page) as server:
        thread = threading.Thread(target=lambda: [server.handle_request() for _ in range(3)])
        thread.start()
        (org / "config.toml").write_text(f"port = {server.server_port}")
        file = service_cli.config_file.read(org / "orylunex.db")
        assert [service_cli.answers(file) for _ in range(3)] == [True, True, False]
        thread.join()
    assert not service_cli.answers(file)


def test_the_session_of_systemd_is_found(monkeypatch):
    """After su, nothing says where the user's systemd is."""
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(Path, "is_dir", lambda self: str(self).startswith("/run/user/"))
    assert system.environment()["XDG_RUNTIME_DIR"] == f"/run/user/{os.getuid()}"


@pytest.mark.parametrize("folder", ['a"b', "a'b", "a\\b"])
def test_a_command_systemd_cannot_run_changes_nothing(tmp_path, folder):
    with pytest.raises(ServiceError, match="no command with a quote or a backslash"):
        systemd.unit_file(Unit(tmp_path / folder / "orylunex", tmp_path / "o.db"))


def test_a_service_the_system_cannot_read_is_removed_too(fake, tmp_path, monkeypatch):
    assert service("install") == 0
    answer = fake.answer
    monkeypatch.setattr(fake, "answer", lambda line: (answer(line)[0] or 1, "") if "disable" in line else answer(line))
    assert service("uninstall") == 0
    assert service_file(tmp_path) is None


STOP = {"Darwin": ["launchctl bootout"], "Linux": ["systemctl --user stop orylunex.service"]}
START = {
    "Darwin": ["launchctl enable", "launchctl bootstrap"],
    "Linux": ["systemctl --user enable orylunex.service", "systemctl --user start orylunex.service"],
}
WRITE = {"Darwin": [], "Linux": ["systemctl --user daemon-reload", "systemctl --user enable orylunex.service"]}
FIRST_STOP = {"Darwin": [], "Linux": STOP["Linux"]}
LINGER = {"Darwin": [], "Linux": ["loginctl --no-ask-password"]}
REMOVE = {
    "Darwin": STOP["Darwin"],
    "Linux": ["systemctl --user disable --now orylunex.service", "systemctl --user daemon-reload"],
}


def test_what_the_system_is_told_and_when(fake):
    """Written before it is stopped: a refusal of the file leaves what runs."""
    on = platform.system()
    steps = [
        ("install", WRITE[on] + LINGER[on] + FIRST_STOP[on] + START[on]),
        ("install", WRITE[on] + STOP[on] + START[on]),
        ("start", []),
        ("restart", STOP[on] + START[on]),
        ("stop", STOP[on]),
        ("start", FIRST_STOP[on] + START[on]),
        ("uninstall", REMOVE[on]),
    ]
    for command, told in steps:
        count = len(fake.changes)
        assert service(command) == 0
        assert fake.since(count) == told, command


def test_a_stop_that_the_system_does_not_confirm_is_no_stop(fake, tmp_path, capsys, monkeypatch):
    """Else a database could be moved from under a server that runs."""
    assert service("install") == 0
    answer = fake.answer
    unsure = re.compile(r"launchctl print gui/\d+/|bootout|MainPID|--user stop|disable")
    monkeypatch.setattr(fake, "answer", lambda line: (1, "") if unsure.search(line) else answer(line))
    for command in ("stop", "uninstall", "status"):
        assert service(command) == 1
        assert capsys.readouterr().err.startswith("Error: ")
    assert service_file(tmp_path) is not None


def test_a_service_that_goes_on_is_not_removed(fake, tmp_path, monkeypatch):
    assert service("install") == 0
    answer = fake.answer
    monkeypatch.setattr(fake, "answer", lambda line: (1, "") if re.search("bootout|disable", line) else answer(line))
    assert service("uninstall") == 1
    assert service_file(tmp_path) is not None


def test_status_tells_a_failure_from_a_stop(fake, capsys):
    fake.crashes = True
    assert service("install") == 1
    capsys.readouterr()
    assert service("status") == 1
    assert "failed: the system tries again every 10 seconds" in capsys.readouterr().out
    fake.crashes = False
    assert service("start") == 0


def test_a_process_replaced_while_waiting_has_failed(fake, capsys, monkeypatch):
    """The system may start the next one between two looks."""
    pids = iter([None, 7, 7, 8])
    monkeypatch.setattr(launchd.Launchd, "pid", lambda self: next(pids))
    monkeypatch.setattr(systemd.Systemd, "pid", lambda self: next(pids))
    monkeypatch.setattr(service_cli, "answers", lambda file: False)
    assert service("install") == 1
    assert "did not stay up" in capsys.readouterr().err


def test_an_answer_without_its_own_process_is_not_its_own(fake, monkeypatch):
    fake.crashes = True
    monkeypatch.setattr(service_cli, "answers", lambda file: True)
    assert service("install") == 1


def test_start_looks_at_the_address_first(fake, capsys, monkeypatch):
    assert service("install") == 0
    assert service("stop") == 0
    monkeypatch.setattr(service_cli, "address_problem", lambda file: "cannot listen there")
    count = len(fake.changes)
    assert service("start") == 1
    assert "Nothing was changed" in capsys.readouterr().err
    assert fake.since(count) == []


def test_the_variables_of_the_session_are_hidden(fake, tmp_path):
    assert service("install") == 0
    text = service_file(tmp_path).read_text()
    assert all(setting.variable in text for setting in SETTINGS)
    assert "ORYLUNEX_DB" in text


def test_names_and_addresses_are_compared_as_they_mean(fake, org, monkeypatch):
    (org / "config.toml").write_text('host = "::1"\nallowed_hosts = ["b.example", "A.example"]')
    monkeypatch.setenv("ORYLUNEX_HOST", "0:0:0:0:0:0:0:1")
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "a.example,b.example")
    assert service("install") == 0


def test_a_folder_is_no_database(fake, org, capsys):
    assert main(["--db", str(org), "service", "install"]) == 1
    assert "is a folder" in capsys.readouterr().err
    assert fake.changes == []


@pytest.mark.parametrize("name", ["a\nb", "a\udcffb"])
def test_a_path_no_service_can_hold(fake, tmp_path, name):
    for write in (launchd.Launchd().write, systemd.unit_file):
        with pytest.raises(ServiceError, match="cannot be used"):
            write(Unit(Path("/bin/orylunex"), tmp_path / name))
    assert service_file(tmp_path) is None


def test_a_command_of_uvx_is_refused(fake, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["/home/ana/.cache/uv/archive-v0/x1/bin/orylunex"])
    assert service("install") == 1
    assert "uvx and pipx run keep the command for a while only" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("path", "kept"),
    [(".cache/pipx/a1b2/bin", False), (".local/pipx/.cache/a1/bin", False), (".local/share/pipx/venvs/x/bin", True)],
)
def test_a_command_of_pipx_run_is_refused(fake, tmp_path, monkeypatch, path, kept):
    command = tmp_path / path / "orylunex"
    command.parent.mkdir(parents=True)
    command.touch(mode=0o755)
    monkeypatch.setattr("sys.argv", [str(command)])
    assert service("install") == (0 if kept else 1)


def test_a_command_started_another_way_is_looked_up(fake, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["/x/orylunex/cli.py"])
    monkeypatch.setenv("PATH", "")
    assert service("install") == 1
    assert "type its full path" in capsys.readouterr().err
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert service("install") == 0
    assert f"Command:  {tmp_path}/bin/orylunex" in capsys.readouterr().out


def test_the_next_command_can_be_typed(fake, tmp_path, capsys):
    assert main(["--db", "it's here/o.db", "service", "install"]) == 0
    line = capsys.readouterr().out.splitlines()[-1].partition("password:")[2]
    assert shlex.split(line) == ["orylunex", "--db", f"{tmp_path}/it's here/o.db", "account", "setup"]


def test_a_full_disk_leaves_the_service_there_was(fake, tmp_path, capsys, monkeypatch):
    assert service("install") == 0
    before, process = service_file(tmp_path).read_bytes(), fake.process

    def full(path, content):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    assert service("install") == 1
    assert "No space left" in capsys.readouterr().err
    assert (service_file(tmp_path).read_bytes(), fake.process) == (before, process)


def test_half_a_service_is_not_left(fake, tmp_path, monkeypatch):
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    answer = fake.answer
    monkeypatch.setattr(fake, "answer", lambda line: (1, "") if "--user enable" in line else answer(line))
    assert service("install") == 1
    assert service_file(tmp_path) is None


def test_the_folder_of_systemd_is_the_one_it_says(fake, tmp_path, monkeypatch):
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/only/this/terminal")
    fake.folder = tmp_path / "my conf"
    manager = systemd.Systemd()
    manager.check()
    assert manager.file == tmp_path / "my conf/systemd/user/orylunex.service"
    monkeypatch.setattr(fake, "answer", lambda line: (0, "\n"))
    with pytest.raises(ServiceError, match="where it looks for services"):
        manager.check()


def test_a_service_of_that_name_in_another_folder_is_left_alone(fake, capsys):
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    fake.elsewhere, fake.process = "/etc/systemd/user/orylunex.service", 7
    for command in ("install", "status", "stop", "uninstall"):
        assert service(command) == 1
        assert "/etc/systemd/user/orylunex.service was not made by" in capsys.readouterr().err
    assert (fake.process, fake.changes) == (7, [])


def test_one_that_runs_without_its_file_is_stopped(fake, tmp_path, capsys):
    """Else "there is no service" is said of a server that goes on."""
    assert service("install") == 0
    service_file(tmp_path).unlink()
    capsys.readouterr()
    assert service("uninstall") == 0
    assert "The service is removed" in capsys.readouterr().out
    assert fake.process is None


def test_it_is_not_said_to_start_by_itself_when_it_does_not(fake, capsys):
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    assert service("install") == 0
    fake.enabled = False  # systemctl --user disable
    capsys.readouterr()
    assert service("status") == 0
    assert "does not start by itself" in capsys.readouterr().out
    assert service("restart") == 0
    assert fake.enabled


def test_ctrl_c_while_it_is_written_leaves_no_half(fake, tmp_path, monkeypatch):
    if platform.system() != "Linux":
        pytest.skip("Linux only")
    answer = fake.answer

    def interrupt(line):
        if "--user enable" in line:
            raise KeyboardInterrupt
        return answer(line)

    monkeypatch.setattr(fake, "answer", interrupt)
    assert service("install") == 130
    assert service_file(tmp_path) is None


def test_a_restart_that_is_refused_says_it_is_stopped(fake, capsys, monkeypatch):
    assert service("install") == 0
    answer = fake.answer
    refused = re.compile("bootstrap|--user start")
    monkeypatch.setattr(fake, "answer", lambda line: (5, "") if refused.search(line) else answer(line))
    assert service("restart") == 1
    err = capsys.readouterr().err
    assert "refused by the test" in err
    assert "Orylunex is stopped now" in err


def test_a_log_that_cannot_be_moved_is_no_reason_not_to_start(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(launchd, "MAX_LOG_BYTES", 3)
    manager = launchd.Launchd()
    manager.log.parent.mkdir(parents=True)
    manager.write(UNIT)
    manager.log.write_text("abcd")

    def refuse(self, target):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "replace", refuse)
    manager.start()
    assert fake.process is not None


def test_a_database_out_of_reach_is_said(fake, org, capsys, monkeypatch):
    """Not in a traceback: a link to a drive that is not there, a folder that is gone."""
    (org / "orylunex.db").symlink_to(org / "drive" / "o.db")
    assert service("install") == 1
    assert "through a link to a folder that does not exist" in capsys.readouterr().err

    def gone():
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(os, "getcwd", gone)
    assert main(["--db", "o.db", "service", "install"]) == 1
    assert "current folder does not exist" in capsys.readouterr().err
    assert fake.changes == []


def test_a_linux_without_systemd(fake, monkeypatch):
    monkeypatch.setattr(Path, "is_dir", lambda self: False)
    with pytest.raises(ServiceError, match=r"does not run systemd.*Use orylunex serve"):
        systemd.Systemd().check()


def test_ctrl_c_while_it_waits(fake, capsys, monkeypatch):
    def interrupt(file):
        raise KeyboardInterrupt

    monkeypatch.setattr(service_cli, "answers", interrupt)
    assert service("install") == 130
    assert "orylunex service status" in capsys.readouterr().err


def test_every_network_is_looked_at_with_this_machine_s_address(org, monkeypatch):
    """On macOS another program can hold 127.0.0.1 beside it, and would answer in its place."""
    seen = []
    monkeypatch.setattr(serving, "check_address", lambda host, port: seen.append(host))
    every = ".".join(["0"] * 4)
    (org / "config.toml").write_text(f'host = "{every}"')
    assert service_cli.address_problem(service_cli.config_file.read(org / "orylunex.db")) is None
    assert seen == [every, "127.0.0.1"]


def test_uninstall_leaves_the_log(fake, tmp_path):
    assert service("install") == 0
    log = tmp_path / "Library/Logs/orylunex.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("kept")
    assert service("uninstall") == 0
    assert log.read_text() == "kept"
