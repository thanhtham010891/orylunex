"""config.toml, in the folder of the database, and `orylunex config`, which prints what is used."""

import inspect
import io
import ipaddress
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from orylunex import config
from orylunex.attachments.checks import SizeLimits
from orylunex.cli import main
from orylunex.config_file import BY_KEY, SETTINGS, read
from orylunex.core import serving
from orylunex.core.db import Database


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A folder for a database, far from the current one, with no variable set."""
    for setting in SETTINGS:
        monkeypatch.delenv(setting.variable, raising=False)
    monkeypatch.delenv("ORYLUNEX_DB", raising=False)
    (tmp_path / "here").mkdir()
    monkeypatch.chdir(tmp_path / "here")
    (tmp_path / "org").mkdir(mode=0o700)
    return tmp_path / "org"


def write(folder, text):
    (folder / "config.toml").write_text(text, encoding="utf-8")


def run(folder, *args):
    return main(["--db", str(folder / "orylunex.db"), *args])


def shown(capsys, folder, *args):
    """What `orylunex config` prints: {key: (value, where it comes from)}."""
    assert run(folder, "config", *args) == 0
    table = capsys.readouterr().out.split("\n\n")[1]
    return {row[0]: (row[1], row[2]) for row in (re.split(r"  +", line) for line in table.splitlines())}


EVERY_KEY = """
files = "papers"
max_files_mb = 0
max_attachment_mb = 20
max_audio_mb = 200
backups_kept = 3
backups_folder = "copies"
host = "localhost"
port = 9000
mcp_host = "::1"
mcp_port = 9001
mcp_url = "http://10.8.0.1:9001/"
secure_cookies = true
trusted_proxy = "127.0.0.1"
allowed_hosts = ["Plan.example.com", "192.168.1.20", "FD00:0::1"]
speech = true
full_tracebacks = false
scheduler_interval = 0
slow_request_ms = 0
read_connections = 0
"""


def test_every_setting_has_a_key():
    """A new variable of config.py cannot be forgotten here."""
    named = set(re.findall(r"^(ORYLUNEX_\w+)", inspect.getdoc(config), re.MULTILINE))
    used = set(re.findall(r'"(ORYLUNEX_\w+)"', inspect.getsource(config)))
    assert named == used == {setting.variable for setting in SETTINGS} | {"ORYLUNEX_DB"}


def test_the_server_uses_the_file(folder, monkeypatch):
    write(folder, EVERY_KEY)
    started = {}
    monkeypatch.setattr(serving, "run", lambda *a, **k: started.update(k, app=config.load()))
    monkeypatch.setattr(serving, "check_address", lambda host, port: None)
    assert run(folder, "serve") == 0
    app = started["app"]  # built from the environment alone, as with --reload, in another process
    assert (started["host"], started["port"]) == ("localhost", 9000)
    assert (app.db_path, app.files_dir) == (folder / "orylunex.db", folder / "papers")
    assert (app.max_files_bytes, app.scheduler_interval, app.slow_request_ms, app.read_connections) == (None, 0, 0, 0)
    assert (app.backups_kept, app.backups_folder, app.backups_elsewhere) == (3, folder / "copies", True)
    assert (app.secure_cookies, app.trusted_proxy, app.mcp_url) == (True, "127.0.0.1", "http://10.8.0.1:9001")
    assert app.size_limits == SizeLimits(file=20 * 1024**2, audio=200 * 1024**2)
    assert app.speech
    assert app.allowed_hosts == config.LOCAL_HOSTS | {"plan.example.com", "192.168.1.20", "fd00::1"}


def test_an_option_wins_over_a_variable_over_the_file_over_the_default(folder, capsys, monkeypatch):
    monkeypatch.setattr(serving, "run", lambda *a, **k: ports.append(k["port"]))
    monkeypatch.setattr(serving, "check_address", lambda host, port: None)
    ports = []

    def serve(*options, port=""):
        monkeypatch.setenv("ORYLUNEX_PORT", port)
        assert run(folder, "serve", *options) == 0

    serve()
    write(folder, "port = 9000")
    serve()  # an empty variable is not set
    serve(port="9001")
    serve("--port", "9002", port="9001")
    assert ports == [8764, 9000, 9001, 9002]


def test_config_says_where_each_value_comes_from(folder, capsys, monkeypatch):
    write(folder, "port = 9000\nsecure_cookies = true\nscheduler_interval = 0\nmax_files_mb = 5")
    monkeypatch.setenv("ORYLUNEX_PORT", "9001")
    monkeypatch.setenv("ORYLUNEX_TOKEN", "a-secret")
    rows = shown(capsys, folder)
    assert list(rows) == list(BY_KEY)
    assert rows["port"] == ("9001", "ORYLUNEX_PORT")
    assert rows["secure_cookies"] == ("true", "config.toml")
    assert rows["scheduler_interval"] == ("0", "config.toml")
    assert rows["max_files_mb"] == ("5", "config.toml")
    assert rows["mcp_port"] == ("8765", "default")
    assert rows["allowed_hosts"] == ("none", "default")
    assert rows["files"] == (str(folder / "attachments"), "default")
    assert "a-secret" not in str(rows)
    assert [p.name for p in folder.iterdir()] == ["config.toml"]


def test_config_says_which_database_and_file(folder, capsys, monkeypatch):
    assert run(folder, "config") == 0
    out = capsys.readouterr().out
    assert out.startswith(
        f"Database  {folder / 'orylunex.db'}  (--db)\nFile      none (it would be {folder}/config.toml)"
    )
    write(folder, "")
    monkeypatch.setenv("ORYLUNEX_DB", str(folder / "orylunex.db"))
    assert main(["config"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"Database  {folder / 'orylunex.db'}  (ORYLUNEX_DB)\nFile      {folder / 'config.toml'}\n")


def test_config_refuses_a_variable_that_cannot_be(folder, capsys, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_PORT", "abc")
    assert run(folder, "config") == 1
    out, err = capsys.readouterr()
    assert (out, err) == ("", "Error: ORYLUNEX_PORT must be an integer between 0 and 65535\n")


def test_two_databases_have_two_files(folder, tmp_path, capsys, monkeypatch):
    """Also one named by a relative path. The current folder's file is not one of them."""
    write(folder, "port = 9000")
    write(tmp_path / "here", "port = 9009")
    (tmp_path / "other").mkdir()
    write(tmp_path / "other", "port = 9001")
    assert shown(capsys, folder)["port"][0] == "9000"
    monkeypatch.delenv("ORYLUNEX_PORT")  # filled in by the command before; each runs in a process of its own
    assert main(["--db", "../other/orylunex.db", "config"]) == 0
    out = capsys.readouterr().out
    assert "9001" in out
    assert "9009" not in out


