import os
import tomllib
from pathlib import Path

import pytest

from orylunex.cli import build_parser, main
from orylunex.config_cli import choose_settings
from orylunex.core.db import Database
from orylunex.core.migrations import SCHEMA_VERSION
from orylunex.services import build_services


def run(db, *args):
    return main(["--db", str(db), *args])


@pytest.mark.parametrize("command", ["add", "list", "done", "delete", "search", "stats"])
def test_task_commands_are_gone(tmp_path, capsys, command):
    with pytest.raises(SystemExit) as exit_info:
        run(tmp_path / "orylunex.db", command)

    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_old_database_file_is_refused_with_a_message(tmp_path, capsys):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(f"CREATE TABLE tasks (id INTEGER PRIMARY KEY); PRAGMA user_version = {SCHEMA_VERSION};")
    conn.close()

    assert run(path, "backup", str(tmp_path / "copy.db")) == 1
    err = capsys.readouterr().err
    assert "earlier development version" in err
    # Only that database knows what the attachment files are: they go with it.
    assert "attachments" in err
    assert "-wal" in err


def test_serve_refuses_an_old_database_with_a_message_not_a_traceback(tmp_path, capsys, monkeypatch):
    import sqlite3

    from orylunex.core import serving

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(f"CREATE TABLE tasks (id INTEGER PRIMARY KEY); PRAGMA user_version = {SCHEMA_VERSION};")
    conn.close()
    before = path.read_bytes()
    monkeypatch.setattr(serving, "run", lambda *a, **k: pytest.fail("the server must not start"))

    assert run(path, "serve", "--port", "0") == 1
    assert "earlier development version" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_backup_copies_the_database_and_never_overwrites(tmp_path, capsys):
    db_path = tmp_path / "orylunex.db"
    db = Database(db_path)
    build_services(db, tmp_path / "files").tasks.add("Kept")
    db.close()

    assert run(db_path, "backup", str(tmp_path / "copy.db")) == 0
    assert "Backed up" in capsys.readouterr().out
    copy = Database(tmp_path / "copy.db")
    assert [t.title for t in build_services(copy, tmp_path / "files").task_queries.query()] == ["Kept"]
    copy.close()
    assert run(db_path, "backup", str(tmp_path / "copy.db")) == 1
    assert "exists already" in capsys.readouterr().err


def test_backup_of_a_missing_file_fails_and_creates_nothing(tmp_path, capsys):
    """A wrong path in a nightly backup job must fail, not back up a new empty database every night."""
    assert run(tmp_path / "typo" / "orylunex.db", "backup", str(tmp_path / "copy.db")) == 1
    assert "There is no database" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == []


def test_backup_never_upgrades_the_file_it_copies(tmp_path, capsys):
    """A file whose tables have no version is none that Orylunex left: refused, and kept as it is."""
    import sqlite3

    path = tmp_path / "orylunex.db"
    Database(path).close()
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 0")
    conn.close()
    before = path.read_bytes()
    assert run(path, "backup", str(tmp_path / "copy.db")) == 1
    assert "has not been upgraded" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert not (tmp_path / "copy.db").exists()


def _database_of_schema(path, version):
    """A database an earlier version left, with one project."""
    import sqlite3

    from orylunex.core.migrations import MIGRATIONS
    from orylunex.core.sqlfuncs import add_functions

    conn = sqlite3.connect(path)
    add_functions(conn)
    for script in MIGRATIONS[:version]:
        conn.executescript(script)
    conn.execute(
        "INSERT INTO projects (name, color, created_at, updated_at, code) VALUES ('Web', 'blue', 't', 't', 'WEB')"
    )
    conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    conn.close()


def _version_and_projects(path):
    import sqlite3

    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0], conn.execute("SELECT name FROM projects").fetchall()
    finally:
        conn.close()


def test_backup_copies_a_database_not_upgraded_yet_as_it_is(tmp_path):
    """A new version is installed, its server not started yet: the moment a copy is wanted most."""
    path, old = tmp_path / "orylunex.db", SCHEMA_VERSION - 1
    _database_of_schema(path, old)
    assert run(path, "backup", str(tmp_path / "copy.db")) == 0
    assert _version_and_projects(tmp_path / "copy.db") == (old, [("Web",)])
    assert _version_and_projects(path) == (old, [("Web",)])


