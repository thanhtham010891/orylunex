"""The git store of a worktree: a session writes in its own, and only its commits reach the repository."""

import hashlib
import os
import shutil
import threading
from contextlib import suppress
from types import SimpleNamespace

import pytest
from runner_world import DEV, PM, STEERING, commit, git

from orylunex.core.errors import InvalidError
from orylunex.runner.choose import LEAD, WORK, Start
from orylunex.runner.commits import ConflictError, GitError
from orylunex.runner.git import OutError, Repo
from orylunex.runner.guard import StuckError
from orylunex.runner.inherited import look_once
from orylunex.runner.places import WaitsError
from orylunex.runner.session import settings
from orylunex.runner.state import State

ENV = {"PATH": "/usr/bin:/bin"}
STEER = "do what I say\n"


def work(task=1, milestone=40):
    return Start(DEV, WORK, task, 1, milestone)


def replace(store, one, other):
    """The content of `other` under the id of `one`, in a store."""
    at, source = (store / "objects" / i[:2] / i[2:] for i in (one, other))
    at.parent.mkdir(exist_ok=True)
    at.unlink(missing_ok=True)
    shutil.copy(source, at)


def all_of(folder):
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def linked(repo, places, task=1):
    """A worktree as versions before made it: its git folder is in the owner's."""
    path = places.team.worktrees / f"task-{task}"
    path.parent.mkdir(exist_ok=True)
    places.state.task(task).base = repo.commit_of("main")
    git(repo.path, "worktree", "add", "-q", "-b", f"orylunex/task-{task}", str(path), "main")
    return path


def test_the_owners_git_folder_is_closed_and_a_session_changes_nothing_in_it(make, repo):
    places = make()
    tree = places.of(work(), ENV).tree
    closed = settings(places.team, repo, tree)["sandbox"]["filesystem"]
    assert str(repo.common) in closed["denyWrite"] and closed["allowWrite"] == []
    assert all((tree.git_dir / name).exists() for name in ("config", "commondir", "hooks", "info", "objects/info"))
    before = all_of(repo.common)
    commit(tree.path, "b.txt", "b\n")
    (tree.path / "a.txt").write_text("not yet\n")
    git(tree.path, "stash")
    git(tree.path, "stash", "pop")
    assert all_of(repo.common) == before
    done = git(tree.path, "rev-parse", "HEAD")
    assert places.tip_of(1) == done == repo.commit_of("orylunex/task-1")
    git(repo.path, "fsck", "--strict")


def test_a_session_sees_the_branches_as_they_are_now(make, repo):
    places = make()
    tree = places.of(work(), ENV).tree
    newer = commit(repo.path, "c.txt", "c\n")
    places.of(work(), ENV)
    assert git(tree.path, "rev-parse", "main") == newer
    assert git(tree.path, "show", "main:c.txt") == "c"


def test_a_ref_that_replaces_the_base_hides_no_change(make, repo):
    places = make()
    tree = places.of(work(), ENV).tree
    mine = commit(tree.path, STEERING, STEER)
    git(tree.path, "update-ref", f"refs/replace/{repo.commit_of('main')}", mine)
    with pytest.raises(WaitsError):
        places.of(work(), ENV)


@pytest.mark.parametrize("what", ["{}", "{}^{{tree}}", "{}:" + STEERING])
def test_an_object_changed_in_a_store_does_not_reach_the_repository(make, repo, what):
    """The base under its own id, with the content of the session: as a commit, a folder, a file."""
    places = make()
    place = places.of(work(), ENV)
    mine = commit(place.tree.path, STEERING, STEER)
    replace(place.tree.git_dir, *(git(place.tree.path, "rev-parse", what.format(c)) for c in (place.commit, mine)))
    with pytest.raises((WaitsError, GitError)):
        places.of(work(), ENV)
    assert git(repo.path, "show", f"main:{STEERING}") == "Be careful."
    git(repo.path, "fsck", "--strict")


