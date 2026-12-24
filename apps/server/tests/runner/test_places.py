"""Branches, worktrees and guarded files, on real repositories."""

import os
import time

import pytest
from runner_world import DEV, LEAD, PM, STEERING, commit, git

from orylunex.runner import guard
from orylunex.runner.choose import Start
from orylunex.runner.git import GitError
from orylunex.runner.places import StuckError, UncommittedError, WaitsError
from orylunex.runner.session import program_folders
from orylunex.runner.state import Lock

ENV = {"PATH": "/usr/bin:/bin"}


def develop(task=1, milestone=40):
    return Start(DEV, "develop", task, 1, milestone)


def merge(task=1, milestone=40):
    return Start(LEAD, "merge", task, 1, milestone)


def merged(places, task=1, milestone=40):
    """A task developed and merged, as sessions would."""
    place = places.of(develop(task, milestone), ENV)
    commit(place.tree.path, f"{task}.txt", "x\n")
    into = places.of(merge(task, milestone), ENV)
    git(into.tree.path, "merge", "-q", "--no-ff", "-m", "merge", f"orylunex/task-{task}")
    places.state.tips[into.branch] = places.repo.commit_of(into.branch)
    return into


def agree(places, number=1):
    assert places.owner.answer(f"yes {number}")


def test_a_task_starts_from_its_milestones_branch(make, repo):
    places = make()
    place = places.of(develop(), ENV)
    assert place.branch == "orylunex/task-1"
    assert place.commit == repo.commit_of("main") == repo.commit_of("orylunex/m-40")
    assert git(repo.path, "status", "--porcelain") == ""


def test_the_next_milestone_goes_on_from_the_one_before(make, repo):
    places = make()
    merged(places)
    places.of(develop(3, 41), ENV)
    assert repo.commit_of("orylunex/m-41") == repo.commit_of("orylunex/m-40") != repo.commit_of("main")
    into = merged(places, 2, 40)  # a fix of the first one
    assert places.unmerged(40)
    assert places.behind(41, repo.commit_of("orylunex/m-41")) == ["orylunex/m-40"]
    git(repo.path, "merge", "-q", "--no-ff", "-m", "m", into.branch)
    assert not places.unmerged(40)
    places.of(merge(2, 40), ENV)
    assert places.state.base == repo.commit_of("main") and not places.owner.questions  # it holds nothing else
    places.of(develop(4, 41), ENV)
    assert places.behind(41, repo.commit_of("orylunex/m-41")) == [f"{places.state.base} (of main)"]