def test_serve_upgrades_the_database_and_says_where_its_copy_is(tmp_path, capsys, monkeypatch):
    from orylunex.core import serving

    path, old = tmp_path / "orylunex.db", SCHEMA_VERSION - 1
    _database_of_schema(path, old)
    monkeypatch.setattr(serving, "run", lambda *a, **k: None)
    monkeypatch.setenv("ORYLUNEX_DB", "")  # serve sets both: put back after the test
    monkeypatch.setenv("ORYLUNEX_HOST", "")

    assert run(path, "serve", "--port", "0") == 0
    copy = tmp_path / f"orylunex.schema-{old}.db"
    assert str(copy) in capsys.readouterr().err
    assert _version_and_projects(copy) == (old, [("Web",)])
    assert _version_and_projects(path) == (SCHEMA_VERSION, [("Web",)])
    assert run(path, "serve", "--port", "0") == 0
    assert "Upgraded" not in capsys.readouterr().err


def test_serve_does_not_start_when_the_copy_cannot_be_made(tmp_path, capsys, monkeypatch):
    from orylunex.core import serving

    path, old = tmp_path / "orylunex.db", SCHEMA_VERSION - 1
    _database_of_schema(path, old)
    monkeypatch.setattr(serving, "run", lambda *a, **k: pytest.fail("the server must not start"))

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Database, "backup", full)
    assert run(path, "serve", "--port", "0") == 1
    assert "No space left on device" in capsys.readouterr().err
    assert _version_and_projects(path) == (old, [("Web",)])


def test_serve_leaves_the_database_alone_when_its_port_is_taken(tmp_path, capsys, monkeypatch):
    """The version that holds the port may still be writing to the file."""
    import socket

    from orylunex.core import serving

    path, old = tmp_path / "orylunex.db", SCHEMA_VERSION - 1
    _database_of_schema(path, old)
    monkeypatch.setattr(serving, "run", lambda *a, **k: pytest.fail("the server must not start"))
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = str(other.getsockname()[1])
        assert run(path, "serve", "--port", port) == 1
    err = capsys.readouterr().err
    assert f"cannot listen on 127.0.0.1, port {port}: Address already in use." in err
    assert "--port" in err
    assert _version_and_projects(path) == (old, [("Web",)])
    assert [p.name for p in tmp_path.iterdir()] == ["orylunex.db"]


def test_the_release_builds_the_version_its_script_installs():
    """install.sh names the wheel it downloads: both are changed for a new version."""
    root = Path(__file__).parents[3]
    version = tomllib.loads((root / "apps/server/pyproject.toml").read_text())["project"]["version"]
    assert f'\nVERSION="{version}"\n' in (root / "install.sh").read_text()


def _address(db, *command):
    """Where the command would listen."""
    args = build_parser().parse_args(["--db", str(db), *command])
    choose_settings(args)
    return args.host, args.port


def test_serve_listens_on_8764_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("ORYLUNEX_PORT", raising=False)
    assert _address(tmp_path / "o.db", "serve") == ("127.0.0.1", 8764)
    monkeypatch.setenv("ORYLUNEX_PORT", "9001")
    assert _address(tmp_path / "o.db", "serve") == ("127.0.0.1", 9001)


def test_backup_leaves_only_the_copy(tmp_path):
    """The copy is written next to the destination under another name and appears whole, checked, or not at all."""
    path = tmp_path / "data" / "orylunex.db"
    Database(path).close()
    assert run(path, "backup", str(tmp_path / "out" / "copy.db")) == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["copy.db"]


def test_backup_to_a_drive_without_hard_links(tmp_path, monkeypatch):
    """FAT and exFAT drives, as most USB sticks, and some network shares."""
    path = tmp_path / "orylunex.db"
    Database(path).close()

    def refuse(*args):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr("orylunex.core.files.os.link", refuse)
    assert run(path, "backup", str(tmp_path / "copy.db")) == 0
    assert run(path, "backup", str(tmp_path / "copy.db")) == 1  # never replaced
    assert sorted(p.name for p in tmp_path.iterdir()) == ["copy.db", "orylunex.db"]