@pytest.mark.parametrize(
    ("value", "expected"), [("papers", "org/papers"), ("../papers", "org/../papers"), ("~/papers", "home/papers")]
)
def test_attachments_start_at_the_folder_of_the_file(folder, tmp_path, monkeypatch, value, expected):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    write(folder, f'files = "{value}"')
    assert read(folder / "orylunex.db").values == {"ORYLUNEX_FILES": str(tmp_path / expected)}
    write(folder, f'files = "{tmp_path}/abs"')
    monkeypatch.chdir(folder)
    assert read(Path("orylunex.db")).values == {"ORYLUNEX_FILES": str(tmp_path / "abs")}


MISTAKES = [
    ("port 9000", "is not valid TOML: "),
    ("port = 9000\nport = 9001", "is not valid TOML: "),
    ("secure_cookie = true", ": secure_cookie is not a setting. Did you mean secure_cookies?"),
    ("ORYLUNEX_PORT = 9000", ": ORYLUNEX_PORT is not a setting. Did you mean port?"),
    ("colour = 1", ": colour is not a setting."),
    ('"a\\nb" = 1', ": 'a\\nb' is not a setting."),
    ("[server]\nport = 9000", ": server is not a setting: the file has no sections"),
    ('db = "other.db"', ": db cannot be set here"),
    ('token = "a-secret"', ": token cannot be set here"),
    ('port = "8764"', ": port must be a whole number, without quotes"),
    ("port = true", ": port must be a whole number, without quotes"),
    ("port = 80.5", ": port must be a whole number, without quotes"),
    ("[port]\nx = 1", ": port must be a whole number, without quotes"),
    ('ORYLUNEX_TOKEN = "a-secret"', ": token cannot be set here"),
    ('title = "My site"', ": title is not a setting.\n"),
    ("port = 70000", ": port must be an integer between 0 and 65535"),
    ("port = -1", ": port must be an integer between 0 and 65535"),
    ("max_files_mb = -1", ": max_files_mb must be a non-negative integer"),
    ("max_attachment_mb = 0", ": max_attachment_mb must be an integer between 1 and 100"),
    ("max_audio_mb = 501", ": max_audio_mb must be an integer between 1 and 500"),
    ("secure_cookies = 1", ": secure_cookies must be true or false, without quotes"),
    ('secure_cookies = "true"', ": secure_cookies must be true or false, without quotes"),
    ("host = 127", ": host must be text in quotes"),
    ('host = ""', ": host must not be empty: leave the line out instead"),
    ('host = "http://127.0.0.1"', ": host: http://127.0.0.1 must be a host name or an IP address alone"),
    ('host = "127.0.0.1:80"', ": host: 127.0.0.1:80 must be a host name or an IP address alone"),
    ('mcp_host = "[::1]"', ": mcp_host: [::1] must be a host name or an IP address alone"),
    ('mcp_host = "a..b"', ": mcp_host: a..b must be a host name or an IP address alone"),
    (f'host = "{"a" * 64}"', f": host: {'a' * 64} must be a host name or an IP address alone"),
    ('files = " "', ": files must not be empty"),
    ('files = "a\\u0000b"', ": files must not hold a line break"),
    ('files = "~nobody-here/x"', ": files: there is no home folder for ~nobody-here/x"),
    ('trusted_proxy = "proxy"', ": trusted_proxy must be one IP address"),
    ('mcp_url = "http://10.8.0.1:8765/mcp"', ": mcp_url: The MCP address is http:// or https://"),
    ('allowed_hosts = "plan.example"', ': allowed_hosts must be a list of texts, such as ["plan.example.com"]'),
    ("allowed_hosts = [1]", ": allowed_hosts must be a list of texts"),
    ('allowed_hosts = [""]', ": allowed_hosts must not be empty"),
    ('allowed_hosts = ["plan.example:8443"]', ": allowed_hosts: plan.example:8443 must be a host name or an IP"),
    ('allowed_hosts = ["https://plan.example"]', ": allowed_hosts: https://plan.example must be a host name"),
    ('allowed_hosts = ["a.example,b.example"]', ": allowed_hosts: a.example,b.example must be a host name"),
    ('allowed_hosts = ["*.example"]', ": allowed_hosts: *.example must be a host name"),
    ('allowed_hosts = ["https://me:a-secret@plan.example"]', ": allowed_hosts: an entry must be a host name"),
    ('allowed_hosts = ["192.168.001.020"]', ": allowed_hosts: 192.168.001.020 must be a host name"),
    (f'allowed_hosts = ["{ipaddress.IPv4Address(0)}"]', ": allowed_hosts: 0.0.0.0 is every network"),
    ('allowed_hosts = ["fe80::1%en0"]', ": allowed_hosts: fe80::1%en0 must be without the part from %"),
]


