import argparse
from dataclasses import replace
from pathlib import Path

import pytest

from orylunex.core.errors import InvalidError
from orylunex.runner import cli
from orylunex.runner.choose import step_of
from orylunex.runner.orbitfile import load
from orylunex.runner.session import environment


def test_a_file_becomes_a_team(make_team):
    team = make_team('setup = "pnpm install --ignore-scripts"\ncheck = "pnpm test"', "sessions = 2")
    assert (team.pm.name, team.merger.name, team.limits.sessions) == ("pm", "lead", 2)
    assert team.setup == ("pnpm", "install", "--ignore-scripts")


def test_without_a_reviewer_a_developer_merges(make_team):
    assert make_team(without=["review"]).merger.name == "backend-dev"


def test_every_reviewer_merges(make_team):
    team = make_team()
    second = replace(team.merger, id="act_lead0001")
    team = replace(team, agents=(*team.agents, second))
    assert [team.merges(a) for a in team.agents] == [False, False, True, False, True]
    assert step_of(team, second, team.merge_status) == "merge"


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
        "unknown = 1",
        "sandbox = 1",
    ],
)
def test_what_is_refused(make_team, more):
    with pytest.raises(InvalidError):
        make_team(more)


def test_a_team_needs_a_pm_and_a_developer(make_team):
    for without in ("plan", "develop"):
        with pytest.raises(InvalidError):
            make_team(without=[without])


SMALLEST = """
project = "WEB"
server = "http://127.0.0.1:8765"
repository = "/work/shop"
base_branch = "main"
private_paths = ["none"]
agents = [
    {id = "act_pm000000", name = "pm", does = "plan", token = "oryl_pm"},
    {id = "act_dev00000", name = "dev", does = "develop", token = "oryl_dev"},
]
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