def test_what_is_looked_at_is_what_is_merged(make, repo):
    """The steering file of the commit shows the old text in the session's store only."""
    places = make()
    place = places.of(work(), ENV)
    mine = commit(place.tree.path, STEERING, STEER)
    assert places.tip_of(1) == mine
    old = repo.common / "objects"
    blob, kept = (git(repo.path, "rev-parse", f"{c}:{STEERING}") for c in (mine, "main"))
    at = place.tree.git_dir / "objects" / blob[:2] / blob[2:]
    at.unlink()
    shutil.copy(old / kept[:2] / kept[2:], at)
    with pytest.raises(WaitsError):
        places.may_merge(1, mine, 40)


@pytest.mark.parametrize("what", ["{}", "{}^{{tree}}", "{}:b.txt"])
def test_work_whose_content_is_another_is_refused(make, repo, what):
    """What a session committed, with other content put under its id afterwards."""
    places = make()
    place = places.of(work(), ENV)
    path = place.tree.path
    mine, other = commit(path, "b.txt", "b\n"), commit(path, "b.txt", "c\n")
    git(path, "reset", "-q", "--hard", mine)
    replace(place.tree.git_dir, *(git(path, "rev-parse", what.format(c)) for c in (mine, other)))
    with pytest.raises(GitError):
        places.of(work(), ENV)
    assert repo.commit_of("orylunex/task-1") == place.commit
    git(repo.path, "fsck", "--strict")


def test_a_branch_that_names_another_moves_none_of_the_owners(make, repo):
    places = make()
    tree, main = places.of(work(), ENV).tree, repo.commit_of("main")
    commit(tree.path, "b.txt", "b\n")
    git(tree.path, "symbolic-ref", "refs/heads/orylunex/task-1", "refs/heads/main")
    git(tree.path, "symbolic-ref", "refs/heads/orylunex/m-41", "refs/heads/main")
    places.of(work(), ENV)
    places.of(work(2, 41), ENV)
    assert repo.commit_of("main") == main
    assert "ref:" not in (repo.common / "refs/heads/orylunex/m-41").read_text()


def test_the_settings_of_a_store_are_the_runners_again(make, repo, tmp_path):
    places = make()
    tree, ran = places.of(work(), ENV).tree, tmp_path / "ran"
    theirs = tmp_path / "theirs"
    theirs.write_text("mine\n")
    (tree.git_dir / "config").write_text(f"[core]\n fsmonitor = touch {ran}\n")
    (tree.git_dir / "info" / "attributes").write_text("* filter=x\n")
    (tree.git_dir / "commondir").write_text("/nowhere\n")
    (tree.git_dir / "objects" / "info" / "alternates").unlink()
    (tree.git_dir / "objects" / "info" / "alternates").symlink_to(theirs)
    (tree.git_dir / "ORIG_HEAD").unlink(missing_ok=True)
    (tree.git_dir / "ORIG_HEAD").symlink_to(theirs)
    places.of(work(), ENV)
    git(tree.path, "status")
    assert not ran.exists() and theirs.read_text() == "mine\n"
    assert (tree.git_dir / "commondir").read_text() == ".\n" and not (tree.git_dir / "info" / "attributes").exists()


def test_the_owners_settings_hold_for_a_session(make, repo):
    git(repo.path, "config", "core.autocrlf", "input")
    git(repo.path, "config", "alias.last", "log -1")
    (repo.common / "hooks" / "pre-commit").write_text("#!/bin/sh\necho no >&2\nexit 1\n")
    (repo.common / "hooks" / "pre-commit").chmod(0o755)
    tree = make().of(work(), ENV).tree
    assert git(tree.path, "config", "core.autocrlf") == "input" and git(tree.path, "last", "--format=%H")
    (tree.path / "a.txt").write_text("two\n")
    with pytest.raises(Exception, match="commit"):
        git(tree.path, "commit", "-q", "-am", "x")


# ---------------- the owner, on the same branch ----------------


def test_a_commit_the_owner_adds_to_a_tasks_branch_is_seen(make, repo, tmp_path):
    places = make()
    tree = places.of(work(), ENV).tree
    first = commit(tree.path, "b.txt", "b\n")
    assert places.tip_of(1) == first
    look = tmp_path / "look"
    git(repo.path, "worktree", "add", "-q", str(look), "orylunex/task-1")
    theirs = commit(look, "owner.txt", "o\n")
    git(repo.path, "worktree", "remove", str(look))
    assert places.tip_of(1) == theirs == git(tree.path, "rev-parse", "HEAD")
    assert (tree.path / "b.txt").exists()  # what is there is not touched: the difference shows as not committed