@pytest.mark.parametrize(("text", "message"), MISTAKES, ids=[text for text, _ in MISTAKES])
def test_a_mistake_stops_the_command_and_is_named(folder, capsys, text, message):
    write(folder, text)
    assert run(folder, "serve", "--port", "0") == 1
    out, err = capsys.readouterr()
    assert err.startswith(f"Error: {folder / 'config.toml'}{'' if message[0] == ':' else ' '}{message}")
    assert (out, err.count("\n"), "a-secret" in err) == ("", 1, False)
    assert [p.name for p in folder.iterdir()] == ["config.toml"]


def test_a_mistake_in_the_syntax_says_its_line(folder, capsys):
    write(folder, "port = 9000\nhost = localhost\n")
    assert run(folder, "config") == 1
    assert "(at line 2, column 8)" in capsys.readouterr().err


def test_a_file_that_cannot_be_read_is_not_passed_over(folder, capsys):
    path = folder / "config.toml"
    path.write_bytes(b'host = "\xff"')
    assert run(folder, "config") == 1
    assert capsys.readouterr().err == f"Error: {path} is not a text file in UTF-8\n"
    path.unlink()
    path.symlink_to(folder / "gone.toml")
    assert run(folder, "config") == 1
    assert "is a link to a file that does not exist" in capsys.readouterr().err
    path.unlink()
    path.mkdir()
    assert run(folder, "config") == 1
    assert capsys.readouterr().err == f"Error: {path} cannot be read: Is a directory\n"


