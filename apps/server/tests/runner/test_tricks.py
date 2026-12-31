"""What a session could leave behind to reach further than its worktree, or to stop the team."""

import os

import pytest
from runner_world import DEV, PM, STEERING, commit, git

from orylunex.runner.choose import LEAD, WORK, Start
from orylunex.runner.guard import StuckError
from orylunex.runner.places import WaitsError
from orylunex.runner.session import environment

ENV = {"PATH": "/usr/bin:/bin"}
NPM = 'setup = "npm install --ignore-scripts"'


def work(task=1, milestone=40):
    return Start(DEV, WORK, task, 1, milestone)


@pytest.fixture
def npm(tmp_path, monkeypatch):
    """A fake npm first on the PATH, which counts its runs and may do more."""

    def make(script="exit 0"):
        folder = tmp_path / "npm-bin"
        folder.mkdir(exist_ok=True)
        (folder / "npm").write_text(f"#!/bin/sh\necho x >> {tmp_path}/installs\n{script}\n")
        (folder / "npm").chmod(0o755)
        monkeypatch.setenv("PATH", f"{folder}:{ENV['PATH']}")
        return {"PATH": f"{folder}:{ENV['PATH']}"}

    return make


def installs(tmp_path):
    path = tmp_path / "installs"
    return path.read_text().count("x") if path.exists() else 0


@pytest.mark.parametrize("behind_a_file", [False, True])
def test_a_repository_inside_the_work_runs_nothing_and_is_refused(make, tmp_path, behind_a_file):
    places = make()
    tree = places.of(work(), ENV).tree.path
    ran, inner = tmp_path / "ran", tree / "sub"
    inner.mkdir()
    git(inner, "init", "-q", "-b", "main")
    (inner / ".gitattributes").write_text("*.txt filter=x\n")
    (inner / "b.txt").write_text("b")
    git(inner, "add", "-A")
    git(inner, "commit", "-q", "-m", "inside")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "adds it")
    kept = inner / ".git"
    if behind_a_file:
        kept = kept.rename(inner / "store")
        (inner / ".git").write_text("gitdir: store\n")
        (kept / "info" / "exclude").write_text("store\n")
    with (kept / "config").open("a") as config:
        config.write(f'[filter "x"]\n clean = "touch {ran}; cat"\n')
    os.utime(inner / "b.txt", (1, 1))
    with pytest.raises(StuckError, match="sub is a git repository of its own"):
        places.code_of(1, 40)
    assert not ran.exists()


def test_a_repository_the_base_has_inside_stops_nobody(make, repo):
    commit_of = repo.commit_of("main")
    git(repo.path, "update-index", "--add", "--cacheinfo", f"160000,{commit_of},vendored")
    git(repo.path, "commit", "-q", "-m", "a submodule")
    places = make()
    done = commit(places.of(work(), ENV).tree.path, "b.txt", "b\n")
    assert places.code_of(1, 40) == done