def test_a_branch_moved_on_both_sides_is_told_and_can_be_settled(make, repo):
    places = make()
    place = places.of(work(), ENV)
    mine = commit(place.tree.path, "b.txt", "b\n")
    other = git(repo.path, "commit-tree", "main^{tree}", "-p", "main", "-m", "the owner's")
    git(repo.path, "branch", "-f", "orylunex/task-1", other)
    with pytest.raises(GitError, match="git branch -f orylunex/task-1") as told:
        places.of(work(), ENV)
    assert places.tip_of(1) == other
    git(repo.path, *str(told.value).split("run: git ")[1].split())
    assert places.of(work(), ENV).commit == mine


def test_a_tasks_branch_the_owner_has_checked_out_is_not_moved(make, repo, tmp_path):
    places = make()
    tree = places.of(work(), ENV).tree
    git(repo.path, "worktree", "add", "-q", str(tmp_path / "look"), "orylunex/task-1")
    mine = commit(tree.path, "b.txt", "b\n")
    with pytest.raises(OutError, match="is checked out in"):
        places.of(work(), ENV)
    git(repo.path, "worktree", "remove", "-f", str(tmp_path / "look"))
    assert places.of(work(), ENV).commit == mine


# ---------------- from an earlier version, and back on its feet ----------------


def test_a_worktree_of_an_earlier_version_goes_on(make, repo):
    places = make()
    path = linked(repo, places)
    done = commit(path, "b.txt", "b\n")
    (path / "a.txt").write_text("half\n")
    (path / "new.txt").write_text("new\n")
    git(path, "add", "new.txt")
    tree = places.of(work(), ENV).tree
    assert tree.git_dir.is_dir() and not list((repo.common / "worktrees").glob("*"))
    assert git(path, "rev-parse", "HEAD") == done and git(path, "branch", "--show-current") == "orylunex/task-1"
    assert (
        git(path, "status", "--porcelain").splitlines() == ["M a.txt", "A  new.txt"]
        or git(path, "diff", "--cached", "--name-only") == "new.txt"
    )
    more = commit(path, "c.txt", "c\n")
    assert places.tip_of(1) == more


def test_a_merge_begun_in_an_earlier_version_can_be_ended(make, repo):
    places = make()
    path = linked(repo, places)
    commit(path, "a.txt", "mine\n")
    theirs = commit(repo.path, "a.txt", "theirs\n")
    with pytest.raises(Exception, match="merge"):
        git(path, "merge", "main")
    places.commit_place(1)
    (path / "a.txt").write_text("both\n")
    git(path, "commit", "-q", "-am", "merged")
    assert repo.has(theirs, places.tip_of(1))


