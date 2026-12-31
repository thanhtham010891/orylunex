import shutil
import signal
from dataclasses import replace

import pytest
from runner_stage import Heard, Stage
from runner_world import STEERING, commit, git

from orylunex.core.orbit_config import check
from orylunex.runner import asking, loop
from orylunex.runner.git import Repo
from orylunex.runner.places import Places
from orylunex.runner.state import State
from orylunex.runner.team import Lead, managed

TEXT = """
repository = "{repository}"
base_branch = "main"
{named}
{more}
[limits]
{limits}
"""


@pytest.fixture
def make_team(tmp_path):
    def make(more="", limits="", repository=None, named='private_paths = ["/work/data"]'):
        shop = repository or tmp_path / "shop"
        found = check(TEXT.format(repository=shop, more=more, limits=limits, named=named))
        assert found.configuration is not None, found.problems
        lead = Lead("act_pm000000", "oryl_pm", found.configuration.lead_model)
        team = managed(
            found.configuration, number=3, project="WEB", server="http://127.0.0.1:8765", lead=lead, folders=()
        )
        workspace = shop.with_name(f"{shop.name}-team")
        workspace.mkdir(parents=True, exist_ok=True)  # as workspace.py does
        return replace(team, path=tmp_path / "state", workspace=workspace)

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
        places = Places(repo, make_team(more), state, Heard(state, said))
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
    monkeypatch.setattr(asking, "ASK_EVERY", 0.2)
    monkeypatch.setattr(loop, "KILL_AFTER", 1)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    made = []

    def make(milestones, more="", limits=""):
        made.append(Stage(tmp_path, repo, make_team(more, limits), milestones))
        return made[-1]

    yield make
    for each in made:
        for live in list(each.runner.runs.live):
            live.run.stop("cut")
            each.runner.runs.end(live, 0)