def test_a_file_saved_by_a_windows_editor(folder):
    (folder / "config.toml").write_bytes("\ufeffport = 9000\r\n".encode())
    assert read(folder / "orylunex.db").values == {"ORYLUNEX_PORT": "9000"}


COMMANDS = [
    ("serve", "--port", "0"),
    ("mcp", "--as", "act_1"),
    ("mcp", "--transport", "http"),
    ("account", "setup"),
    ("actor", "list"),
    ("sample",),
    ("backup", "copy.db"),
]


@pytest.mark.parametrize("command", COMMANDS, ids=" ".join)
def test_every_command_on_a_database_checks_the_whole_file(folder, capsys, monkeypatch, command):
    """Also a key it does not use, and one a variable overrides. Standard output stays the protocol's of `mcp`."""
    Database(folder / "orylunex.db").close()
    before = sorted(p.name for p in folder.iterdir())
    write(folder, "read_connections = 99")
    monkeypatch.setenv("ORYLUNEX_READ_CONNECTIONS", "1")
    assert run(folder, *command) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(f"Error: {folder / 'config.toml'}: read_connections must be an integer between 0 and 32")
    assert sorted(p.name for p in folder.iterdir()) == sorted([*before, "config.toml"])


@pytest.mark.parametrize("words", [(), ("-f", "shop.toml"), ("--status",)])
def test_orbit_typed_as_before_says_where_it_is_now(folder, capsys, words):
    assert run(folder, "orbit", *words) == 1
    said = capsys.readouterr().err
    assert "started on the web" in said and "http://127.0.0.1:8764" in said
    assert "orylunex service install --orbit" in said


def test_sample_data_goes_where_the_file_says(folder):
    write(folder, 'files = "papers"')
    assert run(folder, "sample") == 0
    assert not (folder / "attachments").exists()
    assert os.environ["ORYLUNEX_FILES"] == str(folder / "papers")


def test_the_web_app_listens_on_every_network_when_asked(folder):
    for every in (str(ipaddress.IPv4Address(0)), "::"):
        write(folder, f'host = "{every}"')
        assert read(folder / "orylunex.db").values == {"ORYLUNEX_HOST": every}


def test_the_server_of_the_agents_uses_the_file(folder, monkeypatch):
    from orylunex.assistant import http

    Database(folder / "orylunex.db").close()
    write(folder, EVERY_KEY)
    seen = []
    monkeypatch.setattr("orylunex.cli.agent_features", seen.append)
    monkeypatch.setattr(http, "serve_http", lambda gateway, host, port, hosts, full: seen.append((host, port, hosts)))
    assert run(folder, "mcp", "--transport", "http") == 0
    files, (host, port, hosts) = seen
    assert (files, host, port) == (folder / "papers", "::1", 9001)
    assert "plan.example.com" in hosts


@pytest.mark.parametrize(
    ("text", "address"),
    [
        ("port = 9000", "http://127.0.0.1:9000"),
        ('host = "192.168.1.20"', "http://192.168.1.20:8764"),
        ('host = "fd00::1"', "http://[fd00::1]:8764"),
        (f'host = "{ipaddress.IPv4Address(0)}"', "http://127.0.0.1:8764"),
        ('host = "::"', "http://[::1]:8764"),
    ],
)
def test_account_setup_names_the_address_of_the_server(folder, capsys, monkeypatch, text, address):
    Database(folder / "orylunex.db").close()
    write(folder, text)
    monkeypatch.setattr("sys.stdin", io.StringIO("a long password\n"))
    assert run(folder, "account", "setup", "--name", "ana", "--password-stdin") == 0
    assert f"Sign in as ana at {address}, or" in capsys.readouterr().out


