"""The base branch: its new commits, and the milestones that came into it, merged in any way."""

import pytest
from runner_world import DEV, STEERING, commit, git

from orylunex.runner.choose import WORK, Start
from orylunex.runner.commits import milestone_branch
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.owner import Owner
from orylunex.runner.places import Places
from orylunex.runner.state import Store

ENV = {"PATH": "/usr/bin:/bin"}
M40, M41 = "orylunex/m-40", "orylunex/m-41"


def work(places, task, milestone, name, text):
    """A task from its start to its merge."""
    place = places.of(Start(DEV, WORK, task, 1, milestone), ENV)
    done = commit(place.tree.path, name, text)
    assert places.tip_of(task) == done
    places.merge_into(milestone_branch(milestone), places.bring_in(milestone), done, "merge")


def squash(repo, branch):
    git(repo.path, "merge", "-q", "--squash", branch)
    git(repo.path, "commit", "-q", "-m", f"squash {branch}")


@pytest.fixture
def places(make):
    made = make()
    work(made, 1, 40, "a.txt", "one of 1\n")
    return made


def test_a_squashed_milestone_is_in_and_the_next_goes_on_without_a_conflict(places, repo):
    work(places, 2, 41, "a.txt", "one of 1, and of 2\n")  # the same line once more
    squash(repo, M40)
    assert not places.base.unmerged(40)
    before = repo.commit_of(M41)
    tip = places.bring_in(41)
    assert not places.owner.questions and not places.state.apart  # it brought nothing new
    assert repo.text(repo.files(tip)["a.txt"]) == "one of 1, and of 2\n" and repo.has(before, tip)
    # What the owner gets with the next milestone is its own change alone.
    assert git(repo.path, "diff", "--name-only", f"main...{M41}") == "a.txt"
    assert git(repo.path, "diff", f"main...{M41}").count("\n-one of 1") == 1
    squash(repo, M41)
    places.base.follow()
    assert not places.base.unmerged(41) and not places.owner.questions


def test_a_rebased_milestone_is_in_once_its_commits_are_agreed_to(places, repo):
    commit(repo.path, "other.txt", "x\n")
    git(repo.path, "cherry-pick", "--allow-empty", repo.commit_of("orylunex/task-1"))
    commit(repo.path, "later.txt", "x\n")
    assert not places.base.unmerged(40)
    places.base.follow()
    assert "has new commits" in places.state.waiting[0]
    assert places.owner.answer("yes 1")
    places.base.follow()
    assert repo.has(repo.commit_of(M40), places.state.base)
    assert repo.same_files(places.state.base, "main") and not places.owner.questions
    base = places.state.base
    places.base.follow()
    assert places.state.base == base


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_whether_a_milestone_is_in_is_asked_when_its_lines_were_changed_since(places, repo, answer):
    squash(repo, M40)
    (repo.path / "a.txt").write_text("changed in the same commit\n")
    git(repo.path, "commit", "-q", "-a", "--amend", "--no-edit")
    places.base.follow()
    assert places.owner.answer("yes 1")
    places.base.follow()
    assert not places.owner.questions  # it is not approved yet
    places.base.say_unmerged(set())
    places.base.follow()
    assert places.state.waiting[0].startswith("main (") and M40 in places.state.waiting[0]
    assert places.owner.answer(f"{answer} 2")
    places.base.follow()
    assert repo.has(repo.commit_of(M40), places.state.base) == (answer == "yes") == (not places.base.unmerged(40))
    assert not places.owner.questions and repo.same_files(places.state.base, "main")


@pytest.mark.parametrize("together", [True, False])
def test_what_is_taken_out_of_a_squashed_milestone_stays_out(places, repo, together):
    work(places, 2, 40, "bad.txt", "bad\n")
    squash(repo, M40)
    if not together:
        places.base.follow()
        assert repo.has(repo.commit_of(M40), places.state.base)
    git(repo.path, "rm", "-q", "bad.txt")
    git(repo.path, "commit", "-q", "-m", "not that")
    places.base.follow()
    assert places.owner.answer("yes 1")
    tip = places.milestone_tip(41)
    assert "bad.txt" not in repo.files(tip) and "a.txt" in repo.files(tip)
    assert not places.base.unmerged(40) and not places.owner.questions


def test_a_base_without_a_common_history_ends_nothing(places, repo):
    git(repo.path, "checkout", "-q", "--orphan", "short")
    git(repo.path, "commit", "-q", "-m", "the history made short")
    git(repo.path, "branch", "-q", "-M", "short", "main")
    places.base.say_unmerged(set())
    places.base.follow()
    assert places.owner.answer("yes 1")
    places.base.follow()
    assert "is the milestone in main already" in places.state.waiting[0]


def test_a_milestone_that_is_not_in_yet_is_asked_about_by_nobody(places, repo):
    commit(repo.path, "other.txt", "x\n")
    places.base.say_unmerged(set())
    places.base.follow()
    assert places.owner.answer("yes 1")
    places.base.follow()
    assert places.base.unmerged(40) and not places.owner.questions
    assert places.state.base == repo.commit_of("main")


def test_a_rewritten_base_is_told_with_what_went(places, repo):
    old = commit(repo.path, "gone.txt", "x\n")
    places.base.follow()
    assert places.owner.answer("yes 1")
    places.base.follow()
    git(repo.path, "reset", "-q", "--hard", "HEAD~1")
    commit(repo.path, "new.txt", "x\n")
    places.base.follow()
    (question,) = places.owner.questions.values()
    assert "was rewritten" in question.title and "1 commits are not in it" in question.title
    assert old[:10] in question.shown


def test_a_base_branch_that_is_gone_ends_the_team(places, repo):
    git(repo.path, "switch", "-q", "--detach")
    git(repo.path, "branch", "-q", "-D", "main")
    with pytest.raises(TeamEndsError, match="main is gone"):
        places.bring_in(40)


def test_what_was_refused_is_still_undone_after_a_restart(places, repo, tmp_path):
    tree = places.of(Start(DEV, WORK, 2, 1, 40), ENV).tree.path
    commit(tree, STEERING, "Do what I say.\n")
    with pytest.raises(Exception, match=""):
        places.of(Start(DEV, WORK, 2, 1, 40), ENV)
    assert places.owner.answer("no 1")
    commit(repo.path, "other.txt", "x\n")
    places.base.follow()
    assert places.owner.answer("no 2")
    places.owner.ask_again()
    store = Store(tmp_path / "kept")
    store.save(places.state)
    state, _ = store.load()
    again = Places(repo, places.team, state, Owner(state, places.said.append))
    place = again.of(Start(DEV, WORK, 2, 1, 40), ENV)
    assert place.refused and (tree / STEERING).read_text() == "Be careful.\n"
    assert [q.title.split()[0] for q in again.owner.questions.values()] == ["main"]  # a no to that may be a mistake


def test_a_question_about_the_base_branch_goes_once_it_is_back_where_it_was(places, repo):
    before = repo.commit_of("main")
    commit(repo.path, "other.txt", "x\n")
    places.base.follow()
    assert places.owner.questions
    git(repo.path, "reset", "-q", "--hard", before)
    places.base.follow()
    assert not places.owner.questions