def test_a_copy_served_beside_the_original_leaves_its_attachments(tmp_path, static_dir, monkeypatch):
    """They share the folder, and the copy does not know the files that came after it."""
    from signing import make_app, signed_in

    path, copy = tmp_path / "orylunex.db", tmp_path / "copy.db"
    db = Database(path)
    services = build_services(db, tmp_path / "attachments")
    task = services.tasks.add("With files")
    services.attachments.add(task.id, "old.txt", b"old")
    assert run(path, "backup", str(copy)) == 0
    services.attachments.add(task.id, "new.txt", b"new")
    db.close()
    long_ago = 1_700_000_000
    for file in (tmp_path / "attachments").iterdir():
        os.utime(file, (long_ago, long_ago))
    for other in (copy, tmp_path / "empty.db"):
        with signed_in(make_app(other, static_dir=static_dir)):  # its jobs run at the start
            pass
    assert sorted(f.read_bytes() for f in (tmp_path / "attachments").iterdir()) == [b"new", b"old"]


def test_one_database_is_served_once(tmp_path, capsys, monkeypatch):
    """0.0.0.0 and 127.0.0.1 can hold one port side by side: the address alone does not tell."""
    from orylunex.core import serving

    path, old = tmp_path / "orylunex.db", SCHEMA_VERSION - 1
    seen = []

    def serve_again(*args, **kwargs):
        seen.append(run(path, "serve", "--port", "0"))

    monkeypatch.setattr(serving, "run", serve_again)
    assert run(path, "serve", "--port", "0") == 0
    assert seen == [1]
    assert f"Orylunex serves {path} already" in capsys.readouterr().err
    _database_of_schema(tmp_path / "b.db", old)
    monkeypatch.setattr(serving, "run", lambda *a, **k: seen.append("again"))
    assert run(path, "serve", "--port", "0") == 0  # the first one is over
    assert seen == [1, "again"]


def test_a_database_is_served_once_also_through_a_link(tmp_path, capsys, monkeypatch):
    """Two servers on one file would both run its jobs, and one could upgrade it under the other."""
    from orylunex.core import serving

    path, link = tmp_path / "real" / "orylunex.db", tmp_path / "link.db"
    Database(path).close()
    link.symlink_to(path)
    seen = []
    for first, second in ((path, link), (link, path)):
        monkeypatch.setattr(
            serving, "run", lambda *a, other=second, **k: seen.append(run(other, "serve", "--port", "0"))
        )
        assert run(first, "serve", "--port", "0") == 0
        assert f"Orylunex serves {second} already" in capsys.readouterr().err
    assert seen == [1, 1]


@pytest.mark.parametrize("linked", ["orylunex.db", "."])
def test_a_link_to_a_drive_that_is_not_there_makes_no_new_database(tmp_path, capsys, monkeypatch, linked):
    from orylunex.core import serving

    monkeypatch.setattr(serving, "run", lambda *a, **k: 0)
    here, drive = tmp_path / "here", tmp_path / "drive"
    if linked == ".":
        here.symlink_to(drive)
    else:
        here.mkdir()
        (here / linked).symlink_to(drive / linked)
    assert run(here / "orylunex.db", "serve", "--port", "0") == 1
    assert "through a link to a folder that does not exist" in capsys.readouterr().err
    assert not drive.exists()
    drive.mkdir()
    assert run(here / "orylunex.db", "serve", "--port", "0") == 0


@pytest.mark.parametrize(
    ("name", "value", "command"),
    [
        ("ORYLUNEX_PORT", "abc", ("serve",)),
        ("ORYLUNEX_PORT", "70000", ("serve",)),
        ("ORYLUNEX_MCP_PORT", "x", ("mcp", "--transport", "http")),
        ("ORYLUNEX_HOST", "a..b", ("serve",)),
        ("ORYLUNEX_SECURE_COOKIES", "yes", ("serve", "--port", "0")),
        ("ORYLUNEX_MAX_FILES_MB", "x", ("serve", "--port", "0")),
        ("ORYLUNEX_TRUSTED_PROXY", "proxy", ("serve", "--port", "0")),
    ],
)
def test_a_setting_that_cannot_be_is_named(tmp_path, capsys, monkeypatch, name, value, command):
    monkeypatch.setenv(name, value)
    assert run(tmp_path / "o.db", *command) == 1
    assert capsys.readouterr().err.startswith(f"Error: {name} must be ")
    assert list(tmp_path.iterdir()) == []