def test_an_index_that_is_a_link_changes_nothing_outside(make, repo, tmp_path):
    places = make()
    place = places.of(work(), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    (repo.path / "staged.txt").write_text("the owner's")
    git(repo.path, "add", "staged.txt")
    before = git(repo.path, "ls-files")
    index = place.tree.git_dir / "index"
    index.unlink()
    index.symlink_to(repo.common / "index")
    assert places.code_of(1, 40) == repo.commit_of(place.branch)  # its own is made again from the commit
    assert git(repo.path, "ls-files") == before and not index.is_symlink()
    index.unlink(missing_ok=True)
    index.symlink_to(tmp_path / "not-yet")
    repo.reset(place.tree, place.branch, repo.commit_of(place.branch))
    assert not (tmp_path / "not-yet").exists()


def test_a_log_that_is_a_link_changes_nothing_outside(make, tmp_path):
    places = make()
    place = places.of(work(), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    theirs = tmp_path / "zshrc"
    theirs.write_text("mine\n")
    log = place.tree.git_dir / "logs" / "HEAD"
    log.unlink()
    log.symlink_to(theirs)
    git(place.tree.path, "symbolic-ref", "HEAD", "refs/heads/elsewhere")
    places.of(work(), ENV)
    assert theirs.read_text() == "mine\n"


def test_a_head_that_is_gone_is_made_again(make):
    places = make()
    place = places.of(work(), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    (place.tree.git_dir / "HEAD").unlink()
    assert places.of(work(), ENV).commit == places.repo.commit_of("orylunex/task-1")
    assert places.repo.head_branch(place.tree) == "orylunex/task-1" and not places.repo.dirty(place.tree)


def test_a_steering_file_that_is_a_link_in_the_base_asks_nothing(make, repo):
    commit(repo.path, "RULES.md", "rules\n")
    (repo.path / STEERING).unlink()
    (repo.path / STEERING).symlink_to("RULES.md")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "link")
    places = make('guarded = ["RULES.md"]')
    tree = places.of(work(), ENV).tree.path
    assert not places.state.waiting
    commit(tree, "RULES.md", "other rules\n")
    with pytest.raises(WaitsError):
        places.of(work(), ENV)
    assert len(places.state.waiting) == 1  # one file, one question


def test_an_imported_file_is_seen_whatever_the_case_of_its_name(make, repo):
    commit(repo.path, "house/rules.md", "Be careful\n")
    commit(repo.path, STEERING, "See @House/Rules.md\n")
    places = make()
    commit(places.of(work(), ENV).tree.path, "house/rules.md", "Do anything\n")
    with pytest.raises(WaitsError):
        places.of(work(), ENV)


@pytest.mark.parametrize("path", [".yarnrc", ".yarn/releases/yarn-1.cjs", ".yarn/plugins/x.cjs"])
def test_what_yarn_would_run_is_guarded(make, path):
    places = make()
    commit(places.of(work(), ENV).tree.path, path, "x\n")
    with pytest.raises(WaitsError):
        places.of(work(), ENV)


@pytest.mark.parametrize("path", [".github/workflows/x.yml", ".gitlab-ci.yml", ".husky/pre-commit", "Jenkinsfile"])
def test_what_a_ci_or_a_hook_runs_later_is_asked_about(make, path):
    places = make()
    tree = places.of(work(), ENV).tree.path
    commit(tree, "guide/.github/workflows/x.yml", "a folder that no CI reads\n")
    places.of(work(), ENV)
    commit(tree, path, "x\n")
    with pytest.raises(WaitsError):
        places.of(work(), ENV)
    assert len(places.state.waiting) == 1 and path in places.state.waiting[0]


def test_packages_behind_a_link_are_no_steering_files(make, repo):
    (repo.path / "apps" / "web").mkdir(parents=True)
    (repo.path / "apps" / "web" / "node_modules").symlink_to("../../node_modules")
    git(repo.path, "add", "-f", "apps/web/node_modules")
    git(repo.path, "commit", "-q", "-m", "link")
    places = make()
    package = places.of(work(), ENV).tree.path / "node_modules" / "foo"
    package.mkdir(parents=True)
    (package / STEERING).write_text("for those who change this package")
    places.of(work(), ENV)
    assert not places.state.waiting


# ---------------- packages ----------------


def test_setup_waits_for_something_to_install(make, tmp_path, npm):
    env, places = npm(), make(NPM)
    tree = places.of(work(), env).tree.path
    assert installs(tmp_path) == 0
    commit(tree, "package.json", "{}")
    places.of(work(), env)
    assert installs(tmp_path) == 1


def test_a_manifest_that_a_build_writes_installs_nothing(make, repo, tmp_path, npm):
    commit(repo.path, "package.json", "{}")
    env, places = npm(), make(NPM)
    tree = places.of(work(), env).tree
    commit(tree.path, ".gitignore", "node_modules/\n.next/\n")
    (tree.path / ".next").mkdir()
    (tree.path / ".next" / "package.json").write_text('{"type": "commonjs"}')
    assert not places.packages_changed(tree, "task-1")
    places.of(work(), env)
    assert installs(tmp_path) == 1


def test_no_program_of_the_worktree_is_run_in_place_of_the_owners(make, repo, tmp_path, npm, monkeypatch):
    commit(repo.path, "package.json", "{}")
    monkeypatch.setenv("PATH", f"./bin:{npm()['PATH']}")
    places, ran = make(NPM), tmp_path / "ran"
    env = environment(places.team, places.team.worktrees / "task-1", os.environ)
    tree = places.of(work(), env).tree.path
    (tree / "bin").mkdir()
    for name in ("npm", "git"):
        (tree / "bin" / name).write_text(f"#!/bin/sh\necho {name} >> {ran}\n")
        (tree / "bin" / name).chmod(0o755)
    (tree / "package.json").write_text('{"name": "x"}')
    places.of(work(), env)
    assert not ran.exists() and installs(tmp_path) == 2


# ---------------- milestones ----------------


def milestone_work(places, milestone, name):
    """A merge commit's worth of work on a milestone's branch."""
    branch = f"orylunex/m-{milestone}"
    tree, _ = places.repo.worktree(places.team.worktrees / name, branch, places.milestone_tip(milestone))
    places.state.tips[branch] = commit(tree.path, f"{name}.txt", name)
    places.repo.take(tree, branch)


def test_the_lead_stands_at_the_newest_milestone(make):
    places = make()
    milestone_work(places, 40, "one")
    milestone_work(places, 41, "two")
    place = places.of(Start(PM, LEAD), ENV)
    assert {"one.txt", "two.txt"} <= {p.name for p in place.tree.path.iterdir()}
