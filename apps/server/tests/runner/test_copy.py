"""Orbit's own copy of the user's repository: how it is made, and what is new brought into it."""

import os
import shlex
import shutil
import sys
import time
from pathlib import Path

import pytest
from runner_stage import Heard
from runner_world import commit, git

from orylunex.runner.commits import task_branch
from orylunex.runner.copy import Copy, CopyError, Follower
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.git import Repo, identity
from orylunex.runner.state import State
from orylunex.runner.team import Author


def wait(fetch):
    while not fetch.over():
        time.sleep(0.01)


@pytest.fixture
def shop(tmp_path, template):
    return shutil.copytree(template, tmp_path / "shop")


@pytest.fixture
def copy(tmp_path, shop):
    return Copy(shop, "main", tmp_path / "workspaces" / "3")


def everything(folder):
    """Every file of a folder, with its content and time."""
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file()}


def test_the_copy_holds_the_base_branch_alone_and_shares_no_file(copy, shop):
    git(shop, "branch", "other")
    git(shop, "tag", "v1")
    before = everything(shop)
    copy.make(wait)
    repo = Repo(copy.path, is_copy=True)
    assert repo.commit_of("main") == git(shop, "rev-parse", "main")
    assert git(copy.path, "for-each-ref", "--format=%(refname)").split() == [
        "refs/heads/main",
        "refs/orylunex/incoming",
    ]
    assert everything(shop) == before
    ours = {p.stat().st_ino for p in copy.path.rglob("*") if p.is_file()}
    assert not ours & {p.stat().st_ino for p in shop.rglob("*") if p.is_file()}
    assert not (copy.path / "objects" / "info" / "alternates").exists()
    assert not repo.checked_out("main")
    assert str(shop) not in (copy.path / "config").read_text()
    assert not (copy.workspace / "repository.new").exists()


def test_a_worktree_of_the_copy_works_while_the_base_branch_is_fetched(copy, shop):
    copy.make(wait)
    repo = Repo(copy.path, is_copy=True)
    base = repo.commit_of("main")
    repo.make_branch(task_branch(1), base)
    tree, _ = repo.worktree(copy.workspace / "worktrees" / "task-1", task_branch(1), base)
    mine = commit(tree.path, "b.txt", "two\n")
    new = commit(shop, "c.txt", "three\n")
    fetch = copy.fetch()
    wait(fetch)
    assert fetch.take() == new == repo.commit_of("main")
    repo.take(tree, task_branch(1))
    assert repo.commit_of(task_branch(1)) == mine
    assert not repo.dirty(tree)