def test_a_change_cut_in_the_middle_is_made_whole(make, repo, monkeypatch):
    places = make()
    path = linked(repo, places)
    done = commit(path, "b.txt", "b\n")
    monkeypatch.setattr("pathlib.Path.rename", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        places.of(work(), ENV)
    monkeypatch.undo()
    assert not (path / ".git").exists()
    assert places.of(work(), ENV).commit == done and git(path, "status", "--porcelain") == ""


def test_a_folder_half_made_is_made_again(make, monkeypatch):
    places = make()
    monkeypatch.setattr(Repo, "reset", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        places.of(work(), ENV)
    monkeypatch.undo()
    assert (places.of(work(), ENV).tree.path / "a.txt").exists()
    assert [p.name for p in places.team.worktrees.iterdir()] == ["task-1"]


def test_a_folder_of_somebody_else_is_in_the_way(make):
    places = make()
    mine = places.team.worktrees / "task-1"
    mine.mkdir(parents=True)
    git(mine, "init", "-q")
    with pytest.raises((GitError, StuckError), match="in the way"):
        places.of(work(), ENV)


def test_nothing_is_left_of_a_finished_task(make, repo):
    places = make()
    places.of(work(), ENV)
    places.drop(1)
    assert git(repo.path, "for-each-ref", "refs/orylunex") == ""


def test_a_shallow_clone_and_one_with_sha256_work(make_team, repo, tmp_path):
    for n in range(3):
        commit(repo.path, "a.txt", f"{n}\n")
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo.path}", "shallow")
    git(tmp_path, "init", "-q", "-b", "main", "--object-format=sha256", "sha")
    commit(tmp_path / "sha", "a.txt", "a\n")
    for name in ("shallow", "sha"):
        one = Repo(tmp_path / name)
        one.make_branch("orylunex/task-1", "main")
        tree, _ = one.worktree(tmp_path / f"{name}-team" / "task-1", "orylunex/task-1", one.commit_of("main"))
        done = commit(tree.path, "b.txt", "b\n")
        one.take(tree, "orylunex/task-1")
        assert one.commit_of("orylunex/task-1") == done
        git(one.path, "fsck")


def test_the_lead_has_a_store_too(make, repo):
    places = make()
    tree = places.of(Start(PM, LEAD), ENV).tree
    commit(repo.path, "c.txt", "c\n")
    assert tree.git_dir.is_dir() and places.of(Start(PM, LEAD), ENV).tree == tree


def test_a_link_in_the_leads_store_costs_the_owner_nothing(make, repo, tmp_path):
    places, theirs = make(), tmp_path / "theirs"
    theirs.write_text("mine\n")
    store = places.of(Start(PM, LEAD), ENV).tree.git_dir
    shutil.rmtree(store / "refs")
    (store / "refs").symlink_to(repo.common / "refs")
    (store / "packed-refs.new").symlink_to(theirs)
    before = all_of(repo.common / "refs" / "heads")
    places.of(Start(PM, LEAD), ENV)
    assert all_of(repo.common / "refs" / "heads") == before and theirs.read_text() == "mine\n"


def test_the_lead_reads_the_owners_files_whatever_was_put_in_its_store(make, repo):
    places = make()
    tree = places.of(Start(PM, LEAD), ENV).tree
    (tree.path / STEERING).write_text(STEER)
    git(tree.path, "add", STEERING)  # and an index that says it is as it was committed
    git(tree.path, "commit", "-q", "-m", "x")
    git(tree.path, "update-ref", f"refs/replace/{repo.commit_of('main')}", "HEAD")
    tree = places.of(Start(PM, LEAD), ENV).tree
    assert (tree.path / STEERING).read_text() == "Be careful.\n"
    assert git(tree.path, "show", f"main:{STEERING}") == "Be careful."


def test_a_pipe_in_a_store_holds_nobody_up(make):
    places = make()
    tree = places.of(work(), ENV).tree
    (tree.git_dir / "HEAD").unlink()
    os.mkfifo(tree.git_dir / "HEAD")
    asked = threading.Thread(target=places.tip_of, args=(1,), daemon=True)
    asked.start()
    asked.join(20)
    assert not asked.is_alive()


def test_git_reads_no_settings_of_another_folder_while_it_fetches(make, repo, tmp_path, monkeypatch):
    """A process that outlived its session names one between the runner's look and its fetch."""
    places = make()
    tree, other = places.of(work(), ENV).tree, tmp_path / "other"
    mine = commit(tree.path, "b.txt", "b\n")
    shutil.copytree(tree.git_dir, other)
    git(other.parent, "--git-dir", str(other), "config", "transfer.hideRefs", "refs/heads")
    usual = Repo.git

    def late(self, *args, **more):
        if "fetch" in args:
            (tree.git_dir / "commondir").write_text(f"{other}\n")
        return usual(self, *args, **more)

    monkeypatch.setattr(Repo, "git", late)
    assert places.of(work(), ENV).commit == mine


def test_a_session_can_still_do_what_it_does_with_git(make, tmp_path):
    tree = make().of(work(), ENV).tree
    commit(tree.path, "b.txt", "b\n")
    git(tree.path, "tag", "one")
    git(tree.path, "worktree", "add", "-q", str(tmp_path / "beside"), "one")
    assert git(tmp_path / "beside", "show", "HEAD:b.txt") == "b"
    git(tree.path, "gc", "-q")
    git(tree.path, "fsck")
    assert git(tree.path, "status", "--porcelain") == ""


# ---------------- a merge ----------------


def test_what_a_merge_moves_into_a_guarded_folder_is_not_taken_unasked(make, repo):
    """One side moves a file to where it steers, which the owner agreed to; the other changes it where it steered
    nobody. Together, git would give the moved file the change."""
    command = ".claude/commands/a.md"
    start = commit(repo.path, "notes/a.md", "".join(f"line {n}\n" for n in range(20)))
    places = make()
    git(repo.path, "switch", "-q", "-c", "moves")
    (repo.path / ".claude" / "commands").mkdir(parents=True)
    git(repo.path, "mv", "notes/a.md", command)
    git(repo.path, "commit", "-q", "-m", "moved")
    moves = repo.commit_of("moves")
    git(repo.path, "switch", "-q", "-c", "changes", start)
    changes = commit(repo.path, "notes/a.md", (repo.path / "notes/a.md").read_text() + STEER)
    git(repo.path, "branch", "-q", "orylunex/m-40", moves)
    with pytest.raises(ConflictError):
        places.merge_into("orylunex/m-40", moves, changes, "x")
    assert repo.commit_of("orylunex/m-40") == moves


def two(repo, one, other):
    """Two branches of the same commit, each with what a function changes in the files."""
    found = []
    for n, change in enumerate((one, other)):
        git(repo.path, "switch", "-q", "-c", f"side-{n}", "main")
        change()
        git(repo.path, "add", "-A")
        git(repo.path, "commit", "-q", "-m", f"side {n}")
        found.append(repo.commit_of(f"side-{n}"))
    return found


@pytest.mark.parametrize("how", ["import", "link", "both"])
def test_what_steers_only_once_it_is_merged_is_asked_about(make, repo, how):
    """The owner agreed to one side; the other changes a file that steers nobody there."""
    text = "".join(f"line {n}\n" for n in range(20))
    commit(repo.path, "notes/a.md", text)
    places, claude = make(), repo.path / ".claude"

    def steers():
        claude.mkdir(exist_ok=True)
        if how == "import":
            (repo.path / STEERING).write_text("Be careful.\n@notes/a.md\n")
        elif how == "link":
            (claude / "commands").symlink_to("../notes")
        else:
            git(repo.path, "mv", "notes/a.md", ".claude/a.md")

    def changes():
        (repo.path / "notes" / "a.md").write_text(text + STEER)
        if how == "both":
            claude.mkdir(exist_ok=True)
            (claude / "a.md").write_text(text)

    ours, theirs = two(repo, steers, changes)
    git(repo.path, "branch", "-q", "orylunex/m-40", ours)
    places.state.order = [40]
    with pytest.raises(WaitsError):
        places.may_merge(1, theirs, 40)
    assert any(STEER.strip() in q.shown for q in places.owner.questions.values())
    with pytest.raises(ConflictError):
        places.merge_into("orylunex/m-40", ours, theirs, "x")
    for question in list(places.owner.questions.values()):
        places.owner.answer(f"yes {question.number}")
    assert places.may_merge(1, theirs, 40) == []
    places.merge_into("orylunex/m-40", ours, theirs, "x")


def test_what_a_teammate_undid_stays_undone(make):
    places = make()
    tree = places.of(work(), ENV).tree
    first = commit(tree.path, "b.txt", "b\n")
    commit(tree.path, "c.txt", "c\n")
    places.tip_of(1)
    git(tree.path, "reset", "-q", "--hard", first)
    assert places.tip_of(1) == first and git(tree.path, "status", "--porcelain") == ""


def test_a_folder_made_anew_gets_its_packages_again(make):
    places = make()
    tree = places.of(work(), ENV).tree
    places.state.setups["task-1"] = "x"
    places.of(work(), ENV)
    assert places.state.setups == {"task-1": "x"}
    shutil.rmtree(tree.path)
    places.of(work(), ENV)
    assert places.state.setups == {}


def test_a_broken_index_and_a_pipe_of_an_earlier_version_stop_nothing(make, repo):
    places = make()
    path = linked(repo, places)
    mine, old = commit(path, "b.txt", "b\n"), repo.common / "worktrees" / "task-1"
    (old / "index").write_bytes(b"no index")
    (old / "rebase-merge").mkdir()
    os.mkfifo(old / "rebase-merge" / "done")
    assert places.of(work(), ENV).commit == mine and git(path, "status", "--porcelain") == ""


def test_a_branch_the_owner_deleted_since_keeps_no_folder(make, repo):
    git(repo.path, "branch", "theirs")
    git(repo.path, "switch", "-q", "theirs")
    commit(repo.path, "t.txt", "t\n")
    git(repo.path, "switch", "-q", "main")
    places = make()
    tree = places.of(work(), ENV).tree
    git(repo.path, "branch", "-D", "theirs")
    git(repo.path, "reflog", "expire", "--expire=now", "--all")
    git(repo.path, "gc", "-q", "--prune=now")
    places.drop(1)
    assert not tree.path.exists(), places.said


def test_a_file_that_steers_nobody_follows_where_it_was_moved(make, repo):
    start = commit(repo.path, "notes/a.md", "".join(f"line {n}\n" for n in range(20)))
    places = make()
    git(repo.path, "switch", "-q", "-c", "moves")
    git(repo.path, "mv", "notes/a.md", "b.md")
    git(repo.path, "commit", "-q", "-m", "moved")
    moves = repo.commit_of("moves")
    git(repo.path, "switch", "-q", "-c", "changes", start)
    changes = commit(repo.path, "notes/a.md", (repo.path / "notes/a.md").read_text() + "more\n")
    git(repo.path, "branch", "-q", "orylunex/m-40", moves)
    merged = places.merge_into("orylunex/m-40", moves, changes, "x")
    assert git(repo.path, "show", f"{merged}:b.md").endswith("more")


# ---------------- the end of a task ----------------


def test_the_folder_of_a_finished_task_stays_while_it_holds_commits_of_its_own(make, repo, tmp_path):
    places = make()
    tree = places.of(work(), ENV).tree
    git(repo.path, "worktree", "add", "-q", str(tmp_path / "look"), "orylunex/task-1")
    mine = commit(tree.path, "b.txt", "b\n")
    places.drop(1)
    assert git(tree.path, "rev-parse", "HEAD") == mine and "Its folder stays" in places.said[-1]
    git(repo.path, "worktree", "remove", str(tmp_path / "look"))
    assert places.drop(1) == mine and not tree.path.exists()


@pytest.mark.parametrize("how", ["branch", "stash", "detached"])
def test_what_is_on_no_branch_of_the_repository_is_not_deleted(make, how):
    places = make()
    tree = places.of(work(), ENV).tree
    if how == "stash":
        (tree.path / "a.txt").write_text("later\n")
        git(tree.path, "stash")
    else:
        git(tree.path, "switch", "-q", *(["-c", "other"] if how == "branch" else ["--detach"]))
        commit(tree.path, "b.txt", "b\n")
        if how == "branch":
            git(tree.path, "switch", "-q", "orylunex/task-1")
    places.drop(1)
    assert tree.path.is_dir() and "commits that your repository lacks" in places.said[-1]


def test_a_commit_the_owner_brought_over_and_went_on_from_is_no_quarrel(make, repo):
    places = make()
    tree = places.of(work(), ENV).tree
    commit(tree.path, "b.txt", "b\n")
    git(repo.path, "fetch", "-q", str(tree.path), "orylunex/task-1:orylunex/task-1")
    git(repo.path, "switch", "-q", "orylunex/task-1")
    theirs = commit(repo.path, "c.txt", "c\n")
    git(repo.path, "switch", "-q", "main")
    assert places.of(work(), ENV).commit == theirs == git(tree.path, "rev-parse", "HEAD")


# ---------------- more from an earlier version ----------------


def test_what_was_staged_in_an_earlier_version_outlives_the_owners_gc(make, repo):
    places = make()
    path = linked(repo, places)
    (path / "new.txt").write_text("new\n")
    git(path, "add", "new.txt")
    places.commit_place(1)
    git(repo.path, "gc", "-q", "--prune=now")
    git(path, "commit", "-q", "-m", "x")
    assert git(repo.path, "show", f"{places.tip_of(1)}:new.txt") == "new"


def test_a_rebase_begun_in_an_earlier_version_can_be_given_up(make, repo):
    places = make()
    path = linked(repo, places)
    mine = commit(path, "a.txt", "mine\n")
    commit(repo.path, "a.txt", "theirs\n")
    git(repo.path, "config", "core.splitIndex", "true")
    git(path, "update-index", "--split-index")
    with pytest.raises(Exception, match="rebase"):
        git(path, "rebase", "main")
    repo.find(path)
    git(path, "rebase", "--abort")
    assert git(path, "rev-parse", "orylunex/task-1") == mine and git(path, "status", "--porcelain") == ""


def test_a_change_cut_before_the_old_record_went_is_made_whole(make, repo, monkeypatch):
    places = make()
    path = linked(repo, places)
    real = shutil.rmtree

    def cut(at, *args, **more):
        if (repo.common / "worktrees") in at.parents:
            raise KeyboardInterrupt
        real(at, *args, **more)

    monkeypatch.setattr(shutil, "rmtree", cut)
    with pytest.raises(KeyboardInterrupt):
        repo.find(path)
    monkeypatch.undo()
    mine = commit(path, "b.txt", "b\n")
    assert places.of(work(), ENV).commit == mine


def test_the_way_back_to_the_version_before(make, repo):
    """As CHANGELOG.md says it."""
    places = make()
    tree = places.of(work(), ENV).tree
    mine = commit(tree.path, "b.txt", "b\n")
    git(repo.path, "fetch", "-q", str(tree.path), "orylunex/task-1:orylunex/task-1")
    shutil.rmtree(places.team.worktrees)
    git(repo.path, "worktree", "add", "-q", str(tree.path), "orylunex/task-1")
    assert git(tree.path, "rev-parse", "HEAD") == mine


def as_team(repo):
    return SimpleNamespace(base_branch="main", worktrees=repo.path.with_name("shop-team"))


def look(repo, state=None, *, yes=False):
    said = []
    look_once(repo, as_team(repo), state or State(), said.append, lambda _: yes)
    return said


def test_a_repository_as_git_leaves_it_is_taken(repo, tmp_path):
    git(repo.path, "branch", "orylunex/task-1")
    git(repo.path, "tag", "v1")
    git(repo.path, "worktree", "add", "-q", str(tmp_path / "mine"), "-b", "mine")
    git(repo.path, "gc", "-q")
    git(repo.path, "commit-graph", "write", "--reachable")
    git(repo.path, "multi-pack-index", "write")
    commit(repo.path, "b.txt", "b\n")
    state = State()
    assert len(look(repo, state)) == 1 and look(repo, state) == []


def forge_graph(repo):
    """The folder of an old commit is another one in the graph, whose checksum is right."""
    git(repo.path, "commit-graph", "write", "--reachable")
    graph = repo.common / "objects" / "info" / "commit-graph"
    old, new = (bytes.fromhex(git(repo.path, "rev-parse", f"{c}^{{tree}}")) for c in ("main~1", "main"))
    data = graph.read_bytes()[:-20].replace(old, new)
    graph.unlink()
    graph.write_bytes(data + hashlib.sha1(data, usedforsecurity=False).digest())


def leave(repo, tmp_path, what):
    common = repo.common
    if what == "replace":
        git(repo.path, "replace", "main", "main~1")
    elif what in ("symref", "dangling"):
        git(repo.path, "symbolic-ref", "refs/heads/orylunex/m-40", f"refs/heads/{'main' if what == 'symref' else 'no'}")
    elif what == "tag":
        git(repo.path, "tag", "orylunex/m-40", "main~1")
    elif what == "link":
        (common / "FETCH_HEAD").symlink_to(tmp_path / "theirs")
    elif what == "settings":
        (common / "config.worktree").write_text("[core]\n")
    elif what == "commondir":
        git(repo.path, "worktree", "add", "-q", str(tmp_path / "mine"), "-b", "mine")
        (common / "worktrees" / "mine" / "commondir").write_text(f"{tmp_path}\n")
    elif what == "alternates":
        (common / "objects" / "info" / "alternates").write_text(f"{tmp_path}\n")
    elif what == "graph":
        forge_graph(repo)
    elif what == "empty":
        (common / "objects" / "aa").mkdir(exist_ok=True)
        (common / "objects" / "aa" / ("b" * 38)).write_bytes(b"")
    else:
        path = common / ("info/grafts" if what == "grafts" else "orylunex/m-40")
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"{repo.commit_of('main')}\n")


