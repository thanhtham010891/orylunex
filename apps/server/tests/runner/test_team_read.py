"""The team of a configuration, and what its sessions get of the environment."""

import json

import pytest

from orylunex.runner.session import allowed_tools, environment
from orylunex.runner.team import not_named


def test_a_configuration_becomes_a_team(make_team):
    more = 'setup = "pnpm install --ignore-scripts"\ncheck = "pnpm test"\nallowed_tools = ["Bash(node *)"]'
    team = make_team(more, "sessions = 2")
    assert (team.lead.id, team.lead.model, team.limits.sessions) == ("act_pm000000", "opus", 2)
    assert team.setup == ("pnpm", "install", "--ignore-scripts")
    said = make_team('setup = "npm ci --ignore-scripts --no-ignore-scripts"').setup
    assert said[-1] == "--ignore-scripts"  # npm obeys the last one
    assert "Bash(node *)" in allowed_tools(team, "work") and "Bash(node *)" not in allowed_tools(team, "lead")
    assert "Bash(echo *)" in allowed_tools(team, "work") and "Bash(echo *)" not in allowed_tools(team, "lead")


def test_a_folder_of_backups_the_sessions_could_read(make_team, tmp_path, monkeypatch):
    disk, home = tmp_path / "disk", tmp_path / "home"
    copies, at_home = disk / "orylunex-1", home / ".orylunex" / "copies"
    for folder in (copies / "x", at_home):
        folder.mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(disk)
    monkeypatch.setenv("HOME", str(home))

    def said(folder, *private, opened=()):
        named = f"private_paths = {json.dumps(['/work/data', *map(str, private)])}"
        text = f"allow_read = {json.dumps([*map(str, opened)])}"
        return not_named(make_team(text, named=named), [str(folder)])

    assert "private_paths" in said(copies)
    assert said(copies, disk) == said(copies, copies) == said(at_home) == ""
    assert "private_paths" in said(copies, link)  # the sandbox may close the link alone
    assert "allow_read" in said(copies, disk, opened=[copies / "x"])
    assert said(tmp_path / "unplugged") == ""  # not connected, or the path of a container
    monkeypatch.setattr("orylunex.runner.team.on_this_machine", lambda _server: False)
    assert said(copies) == ""


def test_an_answer_without_folders_asks_for_nothing(make_team):
    assert not_named(make_team(), None) == ""


@pytest.mark.parametrize(
    "name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_VERTEX", "GIT_DIR", "NODE_OPTIONS", "SECRET"]
)
def test_no_other_variable_reaches_a_session(make_team, tmp_path, name):
    found = environment(make_team('env = ["MINE"]'), tmp_path, {name: "x", "PATH": "/bin", "LC_ALL": "C", "MINE": "1"})
    assert name not in found
    assert {"PATH", "LC_ALL", "MINE", "npm_config_cache", "npm_config_script_shell"} <= set(found)