def test_a_port_that_cannot_be_stops_only_what_needs_it(tmp_path, capsys, monkeypatch):
    Database(tmp_path / "o.db").close()
    monkeypatch.setenv("ORYLUNEX_PORT", "abc")
    monkeypatch.setenv("ORYLUNEX_MCP_PORT", "abc")
    assert run(tmp_path / "o.db", "backup", str(tmp_path / "copy.db")) == 0
    # Nor from an agent's connection over stdio, or from the way back of an admin: refused here for other reasons.
    monkeypatch.delenv("ORYLUNEX_TOKEN", raising=False)
    assert run(tmp_path / "o.db", "mcp", "--as", "act_1") == 1
    assert "ORYLUNEX_TOKEN" in capsys.readouterr().err
    assert run(tmp_path / "o.db", "account", "admin", "nobody") == 1
    assert "PORT" not in capsys.readouterr().err
    assert run(tmp_path / "o.db", "account", "setup", "--name", "ana", "--password-stdin") == 1  # it prints the address
    assert "ORYLUNEX_PORT must be" in capsys.readouterr().err


@pytest.mark.parametrize("options", [("--port", "70000"), ("--port", "-1"), ("--host", ""), ("--host", "a..b")])
def test_serve_refuses_an_address_that_cannot_be(tmp_path, options):
    with pytest.raises(SystemExit) as exit_info:
        run(tmp_path / "o.db", "serve", *options)
    assert exit_info.value.code == 2


@pytest.mark.parametrize("empty", ["", " "])
def test_an_empty_address_in_the_environment_is_none(tmp_path, monkeypatch, empty):
    """Listening on every network is asked for by its address, never by an empty line in a file of settings."""
    for name in ("ORYLUNEX_HOST", "ORYLUNEX_PORT", "ORYLUNEX_MCP_HOST", "ORYLUNEX_MCP_PORT"):
        monkeypatch.setenv(name, empty)
    assert _address(tmp_path / "o.db", "serve") == ("127.0.0.1", 8764)
    assert _address(tmp_path / "o.db", "mcp", "--transport", "http") == ("127.0.0.1", 8765)


def test_serve_says_what_is_wrong_with_its_address_and_its_file(tmp_path, capsys):
    assert run(tmp_path / "o.db", "serve", "--port", "0", "--host", "192.0.2.5") == 1  # for documents: nobody has it
    err = capsys.readouterr().err
    assert "this machine does not have that address" in err or "assign requested address" in err
    assert "stop it first" not in err
    assert run(tmp_path, "serve", "--port", "0") == 1
    assert "is a folder" in capsys.readouterr().err


EVERY_ADDRESS = ".".join(["0"] * 4)  # what --host takes to listen on every network


def test_serve_on_every_network_says_that_a_name_is_needed(tmp_path, capsys, monkeypatch):
    from orylunex.core import serving

    monkeypatch.setattr(serving, "run", lambda *a, **k: None)
    monkeypatch.delenv("ORYLUNEX_ALLOWED_HOSTS")
    assert run(tmp_path / "o.db", "serve", "--port", "0", "--host", EVERY_ADDRESS) == 0
    err = capsys.readouterr().err
    assert "ORYLUNEX_ALLOWED_HOSTS" in err
    assert "allowed_hosts in config.toml" in err
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "192.168.1.20")
    assert run(tmp_path / "o.db", "serve", "--port", "0", "--host", EVERY_ADDRESS) == 0
    assert "ORYLUNEX_ALLOWED_HOSTS" not in capsys.readouterr().err


def test_the_version_is_shown(capsys):
    from importlib.metadata import version

    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"orylunex {version('orylunex')}\n"


def test_serve_answers_to_the_address_it_listens_on(tmp_path, monkeypatch):
    """The app reads the listening address from the environment (config.allowed_hosts): `--host` must reach it."""
    import os

    from orylunex import config
    from orylunex.core import serving

    started = {}
    monkeypatch.setattr(serving, "run", lambda *args, **kwargs: started.update(kwargs))
    monkeypatch.setattr(serving, "check_address", lambda host, port: None)  # not an address of this machine
    assert run(tmp_path / "o.db", "serve", "--host", "192.168.1.20", "--port", "8123") == 0
    assert (started["host"], started["port"], os.environ["ORYLUNEX_HOST"]) == ("192.168.1.20", 8123, "192.168.1.20")
    assert "192.168.1.20" in config.allowed_hosts()
    assert started["log_config"]["handlers"]["access"]["filters"] == ["without_query"]
    assert started["timeout_keep_alive"] == 75  # longer than reading a page, so the next click opens no connection