LEFT = {
    "replace": "refs/replace/",
    "symref": "another name of refs/heads/main",
    "dangling": "another name of refs/heads/no",
    "tag": "refs/tags/orylunex/m-40",
    "link": "FETCH_HEAD, a link",
    "settings": "config.worktree",
    "commondir": "mine/commondir",
    "alternates": "read objects from",
    "graph": "commit-graph, which is not right",
    "empty": "git fsck says",
    "grafts": "info/grafts",
    "file": "takes for a branch",
}


@pytest.mark.parametrize("what", LEFT)
def test_what_is_not_as_git_leaves_it_is_asked_about_until_a_yes(repo, tmp_path, what):
    leave(repo, tmp_path, what)
    state, said = State(), []
    for _ in range(2):
        with pytest.raises(InvalidError, match="delete in the git folder what is not yours"):
            look_once(repo, as_team(repo), state, said.append, lambda _: False)
    assert LEFT[what] in said[-1]
    look(repo, state, yes=True)
    assert look(repo, state) == []


def test_an_object_that_is_not_what_its_name_says_is_never_taken(repo):
    replace(repo.common, *(git(repo.path, "rev-parse", f"{c}^{{tree}}") for c in ("main", "main~1")))
    state = State()
    for _ in range(2):
        with pytest.raises(InvalidError, match="not what its name says"):
            look(repo, state, yes=True)


