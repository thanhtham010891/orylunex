"""`orylunex actor`: the person adds the agents and sets their roles."""

import json
import re

import pytest

from orylunex.actors.service import ActorService
from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.services import build_services


@pytest.fixture
def org(tmp_path):
    path = tmp_path / "org.db"
    db = Database(path)
    projects = build_services(db, tmp_path / "files").projects
    projects.add("Web")
    projects.add("API")
    db.close()
    return path


def actor(org, capsys, *options):
    """Runs `orylunex actor ...`: its exit code, what it printed and its errors."""
    code = main(["--db", str(org), "actor", *options])
    shown = capsys.readouterr()
    return code, shown.out, shown.err


def agent_id(out):
    found = re.search(r"Id:\s+(act_[0-9a-z]{8})", out)
    assert found, out
    return found.group(1)


def test_add_prints_the_id_the_token_once_and_the_settings_to_connect_with(org, capsys):
    code, out, _ = actor(org, capsys, "add", "dev-bot", "--in", "2:Developer", "--in", "1:pm")
    assert code == 0
    assert out.startswith("Added dev-bot (pm in project 1, developer in project 2).")
    public_id = agent_id(out)
    token = re.search(r"Token: (oryl_\S+)", out)
    assert token
    settings = json.loads(out[out.index("{") :])["mcpServers"]["orylunex"]
    assert settings["command"].endswith("orylunex")
    assert settings["args"] == ["--db", str(org.resolve()), "mcp", "--as", public_id]  # no --project
    assert settings["env"] == {"ORYLUNEX_TOKEN": token.group(1)}
    # Shown once: listing the agents never shows it again.
    code, out, _ = actor(org, capsys, "list")
    assert (code, out) == (0, f"{public_id}  dev-bot (pm in project 1, developer in project 2)\n")
    assert token.group(1) not in out


def test_the_settings_over_http_follow_when_the_server_s_url_is_known(org, capsys, monkeypatch):
    public_id = agent_id(actor(org, capsys, "add", "dev-bot")[1])
    out = actor(org, capsys, "token", public_id)[1]
    assert "--transport http" not in out
    monkeypatch.setenv("ORYLUNEX_MCP_URL", " http://10.8.0.1:8765/ ")
    code, out, _ = actor(org, capsys, "token", public_id)
    token = re.search(r"Token: (oryl_\S+)", out)
    assert code == 0
    assert token
    stdio, http = out[out.index("{") :].split("Or, for an agent that reaches orylunex mcp --transport http:\n")
    assert json.loads(stdio)["mcpServers"]["orylunex"]["args"][-2:] == ["--as", public_id]
    assert json.loads(http)["mcpServers"]["orylunex"] == {
        "type": "http",
        "url": "http://10.8.0.1:8765/mcp",
        "headers": {"X-Orylunex-Agent": public_id, "Authorization": f"Bearer {token.group(1)}"},
    }


def test_an_agent_may_be_added_in_no_project_yet(org, capsys):
    code, out, _ = actor(org, capsys, "add", "qa-bot")
    assert code == 0
    assert out.startswith("Added qa-bot (in no project).")


def test_set_changes_the_memberships(org, capsys):
    public_id = agent_id(actor(org, capsys, "add", "dev-bot", "--in", "1:tester")[1])
    assert actor(org, capsys, "set", public_id, "--in", "2:viewer")[1] == (
        "Changed: dev-bot (tester in project 1, viewer in project 2).\n"
    )
    assert actor(org, capsys, "set", public_id, "--out", "1", "--in", "2:pm")[1] == (
        "Changed: dev-bot (pm in project 2).\n"
    )
    assert actor(org, capsys, "set", public_id, "--out", "2")[1] == "Changed: dev-bot (in no project).\n"


def test_a_specialty_is_given_with_the_role_and_kept_while_the_project_is_not_given_again(org, capsys):
    out = actor(org, capsys, "add", "dev-bot", "--in", "1:developer: frontend ", "--in", "2:tester")[1]
    assert out.startswith("Added dev-bot (developer, frontend, in project 1, tester in project 2).")
    public_id = agent_id(out)
    assert actor(org, capsys, "set", public_id, "--in", "2:tester:e2e")[1] == (
        "Changed: dev-bot (developer, frontend, in project 1, tester, e2e, in project 2).\n"
    )
    assert actor(org, capsys, "set", public_id, "--in", "1:pm")[1] == (
        "Changed: dev-bot (pm in project 1, tester, e2e, in project 2).\n"
    )


def test_token_replaces_the_token(org, capsys):
    _, out, _ = actor(org, capsys, "add", "dev-bot", "--in", "1:tester")
    public_id = agent_id(out)
    code, again, _ = actor(org, capsys, "token", public_id)
    assert code == 0
    assert again.startswith("New token for dev-bot: the one before no longer works.")
    first, second = (re.search(r"Token: (oryl_\S+)", text) for text in (out, again))
    assert first
    assert second
    assert first.group(1) != second.group(1)


