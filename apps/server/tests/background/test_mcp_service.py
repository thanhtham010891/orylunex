"""The MCP server as the second part of `orylunex service`, over stand-ins for launchd and systemd."""

import http.server
import json
import platform
import plistlib
import re
import threading
from contextlib import closing
from pathlib import Path

import pytest
from fake_system import service, service_file

from orylunex import service_cli, service_parts
from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.repository import ActorRepository
from orylunex.background import launchd, systemd
from orylunex.background.system import MCP, ORBIT, WEB, ServiceError, Unit
from orylunex.cli import main
from orylunex.core.db import Database

ADD = "orylunex service install --mcp"
TAKEN = "cannot listen on 127.0.0.1, port 8765: taken"


def taken_for(monkeypatch, part):
    monkeypatch.setattr(service_parts, "address_problem", lambda of, file: TAKEN if of == part else None)


def starts_and_stops(fake, count=0):
    """Which part was started or stopped, in the order it was asked."""
    said = []
    for line in fake.changes[count:]:
        if step := re.search(r"bootstrap|bootout|--user (?:start|stop)", line):
            what = "start" if step[0].endswith(("start", "bootstrap")) else "stop"
            said.append(f"{what} {'mcp' if re.search(r'orylunex[-.]mcp', line) else 'web'}")
    return said


def test_install_alone_is_the_web_app_and_says_how_to_add_the_other(fake, tmp_path, capsys):
    assert service("install") == 0
    out = capsys.readouterr().out
    assert ADD in out and "?" not in out
    assert (fake.mcp.process, service_file(tmp_path, MCP)) == (None, None)