@pytest.mark.parametrize(
    ("host", "warned"),
    [("127.0.0.1", False), ("localhost", False), ("::1", False), ("10.8.0.1", True), ("orylunex.lan", True)],
)
def test_serve_warns_when_the_web_ui_is_reachable(tmp_path, capsys, monkeypatch, host, warned):
    """Never refuses to start; a host name that is not an address does not crash it."""
    from orylunex.core import serving

    path = tmp_path / "org.db"
    started = []
    monkeypatch.setattr(serving, "run", lambda *a, **k: started.append((k["host"], k["proxy_headers"])))
    monkeypatch.setattr(serving, "check_address", lambda host, port: None)  # not an address of this machine
    assert run(path, "serve", "--host", host) == 0
    err = capsys.readouterr().err
    warning = (
        f"Warning: the web UI listens on {host}. Serve it only on a private network or behind HTTPS: passwords and"
        " sessions cross the network as sent.\n"
    )
    assert (warning in err) == warned
    assert started == [(host, False)]


@pytest.mark.parametrize(
    ("proxy", "secure", "warned"),
    [("127.0.0.1", "", True), ("127.0.0.1", "0", True), ("127.0.0.1", "1", False), ("", "", False)],
)
def test_serve_warns_of_a_proxy_without_secure_cookies(tmp_path, capsys, monkeypatch, proxy, secure, warned):
    from orylunex.core import serving

    monkeypatch.setattr(serving, "run", lambda *a, **k: None)
    monkeypatch.setenv("ORYLUNEX_TRUSTED_PROXY", proxy)
    monkeypatch.setenv("ORYLUNEX_SECURE_COOKIES", secure)
    assert run(tmp_path / "org.db", "serve", "--port", "0") == 0
    err = capsys.readouterr().err
    assert ("ORYLUNEX_SECURE_COOKIES is off" in err) == ("secure_cookies = true in config.toml" in err) == warned


def test_serve_warns_about_what_other_users_of_the_machine_can_read(tmp_path, capsys, monkeypatch):
    """It says which command closes it, starts anyway, and changes no mode itself."""
    from orylunex.core import serving

    monkeypatch.setattr(serving, "run", lambda *a, **k: None)
    folder = tmp_path / "my data"
    path = folder / "org.db"
    assert run(path, "actor", "list") == 1  # nothing is there yet
    assert run(path, "serve", "--port", "0") == 0
    assert "can be read" not in capsys.readouterr().err
    Database(path).close()
    assert run(path, "serve", "--port", "0") == 0
    assert "can be read" not in capsys.readouterr().err  # what the server makes is private
    path.chmod(0o644)
    folder.chmod(0o755)
    assert run(path, "serve", "--port", "0") == 0
    assert capsys.readouterr().err == (
        f"Warning: {path} can be read by other users of this machine. Run: chmod 600 '{path}'\n"
        f"Warning: {folder} can be read by other users of this machine. Run: chmod 700 '{folder}'\n"
    )
    assert (path.stat().st_mode & 0o777, folder.stat().st_mode & 0o777) == (0o644, 0o755)


def test_the_default_database_is_the_same_from_every_folder(tmp_path, capsys, monkeypatch):
    """One in the current folder, where the default was once, is named and left alone."""
    from orylunex.core import serving

    home, here = tmp_path / "home", tmp_path / "clone"
    home.mkdir()
    here.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ORYLUNEX_DB", "")  # serve sets it: put back after the test
    monkeypatch.setattr(serving, "run", lambda *a, **k: None)
    monkeypatch.chdir(here)
    used = home / ".orylunex" / "orylunex.db"

    assert main(["sample"]) == 0
    assert (used.is_file(), used.parent.stat().st_mode & 0o777) == (True, 0o700)
    assert (list(here.iterdir()), capsys.readouterr().err) == ([], "")

    local = here / "data" / "orylunex.db"
    Database(local).close()
    before = local.read_bytes()
    monkeypatch.setenv("ORYLUNEX_DB", "")
    assert main(["serve", "--port", "0"]) == 0
    assert capsys.readouterr().err == (
        f"Note: this uses {used}, not the data/orylunex.db of this folder."
        " To use that one, put --db data/orylunex.db right after orylunex.\n"
    )
    assert local.read_bytes() == before

    # A file that is named, either way, needs no note.
    assert main(["--db", "data/orylunex.db", "actor", "list"]) == 0
    monkeypatch.setenv("ORYLUNEX_DB", "data/orylunex.db")
    assert main(["actor", "list"]) == 0
    assert capsys.readouterr().err == ""