def test_an_agent_is_given_the_database_whose_file_the_server_reads(folder, tmp_path):
    """A link to a database: config.toml and the attachments are next to the link."""
    from orylunex.actors.connection import connection_settings

    Database(tmp_path / "real.db").close()
    link = folder / "orylunex.db"
    link.symlink_to(tmp_path / "real.db")
    args = connection_settings(link, SimpleNamespace(public_id="act_1"), "token", None)["stdio"]["args"]
    assert args[:2] == ["--db", str(link)]


def test_a_relative_database_with_relative_attachments(folder, monkeypatch):
    """The path is whole: the app may be built in another process, and must not depend on the current folder."""
    write(folder, 'files = "papers"')
    monkeypatch.chdir(folder)
    assert read(Path("orylunex.db")).values == {"ORYLUNEX_FILES": str(folder / "papers")}


def test_a_variable_of_spaces_is_not_set(folder, capsys, monkeypatch):
    write(folder, "port = 9000")
    for name in ("PORT", "MCP_PORT", "FILES"):
        monkeypatch.setenv(f"ORYLUNEX_{name}", " ")
    rows = shown(capsys, folder)
    assert rows["port"] == ("9000", "config.toml")
    assert rows["mcp_port"] == ("8765", "default")
    assert rows["files"] == (str(folder / "attachments"), "default")


def test_a_file_without_the_right_to_read_it(folder, capsys, monkeypatch):
    write(folder, "port = 9000")
    real = os.open

    def refuse(path, *args, **options):
        if Path(path).name == "config.toml":
            raise PermissionError(13, "Permission denied")
        return real(path, *args, **options)

    monkeypatch.setattr(os, "open", refuse)
    assert run(folder, "serve", "--port", "0") == 1
    assert capsys.readouterr().err == f"Error: {folder / 'config.toml'} cannot be read: Permission denied\n"


def test_a_file_another_user_put_beside_the_database(folder, capsys, monkeypatch):
    """In a folder like /tmp. In one that only its owner writes to, whoever owns the file was let in."""
    write(folder, "port = 9000")
    monkeypatch.setattr(os, "geteuid", lambda: (folder / "config.toml").stat().st_uid + 1)
    if (folder / "config.toml").stat().st_uid == 0:
        pytest.skip("root's files are trusted")
    assert run(folder, "config") == 0
    folder.chmod(0o1777)
    capsys.readouterr()
    assert run(folder, "config") == 1
    assert "belongs to another user" in capsys.readouterr().err


def test_a_link_another_user_put_beside_the_database(folder, capsys, monkeypatch):
    """It leads to a file of ours: the link itself is the other user's."""
    (folder / "ours.toml").write_text("port = 9000")
    path = folder / "config.toml"
    path.symlink_to(folder / "ours.toml")
    folder.chmod(0o1777)
    assert run(folder, "config") == 0
    capsys.readouterr()
    monkeypatch.setattr(Path, "lstat", lambda self: SimpleNamespace(st_uid=os.geteuid() + 1))
    assert run(folder, "config") == 1
    assert "belongs to another user" in capsys.readouterr().err


def test_a_file_exchanged_while_it_is_checked(folder, monkeypatch):
    """What is read is what was checked, whatever has the name by then."""
    write(folder, "port = 9000")
    real = os.fstat

    def exchange(number):
        about = real(number)
        (folder / "other.toml").write_text("port = 1")
        (folder / "other.toml").replace(folder / "config.toml")
        return about

    monkeypatch.setattr(os, "fstat", exchange)
    assert read(folder / "orylunex.db").values == {"ORYLUNEX_PORT": "9000"}


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_pipe_does_not_block_the_commands(folder, capsys):
    os.mkfifo(folder / "config.toml")
    assert run(folder, "config") == 1
    assert capsys.readouterr().err == f"Error: {folder / 'config.toml'} is not a file\n"


@pytest.mark.parametrize("options", [("--version",), ("--help",), ("config", "--help")], ids=" ".join)
def test_help_and_version_do_not_read_it(folder, capsys, options):
    write(folder, "nonsense")
    with pytest.raises(SystemExit) as exit_info:
        run(folder, *options)
    assert exit_info.value.code == 0
    if options[0] == "config":
        assert "cannot know the variables and options" in " ".join(capsys.readouterr().out.split())