def test_nothing_of_the_user_s_git_is_used(copy, shop, tmp_path, monkeypatch):
    ran = tmp_path / "ran"
    program = tmp_path / "program"
    program.write_text(f"#!/bin/sh\necho ran >> {ran}\n")
    program.chmod(0o755)
    settings = tmp_path / "gitconfig"
    settings.write_text(
        f"[user]\n\tname = Somebody\n\temail = somebody@example.com\n[core]\n\tfsmonitor = {program}\n"
        f"\tsshCommand = {program}\n[credential]\n\thelper = {program}\n"
        f"[uploadpack]\n\tpackObjectsHook = {program}\n[init]\n\ttemplateDir = {tmp_path}\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    copy.make(wait)
    repo = Repo(copy.path, is_copy=True)
    who = identity(repo.own, Author())
    assert {who["GIT_AUTHOR_NAME"], who["GIT_COMMITTER_EMAIL"]} == {"Orylunex", "orbit@orylunex.invalid"}
    assert who["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert not ran.exists()


def broken(folder, how, tmp_path):
    if how == "gone":
        shutil.rmtree(folder)
    elif how == "no repository":
        shutil.rmtree(folder / ".git")
    elif how == "no permission":
        folder.chmod(0)
    elif how == "no permission in it":
        (folder / ".git").chmod(0)
    elif how == "no branch":
        git(folder, "branch", "-m", "main", "trunk")


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
@pytest.mark.parametrize(
    ("how", "reason"),
    [
        ("gone", "folder"),
        ("no repository", "repository"),
        ("no permission", "permission"),
        ("no permission in it", "permission"),
        ("no branch", "branch"),
    ],
)
def test_a_repository_that_cannot_be_read_says_why(copy, shop, tmp_path, how, reason):
    broken(shop, how, tmp_path)
    try:
        with pytest.raises(CopyError) as said:
            copy.make(wait)
    finally:
        for folder in (shop, shop / ".git"):
            if folder.exists():
                folder.chmod(0o755)
    assert said.value.reason == reason
    assert not copy.is_there()
    assert not list(copy.workspace.iterdir())


def test_a_repository_without_a_commit_says_how_to_make_one(copy, shop):
    shutil.rmtree(shop)
    shop.mkdir()
    git(shop, "init", "-q", "-b", "main")
    with pytest.raises(CopyError, match="has no commit yet") as found:
        copy.make(wait)
    assert (found.value.reason, found.value.kind) == ("empty", "base")
    git(shop, *shlex.split(str(found.value).partition("first commit: git ")[2]))
    copy.make(wait)
    assert copy.is_there()


def test_a_folder_inside_a_repository_is_none(shop, tmp_path):
    (shop / "part").mkdir()
    with pytest.raises(CopyError) as said:
        Copy(shop / "part", "main", tmp_path / "3").make(wait)
    assert said.value.reason == "repository"


def test_a_first_copy_that_is_cut_leaves_nothing(copy):
    def cut(_fetch):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        copy.make(cut)
    assert not list(copy.workspace.iterdir())
    copy.make(wait)
    assert copy.is_there()


def test_what_a_killed_runner_left_is_cleaned(copy, shop):
    copy.make(wait)
    left = [
        copy.path / "refs" / "heads" / "main.lock",
        copy.path / "packed-refs.lock",
        copy.path / "refs" / "orylunex" / "incoming.lock",
        copy.path / "objects" / "pack" / "tmp_pack_1",
        copy.workspace / "repository.new" / "HEAD",
        copy.workspace / "worktrees" / "task-1.new" / "a.txt",
    ]
    for path in left:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    copy.clean()
    assert not [p for p in left if p.exists()]
    new = commit(shop, "c.txt", "three\n")
    fetch = copy.fetch()
    wait(fetch)
    assert fetch.take() == new


@pytest.mark.parametrize(
    ("text", "words"), [("*.png filter=lfs diff=lfs\n", "Git LFS"), ("*.c filter=indent\n", "the filter 'indent'")]
)
def test_a_repository_with_a_filter_is_refused(copy, shop, text, words):
    commit(shop, "images/.gitattributes", "# filter=none\n" + text)
    with pytest.raises(TeamEndsError, match=words) as said:
        copy.make(wait)
    assert said.value.kind == "unsupported"
    assert not copy.is_there()


def test_a_shallow_repository_and_one_with_a_rewritten_branch(shop, tmp_path):
    commit(shop, "b.txt", "two\n")
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{shop}", "shallow")
    copy = Copy(tmp_path / "shallow", "main", tmp_path / "3")
    copy.make(wait)
    repo = Repo(copy.path, is_copy=True)
    assert repo.commit_of("main") == git(shop, "rev-parse", "main")
    git(tmp_path / "shallow", "commit", "-q", "--amend", "-m", "other")
    fetch = copy.fetch()
    wait(fetch)
    assert fetch.take() == git(tmp_path / "shallow", "rev-parse", "main")


# ---------------- while the team works ----------------


@pytest.fixture
def followed(copy):
    copy.make(wait)
    said, now = [], [1000.0]
    follower = Follower(copy, Heard(State(), said), lambda: now[0])

    def rounds(seconds=0):
        now[0] += seconds
        for _ in range(200):
            follower.look()
            if follower._fetch is None:
                return
            time.sleep(0.01)

    follower.said, follower.rounds = said, rounds
    return follower


def test_what_is_new_comes_every_five_minutes_and_when_it_is_asked(followed, copy, shop):
    repo = Repo(copy.path, is_copy=True)
    first = commit(shop, "b.txt", "two\n")
    followed.rounds(200)
    assert repo.commit_of("main") != first
    followed.rounds(200)
    assert repo.commit_of("main") == first
    second = commit(shop, "b.txt", "three\n")
    followed.due = True
    followed.rounds()
    assert repo.commit_of("main") == second


def test_a_repository_that_is_away_stops_nothing(followed, shop):
    away = shop.rename(shop.with_name("away"))
    followed.rounds(400)
    followed.rounds(400)
    assert followed.unread["reason"] == "folder"
    assert len(followed.said) == 1
    away.rename(shop)
    followed.rounds(400)
    assert not followed.unread


def test_a_base_branch_that_is_gone_ends_the_team(followed, shop):
    git(shop, "branch", "-m", "main", "trunk")
    with pytest.raises(TeamEndsError) as said:
        followed.rounds(400)
    assert said.value.kind == "base"


def test_a_fetch_that_hangs_is_ended(copy, tmp_path):
    copy.make(wait)
    slow = tmp_path / "git"
    slow.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(60)\n")
    slow.chmod(0o755)
    copy.program = str(slow)
    fetch = copy.fetch()
    began = time.monotonic()
    assert not fetch.over()
    fetch.cancel()
    assert time.monotonic() - began < 5
    assert fetch._process.returncode is not None
    fetch = copy.fetch()
    fetch._until = 0
    with pytest.raises(CopyError) as said:
        fetch.over()
    assert said.value.reason == "slow"


def test_a_full_disk_is_said(copy, tmp_path):
    full = tmp_path / "git"
    full.write_text(
        '#!/bin/sh\ncase "$*" in *fetch*) echo "fatal: write error: No space left on device" >&2; exit 128;; esac\n'
        'exec git "$@"\n'
    )
    full.chmod(0o755)
    copy.program = str(full)
    with pytest.raises(CopyError) as said:
        copy.make(wait)
    assert said.value.reason == "disk"
    assert not Path(copy.path).exists()


def test_every_lock_of_a_killed_git_goes_and_an_older_base_branch_makes_room(copy, shop):
    git(shop, "branch", "-m", "main", "release")
    old = Copy(shop, "release", copy.workspace)
    old.make(wait)
    repo = Repo(old.path, is_copy=True)
    repo.make_branch(task_branch(1), repo.commit_of("release"))
    names = ("heads/orylunex/task-1", "orylunex/base", "orylunex/came/task-1", "orylunex/worktrees/task-1")
    for name in names:
        lock = old.path / "refs" / f"{name}.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.touch()
    git(shop, "branch", "-m", "release", "release/1")
    new = Copy(shop, "release/1", copy.workspace)
    new.clean()
    assert not [*(new.path / "refs").rglob("*.lock")]
    fetch = new.fetch()
    wait(fetch)
    assert fetch.take() == repo.commit_of("release/1")
    assert repo.commit_of("release") is None and repo.commit_of(task_branch(1))