def test_install_with_mcp_starts_both_the_web_app_first(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    out = capsys.readouterr().out
    assert out.index("http://127.0.0.1:8764") < out.index(
        "The MCP server runs in the background: http://127.0.0.1:8765"
    )
    assert ADD not in out
    assert [said for said in starts_and_stops(fake) if "start" in said] == ["start web", "start mcp"]
    assert fake.process and fake.mcp.process and service_file(tmp_path, MCP)


def test_status_is_a_table(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    capsys.readouterr()
    assert service("status") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == [
        f"Web app     running, process {fake.process}  http://127.0.0.1:8764",
        f"MCP server  running, process {fake.mcp.process}  http://127.0.0.1:8765",
    ]
    assert lines[3:6] == [
        f"Database  {tmp_path}/.orylunex/orylunex.db",
        f"File      {service_file(tmp_path)}",
        f"          {service_file(tmp_path, MCP)}",
    ]


def test_status_without_an_mcp_server_is_no_failure(fake, capsys):
    assert service("install") == 0
    capsys.readouterr()
    assert service("status") == 0
    out = capsys.readouterr().out
    assert "MCP server  not installed" in out and ADD in out
    fake.in_terminal = True
    assert service("status") == 0
    out = capsys.readouterr().out
    assert "MCP server  in a terminal" in out and "stop it there" in out


def test_status_of_one_that_does_not_run(fake, capsys):
    assert service("install", "--mcp") == 0
    fake.mcp.process = None
    assert service("status") == 1
    fake.mcp.trying = fake.mcp.loaded = True
    capsys.readouterr()
    assert service("status") == 1
    out = capsys.readouterr().out
    assert "MCP server  failed" in out and "The MCP server failed: the system tries again" in out


@pytest.mark.parametrize("options", [["--mcp"], []])
def test_one_that_is_there_is_kept_and_brought_up_to_date(fake, tmp_path, capsys, options):
    assert service("install", "--mcp") == 0
    first, count = fake.mcp.process, len(fake.changes)
    capsys.readouterr()
    assert service("install", *options) == 0
    out = capsys.readouterr().out
    assert ("in the background already. It is kept" in out) == bool(options)
    assert ADD not in out
    assert starts_and_stops(fake, count) == ["stop mcp", "stop web", "start web", "start mcp"]
    assert fake.mcp.process not in (None, first)


def test_one_in_a_terminal_is_left_and_said(fake, tmp_path, capsys):
    fake.in_terminal = True
    assert service("install", "--mcp") == 0
    out = capsys.readouterr().out
    assert "runs already at http://127.0.0.1:8765, so none was added" in out and ADD in out
    assert fake.process and service_file(tmp_path, MCP) is None


def test_what_is_in_its_way_is_said_before_anything_changes(fake, tmp_path, org, capsys, monkeypatch):
    def refused():
        assert service("install", "--mcp") == 1
        assert (fake.changes, service_file(tmp_path)) == ([], None)
        err = capsys.readouterr().err
        assert err.endswith("Nothing was changed\n")
        return err

    (org / "config.toml").write_text("mcp_port = 8764")
    assert f"port and mcp_port are both 8764. Give one of them another number in {org}/config.toml" in refused()
    (org / "config.toml").unlink()
    taken_for(monkeypatch, MCP)
    assert "port 8765: taken" in refused()
    monkeypatch.setattr(service_parts.importlib.util, "find_spec", lambda name: None)
    assert "needs the package mcp" in refused()
    assert service("install") == 0  # the web app needs none of it


def test_only_the_mcp_server_fails(fake, capsys):
    """An exit code of its own, which `orylunex upgrade` reads."""
    fake.mcp.crashes = True
    assert service("install", "--mcp") == service_cli.MCP_FAILED == 3
    out, err = capsys.readouterr()
    assert "Orylunex runs in the background" in out
    assert "The MCP server did not stay up" in err and err.endswith("the last words\n")
    assert service("restart") == 3
    assert "Orylunex restarted" in capsys.readouterr().out and fake.process


def test_a_web_app_that_fails_at_first_gets_no_mcp_server(fake, tmp_path, capsys):
    fake.crashes = True
    assert service("install", "--mcp") == 1
    assert "The MCP server was not added" in capsys.readouterr().err
    assert service_file(tmp_path, MCP) is None


@pytest.mark.parametrize("command", ["restart", "install"])
def test_a_web_app_that_fails_later_does_not_keep_the_mcp_server_down(fake, capsys, command):
    assert service("install", "--mcp") == 0
    fake.crashes = True
    capsys.readouterr()
    assert service(command) == 1
    err = capsys.readouterr().err
    assert "Orylunex did not stay up" in err and "was not added" not in err
    assert fake.mcp.process


def test_a_slow_web_app_is_not_waited_for_twice(fake, capsys, monkeypatch):
    monkeypatch.setattr(service_parts, "answers", lambda part, file: False)
    monkeypatch.setattr(service_parts, "ANSWER_WITHIN", 0.3)
    assert service("install", "--mcp") == 0
    out = capsys.readouterr().out
    assert "a large database may still be upgrading" in out and "The MCP server follows by itself" in out
    assert fake.mcp.process


def test_start_starts_what_does_not_run(fake, capsys):
    assert service("install", "--mcp") == 0
    web = fake.process
    fake.mcp.process, fake.mcp.loaded = None, False
    assert service("start") == 0
    assert fake.process == web and fake.mcp.process
    capsys.readouterr()
    assert service("start") == 0
    assert "It runs already" in capsys.readouterr().out


def test_start_says_how_to_add_it(fake, capsys):
    """An `orylunex upgrade` of 0.2.2 shows this line after the first upgrade."""
    assert service("install") == 0
    assert service("stop") == 0
    capsys.readouterr()
    assert service("start") == 0
    said = capsys.readouterr().out
    assert f"instead of in a terminal: {ADD}" in said and "on its page Orbit: orylunex service install --orbit" in said


def test_a_port_that_is_taken_keeps_only_the_mcp_server_waiting(fake, capsys, monkeypatch):
    assert service("install", "--mcp") == 0
    assert service("stop") == 0
    taken_for(monkeypatch, MCP)
    assert service("start") == 3
    assert "The MCP server: cannot listen" in capsys.readouterr().err
    assert fake.process and fake.mcp.loaded


def test_the_order_of_restart_and_stop(fake):
    assert service("install", "--mcp") == 0
    count = len(fake.changes)
    assert service("restart") == 0
    assert starts_and_stops(fake, count) == ["stop mcp", "stop web", "start web", "start mcp"]
    count = len(fake.changes)
    assert service("stop") == 0
    assert starts_and_stops(fake, count) == ["stop mcp", "stop web"]


def test_uninstall_removes_whatever_there_is(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    capsys.readouterr()
    assert service("uninstall") == 0
    assert "Removed from the background: Orylunex and the MCP server." in capsys.readouterr().out
    assert (service_file(tmp_path), service_file(tmp_path, MCP)) == (None, None)
    assert (fake.process, fake.mcp.process) == (None, None)
    # Left alone, and without its file.
    assert service("install", "--mcp") == 0
    fake.process, fake.loaded = None, False
    service_file(tmp_path).unlink()
    service_file(tmp_path, MCP).unlink()
    assert service("uninstall") == 0
    assert fake.mcp.process is None


def test_uninstall_goes_on_when_one_stays(fake, tmp_path, capsys, monkeypatch):
    assert service("install", "--mcp") == 0
    answer = fake.mcp.answer
    refuse = re.compile("bootout|--user stop|disable")
    monkeypatch.setattr(fake.mcp, "answer", lambda line: (1, "") if refuse.search(line) else answer(line))
    capsys.readouterr()
    assert service("uninstall") == 1
    out, err = capsys.readouterr()
    assert "Removed from the background: Orylunex." in out and "The MCP server is still in the background" in err
    assert service_file(tmp_path) is None and service_file(tmp_path, MCP)


def test_a_restart_that_cannot_stop_one_leaves_none_stopped(fake, monkeypatch):
    assert service("install", "--mcp") == 0
    answer = fake.answer
    refuse = re.compile("bootout|--user stop")
    monkeypatch.setattr(fake, "answer", lambda line: (1, "") if refuse.search(line) else answer(line))
    assert service("restart") == 1
    assert fake.process and fake.mcp.process


def test_it_is_given_the_database_of_the_web_app(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    manager = (launchd.Launchd if platform.system() == "Darwin" else systemd.Systemd)(MCP)
    manager.write(Unit(tmp_path / "bin/orylunex", tmp_path / "other.db", part=MCP))
    capsys.readouterr()
    assert service("status") == 0
    assert f"on another database, {tmp_path}/other.db" in capsys.readouterr().out
    assert service("install") == 0
    assert manager.installed().db == tmp_path / ".orylunex/orylunex.db"


def test_the_mcp_server_alone(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    fake.process, fake.loaded = None, False
    service_file(tmp_path).unlink()
    capsys.readouterr()
    assert service("status") == 1
    assert "Web app     not installed" in capsys.readouterr().out
    assert service("restart") == 0
    assert fake.process is None and fake.mcp.process


def test_logs_shows_those_of_both(fake, tmp_path):
    assert service("install", "--mcp") == 0
    folder = tmp_path / "Library/Logs"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("orylunex.log", "orylunex-mcp.log"):
        (folder / name).touch()
    assert service("logs") == 0
    first, second = (
        ("/orylunex.log", "/orylunex-mcp.log")
        if platform.system() == "Darwin"
        else ("--user-unit=orylunex.service", "--user-unit=orylunex-mcp.service")
    )
    assert 0 < fake.asked[-1].index(first) < fake.asked[-1].index(second)


UNIT = Unit(Path("/bin/orylunex"), Path("/d/o.db"), part=MCP)


def test_its_files_say_it_again(fake, tmp_path):
    manager = launchd.Launchd(MCP)
    manager.write(UNIT)
    assert manager.installed() == UNIT
    made = plistlib.loads(manager.file.read_bytes())
    assert (made["Label"], made["StandardErrorPath"]) == (
        "local.orylunex.mcp",
        str(tmp_path / "Library/Logs/orylunex-mcp.log"),
    )
    assert made["ProgramArguments"][3:] == ["mcp", "--transport", "http"]
    text = systemd.unit_file(UNIT)
    assert systemd.unit_of(text, MCP) == UNIT and systemd.unit_of(text) is None
    assert "After=orylunex.service\n" in text and "SyslogIdentifier=orylunex-mcp\n" in text
    assert not re.search("Requires|Wants=|PartOf", text)


def test_the_command_it_runs_is_one_of_orylunex(monkeypatch):
    """What a unit names must stay a command that can be typed."""
    seen = []
    monkeypatch.setattr("orylunex.cli.mcp", lambda args: seen.append((args.transport, str(args.db))) or 0)
    assert main(UNIT.arguments[1:]) == 0
    assert seen == [("http", "/d/o.db")]


def test_an_mcp_server_is_known_by_what_it_answers(org):
    """Over real HTTP: the web app, and any other program, answer otherwise."""
    answers = [
        (401, {"error": "unauthorized"}, True),
        (429, {"error": "unauthorized"}, True),
        (401, {"detail": "Sign in"}, False),
        (200, {"error": "unauthorized"}, False),
        (401, None, False),
    ]
    asked = []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            status, body, _ = answers[len(asked)]
            asked.append(self.path)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode() if body else b"<html>")

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Page) as server:
        thread = threading.Thread(target=lambda: [server.handle_request() for _ in answers])
        thread.start()
        (org / "config.toml").write_text(f"mcp_port = {server.server_port}")
        file = service_cli.config_file.read(org / "orylunex.db")
        assert [service_parts.is_mcp_server(file) for _ in answers] == [known for _, _, known in answers]
        thread.join()
    assert set(asked) == {"/mcp"}
    assert not service_parts.is_mcp_server(file)


def test_ports_are_apart_when_the_addresses_are(org):
    def check(text):
        (org / "config.toml").write_text(text)
        service_parts.check_apart(service_cli.config_file.read(org / "orylunex.db"))

    check('port = 9000\nmcp_port = 9000\nmcp_host = "192.168.1.20"')
    with pytest.raises(ServiceError, match="both 9000"):
        check('port = 9000\nmcp_port = 9000\nmcp_host = "0.0.0.0"')


def test_every_part_has_a_name():
    assert service_parts.NAMES.keys() == {WEB, MCP, ORBIT}


def test_somebody_else_s_file_of_that_name_is_no_reason_to_leave_the_web_app(fake, tmp_path, capsys):
    """Perhaps made by hand before there was `--mcp`. The upgrade to this version ends with `start`."""
    assert service("install", "--mcp") == 0
    path = service_file(tmp_path, MCP)
    path.write_text("mine")
    fake.mcp.process, before = 7, fake.process
    for command in ("restart", "stop", "start", "install"):
        assert service(command) == 0
    assert (path.read_text(), fake.mcp.process) == ("mine", 7) and fake.process != before
    capsys.readouterr()
    assert service("status") == 0
    assert f"{path} was not made by orylunex service install" in capsys.readouterr().out
    count = len(fake.changes)
    assert service("install", "--mcp") == 1
    assert "was not made by" in capsys.readouterr().err and len(fake.changes) == count
    assert service("uninstall") == 1
    assert service_file(tmp_path) is None and path.read_text() == "mine"


def test_start_with_the_place_of_the_web_app_taken_starts_the_mcp_server(fake, capsys, monkeypatch):
    """`orylunex upgrade` ends with it: what ran before must run again."""
    assert service("install", "--mcp") == 0
    assert service("stop") == 0
    taken_for(monkeypatch, WEB)
    capsys.readouterr()
    assert service("start") == 1
    err = capsys.readouterr().err
    assert "The MCP server was started without it" in err and "Nothing was changed" not in err
    assert fake.process is None and fake.mcp.process


def test_a_file_that_cannot_be_deleted_does_not_keep_the_other(fake, tmp_path, capsys, monkeypatch):
    assert service("install", "--mcp") == 0
    stuck, real = service_file(tmp_path, MCP), Path.unlink

    def unlink(self, missing_ok=False):
        if self == stuck:
            raise PermissionError(13, "Permission denied")
        real(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    assert service("uninstall") == 1
    assert "cannot be deleted: Permission denied" in capsys.readouterr().err
    assert service_file(tmp_path) is None


def test_one_port_for_both_is_found_before_they_stop(fake, org, capsys):
    assert service("install", "--mcp") == 0
    count = len(fake.changes)
    (org / "config.toml").write_text("port = 8765")
    for command in ("restart", "install"):
        assert service(command) == 1
        assert "port and mcp_port are both 8765" in capsys.readouterr().err
    assert len(fake.changes) == count
    assert service("stop") == 0
    assert service("start") == 3  # the web app all the same
    assert fake.process and fake.mcp.process is None


def test_one_whose_file_is_gone_is_stopped_shown_and_brought_back(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    service_file(tmp_path, MCP).unlink()
    capsys.readouterr()
    fake.in_terminal = True  # it answers there
    assert service("status") == 0
    assert "MCP server  running, file is gone" in capsys.readouterr().out
    assert service("install") == 0
    assert service_file(tmp_path, MCP) and fake.mcp.process
    service_file(tmp_path, MCP).unlink()
    assert service("stop") == 0
    assert fake.mcp.process is None


def test_both_stopped_is_said_once(fake, capsys):
    assert service("install", "--mcp") == 0
    assert service("stop") == 0
    capsys.readouterr()
    assert service("status") == 1
    assert capsys.readouterr().out.count("To start what is stopped") == 1


def test_ctrl_c_while_the_web_app_is_waited_for_leaves_the_mcp_server_started(fake, monkeypatch):
    assert service("install", "--mcp") == 0

    def interrupt(part, file):
        raise KeyboardInterrupt

    monkeypatch.setattr(service_parts, "answers", interrupt)
    for command in ("restart", "install"):
        assert service(command) == 130
        assert fake.process and fake.mcp.process


def test_a_slow_web_app_in_restart_too(fake, capsys, monkeypatch):
    assert service("install", "--mcp") == 0
    monkeypatch.setattr(service_parts, "answers", lambda part, file: False)
    monkeypatch.setattr(service_parts, "ANSWER_WITHIN", 0.3)
    assert service("restart") == 0
    assert capsys.readouterr().out.count("does not answer yet") == 1


def test_the_command_to_add_it_names_another_database(fake, tmp_path, capsys):
    assert main(["--db", "x/o.db", "service", "install"]) == 0
    wanted = f"orylunex --db {tmp_path}/x/o.db service install --mcp"
    assert wanted in capsys.readouterr().out
    assert service("status") == 0
    assert wanted in capsys.readouterr().out


def test_an_admin_that_is_there_is_not_asked_for_again(fake, org, capsys, monkeypatch):
    with closing(Database(org / "orylunex.db")) as db:
        accounts = AccountService(AccountRepository(db), ActorRepository(db))
        assert service("install") == 0
        assert "account setup" in capsys.readouterr().out
        assert service("uninstall") == 0
        accounts.setup("ana", "a long pass phrase 7")
    capsys.readouterr()
    assert service("install") == 0
    assert "account setup" not in capsys.readouterr().out


def test_the_port_of_the_web_app_is_not_called_that_of_an_mcp_server(fake, org, capsys, monkeypatch):
    assert service("install") == 0
    (org / "config.toml").write_text("mcp_port = 8764")
    taken_for(monkeypatch, MCP)
    assert service("install", "--mcp") == 1
    assert "port and mcp_port are both 8764" in capsys.readouterr().err


def test_a_start_that_is_refused_for_both_claims_none(fake, capsys, monkeypatch):
    assert service("install", "--mcp") == 0
    assert service("stop") == 0
    taken_for(monkeypatch, WEB)
    answer = fake.mcp.answer
    refuse = re.compile("bootstrap|--user start")
    monkeypatch.setattr(fake.mcp, "answer", lambda line: (5, "") if refuse.search(line) else answer(line))
    assert service("start") == 1
    assert "was started without it" not in capsys.readouterr().err


def test_a_web_app_that_crashes_never_loses_its_port_to_the_mcp_server(fake, org):
    assert service("install", "--mcp") == 0
    assert service("stop") == 0
    (org / "config.toml").write_text("port = 8765")
    fake.crashes = True
    assert service("start") == 1
    assert fake.mcp.process is None


def test_stop_says_how_to_get_a_part_without_its_file_back(fake, tmp_path, capsys):
    assert service("install", "--mcp") == 0
    service_file(tmp_path).unlink()
    assert service("stop") == 0
    assert "orylunex service install --mcp" in capsys.readouterr().out.splitlines()[-1]
    assert (fake.process, fake.mcp.process) == (None, None)


def test_a_part_that_runs_and_does_not_answer_is_no_success(fake, monkeypatch, capsys):
    """Its process is there for a moment in each of its tries, such as while another program has its address."""
    assert service("install", "--mcp") == 0
    monkeypatch.setattr(service_parts, "is_mcp_server", lambda file: False)
    capsys.readouterr()
    assert service("status") == 1
    out = capsys.readouterr().out
    assert f"running, process {fake.mcp.process}, no answer" in out
    assert "The MCP server does not answer at http://127.0.0.1:8765." in out
    assert service("start") == service_cli.MCP_FAILED
    shown = capsys.readouterr()
    assert "runs already" not in shown.out and "The MCP server does not answer" in shown.err
    monkeypatch.setattr(service_parts, "answers", lambda part, file: False)
    assert service("start") == 1


def test_status_says_which_part_does_not_start_by_itself(fake, capsys):
    if platform.system() != "Linux":
        pytest.skip("only systemd disables a unit")
    assert service("install", "--mcp") == 0
    fake.mcp.enabled = False
    capsys.readouterr()
    assert service("status") == 0
    out = capsys.readouterr().out
    assert "MCP server: It does not start by itself" in out and "Web app: It " in out


def test_a_file_that_cannot_be_written_stops_nothing(fake, monkeypatch, capsys):
    assert service("install", "--mcp") == 0
    module = launchd if platform.system() == "Darwin" else systemd

    def full(path, content):
        raise ServiceError(f"{path} cannot be written: No space left on device")

    monkeypatch.setattr(module, "write_file", full)
    before = (fake.process, fake.mcp.process)
    capsys.readouterr()
    assert service("install") == 1
    assert "No space left on device. What runs goes on" in capsys.readouterr().err
    assert (fake.process, fake.mcp.process) == before
