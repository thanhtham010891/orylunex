import shutil
import signal

import pytest
from runner_stage import Stage
from runner_world import STEERING, commit, git

from orylunex.runner import loop
from orylunex.runner.git import Repo
from orylunex.runner.orbitfile import parse
from orylunex.runner.owner import Owner
from orylunex.runner.places import Places
from orylunex.runner.state import State

TEXT = """
project = "WEB"
server = "http://127.0.0.1:8765"
repository = "{repository}"
base_branch = "main"
private_paths = ["/work/data"]
{more}
[limits]
{limits}
[[agents]]
id = "act_pm000000"
name = "pm"
does = "plan"
token = "oryl_pm"
[[agents]]
id = "act_dev00000"
name = "backend-dev"
does = "develop"
token = "oryl_dev"
[[agents]]
id = "act_lead0000"
name = "lead"
does = "review"
token = "oryl_lead"
[[agents]]
id = "act_test0000"
name = "tester"
does = "test"
token = "oryl_test"
"""


@pytest.fixture
def make_team(tmp_path):
    def make(more="", limits="", repository=None, without=()):
        text = TEXT.format(repository=repository or tmp_path / "shop", more=more, limits=limits)
        head, *agents = text.split("[[agents]]")
        kept = [a for a in agents if not any(f'"{w}"' in a for w in without)]
        return parse("[[agents]]".join([head, *kept]), tmp_path / "orbit.toml")

    return make


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """The repository of the tests, made once and copied: each command of git takes a while."""
    if shutil.which("git") is None:
        pytest.skip("git is needed")
    folder = tmp_path_factory.mktemp("template")
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "Owner")
    git(folder, "config", "user.email", "owner@example.com")
    for name, text in ((".gitignore", "node_modules/\n*.log\n"), (STEERING, "Be careful.\n"), ("a.txt", "one\n")):
        commit(folder, name, text)
    return folder


@pytest.fixture
def repo(tmp_path, template):
    return Repo(shutil.copytree(template, tmp_path / "shop"))


@pytest.fixture
def make(repo, make_team):
    def build(more=""):
        state = State(base=repo.commit_of("main"))
        said = []
        places = Places(repo, make_team(more), state, Owner(state, said.append))
        places.said = said
        return places

    return build


@pytest.fixture(autouse=True)
def signals():
    """The end of a runner ignores them for good: its process ends right after."""
    numbers = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    before = [signal.getsignal(n) for n in numbers]
    yield
    for number, handler in zip(numbers, before, strict=True):
        signal.signal(number, handler)


@pytest.fixture
def stage(tmp_path, repo, make_team, monkeypatch):
    monkeypatch.setattr(loop, "ASK_EVERY", 0.2)
    monkeypatch.setattr(loop, "KILL_AFTER", 1)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    made = []

    def make(milestones, more="", limits="", without=()):
        made.append(Stage(tmp_path, repo, make_team(more, limits, without=without), milestones))
        return made[-1]

    yield make
    for each in made:
        for live in list(each.runner.runs.live):
            live.run.stop("cut")
            each.runner.runs.end(live, 0)