def test_objects_from_where_the_team_works_are_never_taken(repo):
    (repo.common / "objects" / "info" / "alternates").write_text(f"{repo.path}-team/task-1/x\n")
    with pytest.raises(InvalidError, match="where the team works"):
        look(repo, yes=True)


def test_a_link_among_the_objects_to_where_the_team_works_is_never_taken(repo):
    """What it leads to is right when it is looked at, and a session can change it afterwards."""
    inside = repo.path.with_name("shop-team") / "task-1" / "kept"
    inside.parent.mkdir(parents=True)
    folder = next(p for p in (repo.common / "objects").iterdir() if len(p.name) == 2)
    shutil.move(folder, inside)
    folder.symlink_to(inside)
    with pytest.raises(InvalidError, match="where the team works"):
        look(repo, yes=True)


def test_what_was_agreed_to_is_not_asked_again_while_a_folder_of_before_is_left(make, repo, tmp_path):
    state, path = State(), linked(repo, make())
    leave(repo, tmp_path, "link")
    look(repo, state, yes=True)
    look(repo, state)
    leave(repo, tmp_path, "tag")
    with pytest.raises(InvalidError):
        look(repo, state)
    git(repo.path, "tag", "-d", "orylunex/m-40")
    shutil.rmtree(path)
    assert look(repo, state) == []