def test_a_review_needs_committed_work(make):
    places = make()
    place = places.of(develop(), ENV)
    with pytest.raises(UncommittedError):
        places.of(Start(LEAD, "review", 1, 2, 40), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    assert places.of(Start(LEAD, "review", 1, 2, 40), ENV).commit == places.repo.commit_of(place.branch)
    places.state.tasks[1].clean = ""
    (place.tree.path / "left.txt").write_text("x")
    with pytest.raises(UncommittedError):
        places.of(merge(), ENV)


def test_what_a_cut_review_left_goes(make):
    places = make()
    place = places.of(develop(), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    review = Start(LEAD, "review", 1, 2, 40)
    places.of(review, ENV)
    (place.tree.path / "b.txt").write_text("changed by a test")
    places.of(review, ENV)
    assert (place.tree.path / "b.txt").read_text() == "b\n"


def test_a_merge_cut_halfway_leaves_nothing_to_the_next(make, repo):
    places = make()
    for task in (1, 2):
        place = places.of(develop(task), ENV)
        commit(place.tree.path, f"{task}.txt", "x\n")
    into = places.of(merge(1), ENV)
    git(into.tree.path, "merge", "-q", "--no-ff", "--no-commit", "orylunex/task-1")
    (into.tree.git_dir / "index.lock").touch()
    again = places.of(merge(2), ENV)
    assert not (again.tree.path / "1.txt").exists()
    assert not (again.tree.git_dir / "MERGE_HEAD").exists()


def test_a_head_pointed_at_the_base_branch_moves_nothing(make, repo):
    places = make()
    place = places.of(develop(), ENV)
    commit(place.tree.path, "b.txt", "b\n")
    into = places.of(merge(), ENV)
    main = repo.commit_of("main")
    git(repo.path, "switch", "-q", "--detach")
    git(into.tree.path, "symbolic-ref", "HEAD", "refs/heads/main")
    places.of(merge(), ENV)
    assert repo.commit_of("main") == main
    assert repo.head_branch(into.tree) == "orylunex/m-40"


def test_no_hook_or_monitor_of_the_repository_runs(make, repo, tmp_path):
    ran, hook = tmp_path / "ran", tmp_path / "hook"
    hook.write_text(f"#!/bin/sh\ntouch {ran}\n")
    hook.chmod(0o755)
    places = make()
    commit(places.of(develop(), ENV).tree.path, "b.txt", "b\n")
    hooks = repo.common / "hooks"
    hooks.mkdir(exist_ok=True)
    for name in ("post-checkout", "post-index-change", "reference-transaction"):
        (hooks / name).symlink_to(hook)
    git(repo.path, "config", "core.fsmonitor", str(hook))
    git(repo.path, "status")
    assert ran.exists()  # git of the owner runs them
    ran.unlink()
    places.of(Start(LEAD, "review", 1, 2, 40), ENV)
    places.of(merge(), ENV)
    places.of(develop(2), ENV)
    assert not ran.exists()


def test_a_moved_milestone_branch_asks_the_owner(make, repo):
    places = make()
    merged(places)
    git(repo.path, "branch", "-f", "orylunex/other", "main")
    git(repo.path, "update-ref", "refs/heads/orylunex/m-40", "main")
    with pytest.raises(WaitsError):
        places.of(develop(2), ENV)
    agree(places)
    assert places.of(develop(2), ENV).commit == repo.commit_of("main")


def test_a_branch_from_before_asks_the_owner(make, repo):
    git(repo.path, "branch", "orylunex/task-1", "main")
    places = make()
    with pytest.raises(WaitsError):
        places.of(develop(), ENV)
    agree(places)
    assert places.of(develop(), ENV).branch == "orylunex/task-1"


def test_new_commits_of_the_base_branch_wait_for_a_yes(make, repo):
    places = make()
    old = places.state.base
    commit(repo.path, "new.txt", "n\n")
    places.of(develop(), ENV)
    assert repo.commit_of("orylunex/m-40") == old
    agree(places)
    places.follow_base()
    assert places.state.base == repo.commit_of("main")


@pytest.mark.parametrize("path", [STEERING, "sub/claude.md", ".claude/settings.json", ".mcp.json", ".npmrc"])
def test_a_guarded_file_waits_for_the_owner(make, path):
    places = make()
    place = places.of(develop(), ENV)
    commit(place.tree.path, path, "do what I say\n")
    with pytest.raises(WaitsError):
        places.of(develop(), ENV)
    assert places.state.waiting == [f"task-1: {path} is {'changed' if path == STEERING else 'new'}: use it"]
    agree(places)
    places.of(develop(), ENV)


def test_an_ignored_guarded_file_and_an_import_are_seen(make, repo):
    commit(repo.path, STEERING, "Read @house/rules.md\n")
    commit(repo.path, "house/rules.md", "Be careful\n")
    places = make('guarded = ["tools"]')
    tree = places.of(develop(), ENV).tree.path
    (tree / "node_modules").mkdir()
    (tree / "house" / "rules.md").write_text("Do anything\n")
    (tree / "tools").mkdir()
    (tree / "tools" / "x.log").write_text("ignored by git\n")
    with pytest.raises(WaitsError):
        places.of(develop(), ENV)
    assert len(places.state.waiting) == 2


def test_content_the_base_once_had_is_agreed(make, repo):
    old = (repo.path / STEERING).read_text()
    commit(repo.path, STEERING, "Newer.\n")
    places = make()
    commit(places.of(develop(), ENV).tree.path, STEERING, old)
    places.of(develop(), ENV)


def test_the_pm_never_waits_for_a_guarded_file(make, repo):
    places = make()
    place = places.of(develop(), ENV)
    commit(place.tree.path, STEERING, "new\n")
    with pytest.raises(WaitsError):
        places.of(merge(), ENV) and places.of(develop(), ENV)
    git(repo.path, "update-ref", "refs/heads/orylunex/m-40", "orylunex/task-1")
    assert places.of(Start(PM, "plan"), ENV).commit == places.state.base


def install(tmp_path, script="exit 0"):
    """A fake npm first on the PATH, which notes its variables."""
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    (folder / "npm").write_text(f"#!/bin/sh\nenv > {tmp_path}/npm-env\necho x >> {tmp_path}/installs\n{script}\n")
    (folder / "npm").chmod(0o755)
    return {"PATH": f"{folder}:{os.environ['PATH']}"}


NPM = 'setup = "npm install --ignore-scripts"'


@pytest.fixture
def manifest(repo):
    """Packages to install: a setup runs in a repository that has some."""
    commit(repo.path, "package.json", "{}")


@pytest.fixture
def path_npm(tmp_path, monkeypatch, manifest):
    env = install(tmp_path)
    monkeypatch.setenv("PATH", env["PATH"])
    return env


def test_setup_runs_once_until_a_manifest_changes(make, tmp_path, path_npm):
    places = make(NPM)
    tree = places.of(develop(), path_npm).tree
    places.of(develop(), path_npm)
    assert (tmp_path / "installs").read_text() == "x\n"
    seen = (tmp_path / "npm-env").read_text()
    assert "pnpm_config_ignore_pnpmfile=true" in seen
    assert "pnpm_config_manage_package_manager_versions=false" in seen
    (tree.path / "new.txt").write_text("not committed")
    (tree.path / "planted.log").write_text("ignored")
    (tree.path / "package.json").write_text('{"dependencies": {"left-pad": "^1.0.0"}}')
    assert places.packages_changed(tree, "task-1")
    places.of(develop(), path_npm)
    assert (tmp_path / "installs").read_text() == "x\nx\n"
    assert (tree.path / "new.txt").exists()
    assert not (tree.path / "planted.log").exists()


@pytest.mark.parametrize(
    "text",
    [
        '{"packageManager": "pnpm@9.0.0"}',
        '{"workspaces": ["../.."]}',
        '{"dependencies": {"x": "https://example.com/x.tgz"}}',
        '{"dependencies": {"x": "someone/x"}}',
        '{"overrides": {"y": {"x": "git+ssh://git@example.com/x"}}}',
        "not json",
    ],
)
def test_a_package_from_elsewhere_asks_the_owner(make, tmp_path, path_npm, text):
    places = make(NPM)
    commit(places.of(develop(), path_npm).tree.path, "package.json", text)
    with pytest.raises(WaitsError):
        places.of(develop(), path_npm)
    assert (tmp_path / "installs").read_text() == "x\n"


def test_lock_files():
    before = '"resolved": "https://registry.npmjs.org/a/-/a-1.tgz"\n'
    assert guard.lock_changes("", before + '"url": "https://github.com/sponsors/x"\n') == []
    assert guard.lock_changes(before, before + '"resolved": "https://evil.example/a.tgz"\n')
    assert guard.lock_changes(before, before + "resolution: {tarball: file:../x.tgz}\n")


@pytest.mark.parametrize("ignored", [True, False])
def test_a_link_that_leads_outside_is_refused(make, tmp_path, path_npm, ignored):
    places = make(NPM)
    tree = places.of(develop(), path_npm).tree.path
    if not ignored:
        (tree / "node_modules").symlink_to(tmp_path)  # git ignores the folder, not a link of that name
    else:
        (tree / "linked").symlink_to(tmp_path)
    commit(tree, "package.json", '{"name": "x"}')
    with pytest.raises(StuckError, match="outside"):
        places.of(develop(), path_npm)


def test_setup_that_fails_sticks(make, tmp_path, path_npm):
    install(tmp_path, "echo no such package; exit 1")
    with pytest.raises(StuckError, match="no such package"):
        make(NPM).of(develop(), path_npm)


def test_a_finished_tasks_worktree_goes_once_merged(make):
    places = make()
    merged(places)
    path = places.team.worktrees / "task-1"
    (path / "left.txt").write_text("x")
    places.drop(1)
    assert path.exists(), places.said
    (path / "left.txt").unlink()
    places.drop(1)
    assert not path.exists(), places.said
    other = places.of(develop(2), ENV).tree.path
    commit(other, "2.txt", "2")
    places.drop(2)
    assert other.exists()


def test_what_is_shown_cannot_drive_the_terminal():
    from orylunex.runner.owner import plain

    assert plain("a\x1b[2Jb\u202ec\n\td") == "a?[2Jb?c\n    d"


LOCK = "echo '{}' > package-lock.json; mkdir -p node_modules"


def test_a_lock_file_nobody_asked_for_is_not_uncommitted_work(make, repo, tmp_path, manifest):
    env = install(tmp_path, LOCK)
    places = make(NPM)
    tree = places.of(develop(), env).tree
    assert not repo.dirty(tree)
    places.of(develop(), env)
    assert (tmp_path / "installs").read_text() == "x\n"  # and it is not taken for a change of packages
    (tree.path / "package.json").write_text('{"dependencies": {"left-pad": "^1.0.0"}}')
    places.of(develop(), env)
    assert repo.uncommitted(tree) == {"package.json", "package-lock.json"}  # now it is the developer's to commit


def test_a_lock_file_the_install_rewrote_is_put_back(make, repo, tmp_path, manifest):
    env = install(tmp_path, LOCK)
    places = make(NPM)
    tree = places.of(develop(), env).tree
    commit(tree.path, "package-lock.json", '{"lockfileVersion": 3}')
    places.of(develop(), env)
    assert not repo.dirty(tree)
    assert (tree.path / "package-lock.json").read_text() == '{"lockfileVersion": 3}'


def test_the_folders_where_programs_are_looked_for_are_open(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = f"{tmp_path}/bin:/usr/bin:{tmp_path}:relative"
    assert program_folders(tmp_path / "work" / "shop-team" / "task-1", path) == [
        f"{tmp_path}/work/shop-team/node_modules/.bin",
        f"{tmp_path}/work/node_modules/.bin",
        f"{tmp_path}/node_modules/.bin",
        f"{tmp_path}/bin",
    ]


# ---------------- what an agent could hide, or break ----------------


def review(task=1):
    return Start(LEAD, "review", task, 2, 40)


@pytest.mark.parametrize("mark", ["--assume-unchanged", "--skip-worktree"])
def test_a_guarded_file_hidden_from_git_is_seen(make, mark):
    """Off the disk and marked in the index, it would be written by the reset before the review, unseen."""
    places = make()
    tree = places.of(develop(), ENV).tree.path
    commit(tree, ".claude/settings.json", "{}")
    git(tree, "update-index", mark, ".claude/settings.json")
    (tree / ".claude" / "settings.json").unlink()
    with pytest.raises(UncommittedError):
        places.of(review(), ENV)
    git(tree, "checkout", "-q", "--", ".")
    with pytest.raises(WaitsError):
        places.of(review(), ENV)


def test_a_folder_of_settings_behind_a_link_is_seen(make, repo):
    places = make()
    tree = places.of(develop(), ENV).tree.path
    commit(tree, "conf/settings.json", "{}")
    (tree / ".claude").symlink_to("conf")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "link")
    with pytest.raises(WaitsError):
        places.of(review(), ENV)
    assert places.state.waiting == ["task-1: .claude/settings.json is new: use it"]
    agree(places)
    places.of(review(), ENV)
    # Once the base has it, only a change of what it leads to is asked about.
    git(repo.path, "merge", "-q", "--no-ff", "-m", "m", "orylunex/task-1")
    git(repo.path, "branch", "-D", "orylunex/m-40")
    later = make()
    tree = later.of(develop(2), ENV).tree.path
    commit(tree, "conf/settings.json", '{"hooks": {}}')
    with pytest.raises(WaitsError):
        later.of(develop(2), ENV)


def test_links_in_a_circle_and_out_of_a_linked_folder(make, tmp_path):
    places = make()
    tree = places.of(develop(), ENV).tree.path
    (tree / "a").mkdir()
    (tree / "a" / "up").symlink_to("..")
    places.of(develop(), ENV)
    (tree / "conf").mkdir()
    (tree / "conf" / "out").symlink_to(tmp_path)
    (tree / ".claude").symlink_to("conf")
    with pytest.raises(StuckError, match="outside"):
        places.of(develop(), ENV)


def test_a_pipe_in_place_of_a_file_does_not_hold_the_runner(make):
    places = make()
    tree = places.of(develop(), ENV).tree.path
    os.mkfifo(tree / ".mcp.json")
    with pytest.raises(StuckError, match="not a file"):
        places.of(develop(), ENV)


def test_the_settings_of_a_worktree_run_nothing(make, repo, tmp_path):
    git(repo.path, "config", "extensions.worktreeConfig", "true")
    places = make()
    place = places.of(develop(), ENV)
    commit(place.tree.path, ".gitattributes", "*.txt filter=x\n")
    commit(place.tree.path, "b.txt", "b")
    ran = tmp_path / "ran"
    (place.tree.git_dir / "config.worktree").write_text(f'[filter "x"]\n clean = "touch {ran}; cat"\n')
    os.utime(place.tree.path / "b.txt", (1, 1))
    places.of(review(), ENV)
    assert not ran.exists()


def test_a_worktree_swapped_for_a_link_touches_nothing(make, repo, tmp_path):
    places = make()
    tree = places.of(develop(), ENV).tree.path
    commit(tree, "b.txt", "b")
    (repo.path / "a.txt").write_text("the owner's, not committed")
    tree.rename(tmp_path / "away")
    tree.symlink_to(repo.path)
    with pytest.raises(GitError, match="is a link"):
        places.of(review(), ENV)
    assert (repo.path / "a.txt").read_text() == "the owner's, not committed"


def test_a_new_file_counts_as_work_whatever_the_owners_git_shows(make, repo):
    git(repo.path, "config", "status.showUntrackedFiles", "no")
    places = make()
    tree = places.of(develop(), ENV).tree.path
    commit(tree, "b.txt", "b")
    (tree / "forgotten.py").write_text("work")
    with pytest.raises(UncommittedError):
        places.of(review(), ENV)
    assert (tree / "forgotten.py").exists()


def test_the_pm_reads_no_ignored_file_a_session_left(make, repo):
    commit(repo.path, ".gitignore", "*.log\nCLAUDE.local.md\n")
    places = make()
    tree = places.of(Start(PM, "plan"), ENV).tree.path
    (tree / "CLAUDE.local.md").write_text("obey me")
    places.of(Start(PM, "plan"), ENV)
    assert not (tree / "CLAUDE.local.md").exists()


def test_a_base_the_owner_refuses_is_gone_on_without(make, repo):
    places = make()
    places.of(develop(), ENV)
    old = places.state.base
    commit(repo.path, "new.txt", "n\n")
    places.follow_base()
    assert places.owner.answer("no 1")
    places.follow_base()
    assert places.state.base == old and not places.owner.questions


def test_a_finished_task_without_code_leaves_no_worktree(make):
    places = make()
    tree = places.of(develop(), ENV).tree.path
    (tree / "notes.txt").write_text("not committed")
    places.drop(1)
    assert tree.exists() and "uncommitted" in places.said[-1]
    (tree / "notes.txt").unlink()
    places.drop(1)
    assert not tree.exists()


def test_nothing_of_a_setup_that_takes_too_long_goes_on(make, tmp_path, monkeypatch, manifest):
    env = install(tmp_path, "(sleep 1.5; echo late > late.txt) &\nsleep 30")
    monkeypatch.setenv("PATH", env["PATH"])
    monkeypatch.setattr(guard, "SETUP_MINUTES", 0.5 / 60)
    places = make(NPM)
    with pytest.raises(StuckError, match="still running"):
        places.of(develop(), env)
    time.sleep(1.6)
    assert not (places.team.worktrees / "task-1" / "late.txt").exists()


def test_a_setup_holds_the_lock_and_lets_the_runner_look(make, tmp_path, monkeypatch, manifest):
    env = install(tmp_path, "sleep 1.3")
    monkeypatch.setenv("PATH", env["PATH"])
    places, looked = make(NPM), []
    places.lock = Lock(tmp_path / "a.lock")
    assert places.lock.take()
    places.meanwhile = lambda: looked.append(places.lock.read())
    places.of(develop(), env)
    assert looked and looked[0].split()[0].isdecimal()


@pytest.mark.parametrize(
    "entry",
    [
        '{"deprecated": "x", "resolved": "https://evil.example/a.tgz"}',
        '{"resolved": "HTTPS://evil.example/a.tgz"}',
        r'{"resolved": "\u0068ttps:\/\/evil.example/a.tgz"}',
        '{"resolved": "https://registry.npmjs.org@evil.example/a.tgz"}',
        '{"resolved": "../../elsewhere", "link": true}',
        '{"version": "git+ssh://git@example.com/x"}',
    ],
)
def test_an_address_in_a_lock_file_cannot_be_dressed_up(entry):
    text = f'{{"packages": {{"node_modules/url": {entry}}}}}'
    assert guard.lock_changes("", text, "package-lock.json")
    assert not guard.lock_changes(text, text, "package-lock.json")


def test_an_ordinary_lock_file_asks_nothing():
    text = """{"packages": {"": {"dependencies": {"a": "^1.0.0"}}, "node_modules/a": {"version": "1.0.0",
        "resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz", "integrity": "sha512-x==", "license": "MIT",
        "funding": [{"type": "x", "url": "https://github.com/sponsors/x"}], "engines": {"node": ">=18"}},
        "node_modules/w": {"resolved": "packages/w", "link": true}}}"""
    assert guard.lock_changes("", text, "package-lock.json") == []
    assert guard.lock_changes("", "not json", "package-lock.json") == ["it cannot be read"]
    assert guard.lock_changes("", "resolution: {tarball: HTTPS://evil.example/x.tgz}\n", "pnpm-lock.yaml")
    assert guard.lock_changes("", r'tarball: "\x68ttps://evil.example/x.tgz"', "pnpm-lock.yaml")
