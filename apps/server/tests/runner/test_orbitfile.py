import argparse
import json
import sys
from pathlib import Path

import pytest

from orylunex.core.errors import InvalidError
from orylunex.runner import cli
from orylunex.runner.orbitfile import load, not_named, parse
from orylunex.runner.session import allowed_tools, environment


def test_a_file_becomes_a_team(make_team):
    more = 'setup = "pnpm install --ignore-scripts"\ncheck = "pnpm test"\nallowed_tools = ["Bash(node *)"]'
    team = make_team(more, "sessions = 2")
    assert (team.lead.id, team.lead.model, team.limits.sessions) == ("act_pm000000", "sonnet", 2)
    assert team.setup == ("pnpm", "install", "--ignore-scripts")
    said = make_team('setup = "npm ci --ignore-scripts --no-ignore-scripts"').setup
    assert said[-1] == "--ignore-scripts"  # npm obeys the last one
    assert "Bash(node *)" in allowed_tools(team, "work") and "Bash(node *)" not in allowed_tools(team, "lead")


@pytest.mark.parametrize(
    "more",
    [
        'setup = "pnpm install"',
        'setup = "uv sync --ignore-scripts"',
        'setup = "npm install --ignore-scripts && sh x"',
        'check = "pnpm test; curl x"',
        'env = ["ANTHROPIC_API_KEY"]',
        'env = ["CLAUDE_CODE_USE_BEDROCK"]',
        'env = ["ANTHROPIC_BASE_URL"]',
        'network = ["*"]',
        'guarded = ["../x"]',
        'allow_read = ["/"]',
        'allow_read = ["~"]',
        'allow_read = ["/work"]',
        'allow_read = ["/srv/x/../data"]',
        'allow_read = ["~/.ssh/keys"]',
        'allow_read = ["~//.ssh"]',
        'allow_read = ["//work//data"]',
        'allow_read = ["~/.orylunex-workspaces/3"]',
        'setup = "npm install --ignore-scripts -- x"',
        "unknown = 1",
        "sandbox = 1",
        "[deputy]\nmodel = 'opus'",
    ],
)
def test_what_is_refused(make_team, more):
    with pytest.raises(InvalidError):
        make_team(more)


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
    monkeypatch.setattr("orylunex.runner.orbitfile.on_this_machine", lambda _server: False)
    assert said(copies) == ""


def test_an_answer_without_folders_asks_for_nothing(make_team):
    assert not_named(make_team(), None) == ""


@pytest.mark.parametrize(
    "lead",
    [
        "",
        'id = "pm"\ntoken = "oryl_pm"',
        'id = "act_pm000000"',
        'id = "act_pm000000"\ntoken = "pm"',
        'id = "act_pm000000"\ntoken = "oryl_pm"\nmodel = "gpt"',
        'id = "act_pm000000"\ntoken = "oryl_pm"\nname = "pm"',
    ],
)
def test_a_lead_that_is_refused(lead):
    with pytest.raises(InvalidError):
        parse(SMALLEST.split("[lead]")[0] + f"[lead]\n{lead}\n", Path("orbit.toml"))


def test_a_file_of_the_old_form_says_what_to_do():
    with pytest.raises(InvalidError, match="Write it again from Start orbit"):
        parse(f"agents = []\n{SMALLEST}", Path("orbit.toml"))


SMALLEST = """
project = "WEB"
server = "http://127.0.0.1:8765"
repository = "/work/shop"
base_branch = "main"
private_paths = ["none"]
[lead]
id = "act_pm000000"
token = "oryl_pm"
"""


@pytest.fixture
def command(monkeypatch, tmp_path):
    """`orylunex orbit`, started in a folder; what it would run is noted."""
    ran = []
    monkeypatch.setattr(cli, "work", lambda team: ran.append(team.path) or 0)
    monkeypatch.chdir(tmp_path)

    def run(*words):
        parser = argparse.ArgumentParser()
        cli.add_orbit_command(parser.add_subparsers())
        return cli.run_orbit_command(parser.parse_args(["orbit", *words]))

    return run, ran


def write(path):
    path.parent.mkdir(exist_ok=True)
    path.write_text(SMALLEST)
    path.chmod(0o600)
    return path.resolve()


def test_the_file_of_the_folder_is_the_default(command, tmp_path, capsys):
    run, ran = command
    assert run() == 1
    said = capsys.readouterr().err
    assert f"There is no orbit.toml in {Path.cwd()}" in said and "-f" in said
    here, other = write(tmp_path / "orbit.toml"), write(tmp_path / "other" / "shop.toml")
    assert run() == run("-f", "other/shop.toml") == run("--file", str(other)) == 0
    assert ran == [here, other, other]


def test_a_file_inside_a_repository_is_refused(command, tmp_path, capsys):
    run, ran = command
    write(tmp_path / "orbit.toml")
    (tmp_path / ".git").write_text("gitdir: elsewhere\n")  # as in a worktree; a folder in the first checkout
    assert run() == 1 and not ran
    assert "inside the git repository" in capsys.readouterr().err


def test_a_file_others_can_read_is_refused(tmp_path):
    path = tmp_path / "orbit.toml"
    path.write_text("")
    path.chmod(0o644)
    with pytest.raises(InvalidError, match="chmod 600"):
        load(path)


@pytest.mark.parametrize(
    "name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_VERTEX", "GIT_DIR", "NODE_OPTIONS", "SECRET"]
)
def test_no_other_variable_reaches_a_session(make_team, tmp_path, name):
    found = environment(make_team('env = ["MINE"]'), tmp_path, {name: "x", "PATH": "/bin", "LC_ALL": "C", "MINE": "1"})
    assert name not in found
    assert {"PATH", "LC_ALL", "MINE", "npm_config_cache", "npm_config_script_shell"} <= set(found)


@pytest.mark.skipif(sys.platform != "darwin", reason="the disk of a Mac takes capitals and small letters for the same")
def test_a_private_folder_in_other_letters_is_private(make_team):
    with pytest.raises(InvalidError, match="private"):
        make_team('allow_read = ["~/.SSH"]')