def test_disable_enable_and_remove(org, capsys):
    public_id = agent_id(actor(org, capsys, "add", "dev-bot", "--in", "1:viewer")[1])
    assert actor(org, capsys, "disable", public_id)[1] == "dev-bot (viewer in project 1, disabled).\n"
    assert actor(org, capsys, "enable", public_id)[1] == "dev-bot (viewer in project 1).\n"
    assert actor(org, capsys, "remove", public_id)[1] == "Removed dev-bot.\n"
    assert actor(org, capsys, "list")[1] == "No agent yet. Add one: orylunex actor add dev-bot --in 1:developer\n"


@pytest.mark.parametrize(
    ("options", "error"),
    [
        (["add", "me"], "'Me' is already the name of an actor"),
        (["add", "two words"], "An actor's name is"),
        (["add", "bot", "--in", "9:pm"], "Project 9 not found"),
        (["set", "act_00000000", "--in", "1:pm"], "No agent has the id act_00000000"),
        (["token", "dev-bot"], "No agent has the id dev-bot"),
        (["set", "act_00000000"], "Say what to change: --in or --out"),
        (["add", "bot", "--in", "1:pm", "--in", "1:tester"], "A project is given twice with --in"),
    ],
)
def test_a_refusal_says_why(org, capsys, options, error):
    code, out, err = actor(org, capsys, *options)
    assert (code, out) == (1, "")
    assert err.startswith(f"Error: {error}")


@pytest.mark.parametrize(
    "options",
    [
        ["add", "bot", "--role", "pm"],  # there is no role in the organization
        ["add", "bot", "--in", "1"],
        ["add", "bot", "--in", "web:pm"],
        ["add", "bot", "--in", "1:boss"],
        ["add", "bot", "--in", "1:pm:" + "x" * 21],  # a specialty is up to 20 characters
        ["set", "act_00000000", "--role", "pm"],
        ["set", "act_00000000", "--out", "web"],
    ],
)
def test_wrong_options_are_refused(org, capsys, options):
    with pytest.raises(SystemExit) as exit_info:
        main(["--db", str(org), "actor", *options])
    assert exit_info.value.code == 2


def test_a_database_the_web_app_never_made_is_left_alone(tmp_path, capsys):
    path = tmp_path / "nowhere.db"
    code, _, err = actor(path, capsys, "list")
    assert code == 1
    assert "Start the web app once with it" in err
    assert not path.exists()


def test_set_refuses_to_take_away_a_membership_the_agent_has_not(org, capsys):
    public_id = agent_id(actor(org, capsys, "add", "dev-bot", "--in", "1:pm")[1])
    code, out, err = actor(org, capsys, "set", public_id, "--out", "2")
    assert (code, out, err) == (1, "", "Error: dev-bot is not a member of project 2\n")


def test_an_agent_whose_only_project_was_deleted_is_in_no_project(org, tmp_path, capsys):
    public_id = agent_id(actor(org, capsys, "add", "dev-bot", "--in", "2:tester")[1])
    db = Database(org)
    build_services(db, tmp_path / "files").projects.delete(2)
    db.close()
    assert actor(org, capsys, "list")[1] == f"{public_id}  dev-bot (in no project)\n"


def test_a_missing_or_newer_file_is_refused(tmp_path, capsys):
    import sqlite3

    assert main(["--db", str(tmp_path / "none.db"), "actor", "list"]) == 1
    assert "There is no database" in capsys.readouterr().err
    assert not (tmp_path / "none.db").exists()
    newer = tmp_path / "newer.db"
    conn = sqlite3.connect(newer)
    conn.execute("PRAGMA user_version = 9999")
    conn.close()
    assert main(["--db", str(newer), "actor", "list"]) == 1
    assert "Error:" in capsys.readouterr().err


def test_a_project_has_at_most_one_pm(org, capsys):
    """The command line refuses a second PM of a project too."""
    assert actor(org, capsys, "add", "lead-bot", "--in", "1:pm")[0] == 0
    code, _, err = actor(org, capsys, "add", "two-bot", "--in", "1:pm")
    assert code == 1
    assert "already has a PM: lead-bot. Make that agent something else first." in err


def test_a_bug_is_not_shown_as_a_refusal(org, capsys, monkeypatch):
    """A ValueError that no rule raised is a bug: it ends the command with its traceback."""

    def broken(self):
        return int("x")

    monkeypatch.setattr(ActorService, "list", broken)
    with pytest.raises(ValueError, match="invalid literal"):
        actor(org, capsys, "list")