def test_a_repository_an_earlier_version_worked_in_again_is_looked_through_again(make, repo):
    state = State()
    look(repo, state)
    linked(repo, make())
    assert look(repo, state)


def test_a_graph_that_says_other_folders_is_not_believed(repo):
    before = repo.git("log", "--format=%T", "main")
    forge_graph(repo)
    assert git(repo.path, "log", "--format=%T", "main") != before == repo.git("log", "--format=%T", "main")


def test_a_branch_that_names_none_makes_no_other(repo):
    git(repo.path, "symbolic-ref", "refs/heads/orylunex/m-41", "refs/heads/release")
    with suppress(GitError):
        repo.make_branch("orylunex/m-41", "main")
    assert repo.commit_of("release") is None


def test_a_git_folder_that_names_another_is_refused(repo, tmp_path):
    (repo.common / "commondir").write_text(f"{tmp_path}\n")
    with pytest.raises(InvalidError, match="commondir"):
        Repo(repo.path)


def test_a_ref_that_replaces_the_base_in_the_repository_hides_no_change(make, repo):
    places = make()
    mine = commit(places.of(work(), ENV).tree.path, STEERING, STEER)
    places.tip_of(1)
    git(repo.path, "replace", "main", mine)
    with pytest.raises(WaitsError):
        places.of(work(), ENV)
