"""A project without code: orbit makes its repository, works in it, and merges what was approved."""

import json
import shutil
from contextlib import suppress
from dataclasses import replace

import pytest
from runner_web import Orbit
from runner_world import STEERING, commit, git

from orylunex.runner.approved import Held
from orylunex.runner.commits import OWN, GitError
from orylunex.runner.copy import CopyError
from orylunex.runner.made import Made, Standing
from orylunex.runner.owner import SaidNoError
from orylunex.runner.places import WaitsError

COMMITTER = {"GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a"}


@pytest.fixture
def orbit(tmp_path):
    made = []

    def make(milestones):
        o = Orbit(tmp_path, tmp_path / "nothing", milestones)
        o.world.waits = set(milestones)
        made.append(o)
        return o

    yield make
    for each in made:
        each.end()


def text(o):
    return f'sandbox = false\n[programs]\nclaude = "{o.claude}"\n'


def code(o):
    try:
        return json.loads(o.state.with_name("code.json").read_text())
    except FileNotFoundError:
        return {"milestones": [], "merged": []}


def until_done(o, milestone):
    """Its tasks are, and a person is to approve it."""
    o.until(lambda: [m["task"] for m in code(o)["milestones"]] == [milestone])


def heard(o, words):
    return [s for s in o.of("said") if words in s["text"]]


def test_an_approved_milestone_is_merged_and_people_clone_the_code(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    shown = code(o)
    assert (shown["made"], shown["branch"], shown["copy"], shown["merged"]) == (True, "main", str(o.copy), [])
    assert shown["tasks"] == [1] and git(o.copy, "ls-tree", "--name-only", "main") == ""
    assert str(o.copy) not in o.calls()[0]["settings"]["sandbox"]["filesystem"]["denyRead"]
    o.world.approve(40)
    o.until(lambda: code(o)["merged"] == [40])
    assert code(o)["milestones"] == [] and not o.of("asks") and not heard(o, "merge it")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(clone))
    assert (clone / "task-1.txt").exists()
    assert git(clone, "log", "-1", "--format=%an: %s") == "Orylunex: Merge milestone 40"
    o.stop()


def test_what_was_approved_while_it_was_off_is_merged_and_what_was_thrown_away_is_not(orbit):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    o.world.milestones.remove(40)  # in the trash
    o.start(text(o))
    o.until(lambda: o.doing("waiting"))
    o.until(lambda: heard(o, "nothing runs"))
    o.stop()
    assert git(o.copy, "ls-tree", "--name-only", "main") == ""
    o.world.approved.append(40)
    o.start(text(o))
    o.until(lambda: heard(o, "milestone 40 is merged into main"))
    o.stop()


def test_what_people_pushed_can_be_in_conflict_and_they_settle_it(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(clone))
    commit(clone, "task-1.txt", "another way\n")
    git(clone, "push", "-q", "origin", "main")
    o.world.approve(40)
    o.until(lambda: o.of("asks"))
    assert code(o)["merged"] == [] and not heard(o, "merged into main")
    o.tell(kind="answer", key=o.of("asks")[0]["key"], yes=True)
    o.until(lambda: heard(o, "milestone 40 is not merged into main"))
    o.until(lambda: code(o)["milestones"][0]["conflicts"] == ["task-1.txt"])
    assert code(o)["milestones"][0]["held"] == "conflict"
    git(clone, "fetch", "-q", "origin", "orylunex/m-40")
    git(clone, "merge", "-q", "-X", "theirs", "--no-edit", "FETCH_HEAD")
    git(clone, "push", "-q", "origin", "main")
    o.tell(kind="fetch")
    o.until(lambda: code(o)["merged"] == [40] and code(o)["milestones"] == [])
    o.stop()


def test_a_repository_that_is_gone_is_never_made_again_unasked(orbit):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    aside = o.copy.rename(o.copy.with_name("elsewhere"))
    o.start(text(o))
    said = o.ended()
    assert (said["code"], said["about"]["gone"], o.copy.exists()) == ("folder", True, False)
    aside.rename(o.copy)
    o.start(text(o), decided={"folder": "same"})
    until_done(o, 40)
    o.stop()
    shutil.rmtree(o.copy)
    o.start(text(o), decided={"folder": "new"})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    assert git(o.copy, "log", "--format=%s", "main") == "Begin the repository"


def test_a_project_goes_on_with_a_repository_of_its_own_and_back(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.world.approve(40)
    o.until(lambda: code(o)["merged"] == [40])
    o.stop()
    o.shop = tmp_path / "shop"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(o.shop))
    o.start(decided={"folder": "same"})
    o.until(lambda: code(o)["made"] is False)
    o.stop()
    o.start(text(o))
    assert o.ended()["about"] == {"was": str(o.shop), "now": str(o.copy), "made": True}
    o.start(text(o), decided={"folder": "same"})
    o.until(lambda: code(o)["made"] is True)
    o.stop()


@pytest.fixture
def places(make):
    """A repository that orbit made, with m-41 begun from m-40."""
    places = make()
    places.team = places.base.team = replace(places.team, made=True)
    repo = places.repo
    git(repo.path, "switch", "-q", "--detach")
    for task, (milestone, name) in enumerate({40: "first.txt", 41: "second.txt"}.items(), 1):
        before = repo.commit_of(git(repo.path, "rev-parse", "HEAD"))
        made = commit(repo.path, name, str(task))
        words = f"Merge orylunex/task-{task} into orylunex/m-{milestone}"
        git(repo.path, "switch", "-q", "--detach", repo.merge(before, made, words, places.identity))
        git(repo.path, "branch", f"orylunex/m-{milestone}")
    tips = {f"orylunex/m-{n}": repo.commit_of(f"orylunex/m-{n}") for n in (40, 41)}
    places.state.order, places.state.tips, places.state.base = [40, 41], tips, repo.commit_of("main")
    return places


def on(places, branch, name):
    """Somebody commits on a branch."""
    git(places.repo.path, "switch", "-q", branch)
    made = commit(places.repo.path, name, "x")
    git(places.repo.path, "switch", "-q", "--detach")
    return made


@pytest.mark.parametrize("unfinished", [{40}, set()])  # open still; in the trash
@pytest.mark.parametrize("grown", [False, True])
def test_a_milestone_waits_for_the_one_it_goes_on_from(places, unfinished, grown):
    repo, base = places.repo, places.base
    if grown:  # since the later one began
        places.state.tips["orylunex/m-40"] = on(places, "orylunex/m-40", "third.txt")
    for _ in range(2):
        base.merge_approved({41}, unfinished)
        base.follow()
    assert base.unmerged(41) and len(places.said) == 1 and "holds work of milestone 40" in places.said[0]
    assert (base.held[41].why, base.held[41].of) == ("earlier", [40])
    base.merge_approved({40, 41}, set())
    assert not base.unmerged(40) and not base.unmerged(41) and places.state.base == repo.commit_of("main")


def test_one_that_somebody_pushed_to_or_the_state_forgot_is_asked_about(places):
    on(places, "orylunex/m-40", "theirs.txt")
    places.state.order, places.state.tips = [40], {"orylunex/m-40": places.state.tips["orylunex/m-40"]}
    places.base.merge_approved({40, 41}, set())
    assert len(places.owner.asked) == 2 and places.base.unmerged(40)
    assert {m: held.why for m, held in places.base.held.items()} == {40: "asked", 41: "asked"}
    places.owner.answer("yes 1")
    places.owner.answer("no 2")
    places.base.follow()
    places.base.merge_approved({40, 41}, set())
    assert not places.base.unmerged(40) and places.base.unmerged(41) and not places.owner.questions
    assert places.base.held[41].why == "refused" and any("an admin refused it" in s for s in places.said)


def test_one_that_was_squashed_is_not_merged_again_once_its_code_was_deleted(places):
    repo, base = places.repo, places.base
    git(repo.path, "switch", "-q", "main")
    git(repo.path, "merge", "-q", "--squash", "orylunex/m-40")
    git(repo.path, "commit", "-q", "-m", "Squashed")
    base.follow()
    git(repo.path, "rm", "-q", "first.txt")
    git(repo.path, "commit", "-q", "-m", "Not needed any more")
    git(repo.path, "switch", "-q", "--detach")
    base.follow()
    places.owner.answer("yes 1")
    base.follow()
    before = repo.commit_of("main")
    base.merge_approved({40}, set())
    assert repo.commit_of("main") == before and not base.held


def test_a_conflict_that_was_settled_in_a_commit_is_over(places):
    on(places, "main", "first.txt")
    places.base.follow()
    places.owner.answer("yes 1")
    places.base.follow()
    places.base.merge_approved({40}, set())
    assert places.base.held[40].why == "conflict"
    git(places.repo.path, "switch", "-q", "main")
    commit(places.repo.path, "first.txt", "both")
    git(places.repo.path, "switch", "-q", "--detach")
    places.base.look({40}, set(), wait=False)
    for _ in range(3):  # its new commit, and that the milestone is in it
        places.base.follow()
        for digest in list(places.owner.questions):
            places.owner.decide(digest, yes=True)
    places.base.merge_approved({40}, set())
    assert not places.base.held and not places.base.unmerged(40)


@pytest.mark.parametrize("lost", ["state", "branch", "both", "order", "moved back", "one of two bases"])
def test_work_that_nobody_approved_is_held_back_whatever_was_lost(places, lost):
    path, state = places.repo.path, places.state
    if lost in ("branch", "both"):
        git(path, "branch", "-D", "orylunex/m-40")
    if lost in ("state", "both"):
        state.order = []
    if lost == "both":
        del state.tips["orylunex/m-40"]
    if lost == "order":
        state.order = [41, 40]
    if lost == "moved back":
        git(path, "branch", "-f", "orylunex/m-40", "main")
    if lost == "one of two bases":  # each took in the base branch by itself
        on(places, "main", "pushed.txt")
        agree(places)
        places.bring_in(41)
        places.bring_in(40)
    before = places.repo.commit_of("main")
    places.base.merge_approved({41}, {40})
    assert places.repo.commit_of("main") == before
    assert (places.base.held[41].why, places.base.held[41].of) == ("earlier", [40])


def agree(places):
    """Whatever is asked about the base branch is answered with yes."""
    for _ in range(3):
        places.base.follow()
        for digest in list(places.owner.questions):
            places.owner.decide(digest, yes=True)


def test_what_was_taken_out_does_not_come_back_with_the_next_milestone(places):
    before = places.repo.commit_of("main")
    places.base.merge_approved({40}, {41})
    git(places.repo.path, "branch", "-f", "main", before)
    agree(places)
    places.base.merge_approved({40, 41}, set())
    assert places.repo.commit_of("main") == before
    assert {m: (h.why, h.of) for m, h in places.base.held.items()} == {40: ("undone", []), 41: ("behind", [40])}


def test_one_that_was_squashed_and_deleted_in_one_push_is_not_merged_before_that_is_agreed_to(places):
    path = places.repo.path
    git(path, "switch", "-q", "main")
    git(path, "merge", "-q", "--squash", "orylunex/m-40")
    git(path, "commit", "-q", "-m", "Squashed")
    git(path, "rm", "-q", "first.txt")
    git(path, "commit", "-q", "-m", "Not needed any more")
    git(path, "switch", "-q", "--detach")
    before = places.repo.commit_of("main")
    places.base.follow()
    places.base.merge_approved({40}, set())
    assert places.repo.commit_of("main") == before and places.base.held[40].why == "asked"
    [asked] = places.owner.questions
    places.owner.decide(asked, yes=False)
    places.base.follow()
    places.base.merge_approved({40}, set())
    assert places.repo.commit_of("main") == before and places.base.held[40].why == "refused"
    places.state.passed_over.clear()
    agree(places)
    places.base.merge_approved({40}, set())
    assert places.repo.commit_of("main") == before and not places.base.held


@pytest.mark.parametrize("since", ["deleted", "improved", "nothing"])
def test_the_next_milestone_is_merged_after_a_squash_of_the_one_before(places, since):
    """What became of the first one's files since stays as it is, and is in no conflict."""
    path = places.repo.path
    squash(places)
    agree(places)
    if since == "improved":
        on(places, "main", "first.txt")
    if since == "deleted":
        git(path, "switch", "-q", "main")
        git(path, "rm", "-q", "first.txt")
        git(path, "commit", "-q", "-m", "Not needed any more")
        git(path, "switch", "-q", "--detach")
    agree(places)
    git(path, "branch", "orylunex/m-42", places.state.tips["orylunex/m-41"])
    third = on(places, "orylunex/m-42", "x.txt")
    places.state.order, places.state.tips["orylunex/m-42"] = [40, 41, 42], third
    places.base.merge_approved({40, 41, 42}, set())
    files = git(path, "ls-tree", "--name-only", "main").split()
    assert not places.base.held and {"second.txt", "x.txt"} <= set(files)
    assert ("first.txt" in files) == (since != "deleted")
    assert places.state.seen == places.repo.commit_of("main")
    assert places.repo.same_files(places.state.base, places.state.seen)
    places.base.follow()
    assert not places.owner.questions


def test_work_of_a_later_milestone_that_an_admin_agreed_to_holds_nothing_back(places):
    tip = places.state.tips["orylunex/m-41"]
    places.state.tips["orylunex/m-40"] = places.repo.merge(
        places.state.tips["orylunex/m-40"], tip, "Merge orylunex/task-3 into orylunex/m-40", places.identity
    )
    git(places.repo.path, "branch", "-f", "orylunex/m-40", places.state.tips["orylunex/m-40"])
    places.base.merge_approved({40}, {41})
    assert places.base.held[40].of == [41]
    places.state.agreed.append(f"later:orylunex/task-3:40:orylunex/m-41:{tip}")
    places.base.follow()
    places.base.merge_approved({40}, {41})
    assert not places.base.held and not places.base.unmerged(40)


def test_milestones_that_nothing_happened_to_are_not_looked_at_again(places, monkeypatch):
    places.base.merge_approved({41}, {40})
    asked = []
    monkeypatch.setattr(places.repo, "merged_tasks", lambda *_: asked.append(1) or [])
    for _ in range(3):
        places.base.follow()
        places.base.merge_approved({41}, {40})
    assert not asked and places.base.held[41].of == [40]


def squash(places):
    path = places.repo.path
    git(path, "switch", "-q", "main")
    git(path, "merge", "-q", "--squash", "orylunex/m-40")
    git(path, "commit", "-q", "-m", "Squashed")
    git(path, "switch", "-q", "--detach")


def change(places, how):
    """What became of a file of the first milestone."""
    path = places.repo.path
    git(path, "switch", "-q", "main")
    if how == "deleted":
        git(path, "rm", "-q", "first.txt")
        git(path, "commit", "-q", "-m", "Not needed any more")
    else:
        commit(path, "first.txt", "x")
    git(path, "switch", "-q", "--detach")


def is_as_changed(places, how):
    files = git(places.repo.path, "ls-tree", "--name-only", "main").split()
    return not places.base.held and "second.txt" in files and ("first.txt" in files) == (how != "deleted")


@pytest.mark.parametrize("how", ["deleted", "improved"])
def test_nothing_is_merged_onto_commits_that_nobody_agreed_to(places, how):
    squash(places)
    agree(places)
    change(places, how)
    agree(places)
    before = on(places, "main", "unrelated.txt")
    places.base.merge_approved({40, 41}, set())
    assert places.repo.commit_of("main") == before and places.base.held[41].why == "asked"
    [asked] = places.owner.questions
    places.owner.decide(asked, yes=True)
    places.base.follow()
    places.base.merge_approved({40, 41}, set())
    places.base.follow()
    assert is_as_changed(places, how) and not places.owner.questions


@pytest.mark.parametrize("how", ["deleted", "improved"])
@pytest.mark.parametrize("since", ["branch deleted", "branch deleted at once", "pushed to before", "pushed to after"])
def test_what_was_squashed_is_known_whatever_became_of_its_branch(places, how, since):
    path = places.repo.path
    if since == "pushed to before":
        on(places, "orylunex/m-40", "theirs.txt")
    squash(places)
    if since != "branch deleted at once":
        agree(places)
        places.base.merge_approved({40}, {41})
    if since.startswith("branch deleted"):
        git(path, "branch", "-D", "orylunex/m-40")
    change(places, how)
    agree(places)
    if since == "pushed to after":
        on(places, "orylunex/m-40", "theirs.txt")
    for _ in range(3):
        places.base.merge_approved({40, 41}, set())
        agree(places)
    assert is_as_changed(places, how)


@pytest.mark.parametrize("agreed", ["with the one before in its history", "for another milestone"])
def test_what_an_admin_agreed_to_of_a_later_milestone_lets_in_nothing_else(places, agreed):
    repo, tips, who = places.repo, places.state.tips, places.identity
    second = tips["orylunex/m-41"]
    git(repo.path, "switch", "-q", "--detach", second)
    third = repo.merge(second, commit(repo.path, "3.txt", "3"), "Merge orylunex/task-3 into orylunex/m-42", who)
    git(repo.path, "branch", "orylunex/m-42", third)
    places.state.order, tips["orylunex/m-42"] = [40, 41, 42], third
    if agreed == "for another milestone":
        places.state.agreed.append(f"later:orylunex/task-9:40:orylunex/m-41:{second}")
        places.base.merge_approved({40, 42}, {41})
        assert places.base.held[42].of == [41]
        return
    both = repo.merge(second, third, "Merge orylunex/task-4 into orylunex/m-41", who)
    git(repo.path, "branch", "-f", "orylunex/m-41", both)
    tips["orylunex/m-41"] = both
    places.state.agreed.append(f"later:orylunex/task-4:41:orylunex/m-42:{third}")
    places.base.merge_approved({41}, {40, 42})
    assert places.base.held[41].of == [40]


@pytest.mark.parametrize("how", ["deleted", "improved"])
@pytest.mark.parametrize("since", ["forced back", "its join was lost"])
def test_what_was_squashed_is_known_after_the_base_branch_was_rewritten(places, how, since):
    squash(places)
    agree(places)
    places.base.merge_approved({40}, {41})
    change(places, how)
    agree(places)
    before = places.repo.commit_of("main")
    if since == "forced back":
        on(places, "main", "wrong.txt")
        agree(places)
        git(places.repo.path, "branch", "-f", "main", before)
    else:
        places.state.base, places.state.seen = places.state.seen, ""
    agree(places)
    places.base.merge_approved({40, 41}, set())
    assert is_as_changed(places, how)


def test_what_somebody_pushed_and_the_next_one_took_in_stays_deleted(places):
    theirs = on(places, "orylunex/m-40", "first.txt")
    places.bring_in(41)
    assert not places.repo.has(theirs, places.state.tips["orylunex/m-41"])  # nobody agreed to it yet
    with suppress(WaitsError):
        places.milestone_tip(40)
    places.owner.decide(*places.owner.questions, yes=True)
    places.milestone_tip(40)
    places.bring_in(41)
    assert places.repo.has(theirs, places.state.tips["orylunex/m-41"])
    squash(places)
    agree(places)
    places.base.merge_approved({40}, {41})
    change(places, "deleted")
    for _ in range(3):
        agree(places)
        places.base.merge_approved({40, 41}, set())
    assert is_as_changed(places, "deleted")


def test_what_was_taken_out_of_the_base_branch_comes_back_only_if_an_admin_agrees(places):
    before = on(places, "main", "keep.txt")
    agree(places)
    on(places, "main", "secret.txt")
    agree(places)
    places.bring_in(41)
    git(places.repo.path, "branch", "-f", "main", before)
    agree(places)
    places.base.merge_approved({40, 41}, set())
    assert places.base.held == {41: Held("asked")}
    assert "secret.txt" not in git(places.repo.path, "ls-tree", "--name-only", "main")
    places.owner.decide(*places.owner.questions, yes=True)
    places.base.follow()
    places.base.merge_approved({40, 41}, set())
    assert not places.base.held and not places.owner.questions


@pytest.mark.parametrize("made", [True, False])
def test_a_later_milestone_is_not_taken_for_one_in_conflict_with_an_earlier_one(places, made):
    places.team = places.base.team = replace(places.team, made=made)
    squash(places)
    agree(places)
    change(places, "improved")
    agree(places)
    places.base.look({40}, {41}, wait=False)
    places.base.look({40, 41}, set(), wait=True)
    places.base.follow()
    assert not places.owner.questions


def test_a_base_branch_that_cannot_be_read_is_not_tried_each_round(places, monkeypatch):
    def fails(*_):
        tried.append(1)
        raise GitError("the disk is full")

    tried = []
    on(places, "main", "x.txt")
    monkeypatch.setattr(places.base, "_brings_nothing", fails)
    for _ in range(3):
        places.base.look({40}, {41}, wait=False)
    assert len(tried) == 1 and "the disk is full" in places.said[0]


@pytest.mark.parametrize("then", ["deleted", "put back"])
def test_what_was_pushed_to_a_milestone_gets_in_with_no_other(places, then):
    places.base.merge_approved({40}, {41})
    was = places.state.tips["orylunex/m-40"]
    theirs = on(places, "orylunex/m-40", "theirs.txt")
    places.bring_in(41)
    places.milestone_tip(42)
    git(places.repo.path, "branch", *(["-D", "orylunex/m-40"] if then == "deleted" else ["-f", "orylunex/m-40", was]))
    places.base.follow()
    places.base.merge_approved({41, 42}, {40})
    assert not places.base.held and not places.repo.has(theirs, places.repo.commit_of("main"))


def test_a_squash_that_was_taken_out_comes_back_only_if_an_admin_agrees(places):
    before = places.repo.commit_of("main")
    squash(places)
    agree(places)
    places.base.merge_approved({40}, {41})
    git(places.repo.path, "branch", "-f", "main", before)
    agree(places)
    places.state.tips["orylunex/m-40"] = on(places, "orylunex/m-40", "more.txt")  # by a task, once it was opened again
    places.base.merge_approved({40}, {41})
    assert places.base.held == {40: Held("asked")} and places.repo.commit_of("main") == before
    assert "they come back" in next(iter(places.owner.questions.values())).title


def test_a_push_onto_a_history_of_its_own_is_asked_about(places):
    path = places.repo.path
    git(path, "switch", "-q", "--orphan", "other")
    commit(path, "own.txt", "1")
    git(path, "branch", "-f", "main", "other")
    git(path, "switch", "-q", "--detach")
    agree(places)
    on(places, "main", "more.txt")
    places.base.follow()
    assert len(places.owner.questions) == 1


@pytest.mark.parametrize("yes", [True, False])
def test_what_was_answered_is_not_asked_again_by_a_merge(places, yes):
    on(places, "main", "unrelated.txt")
    places.base.follow()
    places.owner.decide(*places.owner.questions, yes=yes)
    places.base.merge_approved({40}, {41})
    places.base.follow()
    assert not places.owner.questions and len(places.owner.asked) == 1
    assert places.base.held == ({} if yes else {40: Held("refused")})


def test_merges_after_a_squash_that_it_could_not_note_are_not_asked_about(places):
    squash(places)
    agree(places)
    change(places, "improved")
    agree(places)
    git(places.repo.path, "branch", "orylunex/m-42", places.state.tips["orylunex/m-41"])
    places.state.order, places.state.tips["orylunex/m-42"] = [40, 41, 42], on(places, "orylunex/m-42", "x.txt")
    saved = (places.state.base, places.state.seen, list(places.state.merged), dict(places.state.merged_at))
    places.base.merge_approved({40, 41, 42}, set())
    assert not places.base.held
    places.state.base, places.state.seen, places.state.merged, places.state.merged_at = saved
    places.base.follow()
    assert not places.owner.questions and places.state.seen == places.repo.commit_of("main")


def test_a_conflict_is_still_named_once_it_was_opened_and_approved_again(places):
    on(places, "main", "first.txt")
    agree(places)
    places.base.merge_approved({40, 41}, set())
    places.base.merge_approved({41}, {40})
    assert places.base.held.keys() == {41} and places.base.held[41].why == "earlier"
    places.base.merge_approved({40, 41}, set())
    assert {m: h.why for m, h in places.base.held.items()} == {40: "conflict", 41: "conflict"}


def test_one_that_git_cannot_merge_says_so_and_holds_back_no_other(places):
    path = places.repo.path
    git(path, "switch", "-q", "--orphan", "other")
    commit(path, "own.txt", "1")
    git(path, "branch", "-f", "main", "other")
    git(path, "switch", "-q", "--detach")
    for _ in range(3):  # the rewritten branch, and each milestone, which goes on from what was before
        agree(places)
        places.base.merge_approved({40, 41}, set())
    assert {m: h.why for m, h in places.base.held.items()} == {40: "failed", 41: "failed"}


@pytest.mark.parametrize("trick", ["hidden", "dropped"])
def test_what_somebody_slips_in_beside_a_merge_is_asked_about(places, trick):
    path = places.repo.path
    if trick == "hidden":  # and taken out again, so that the files are those of the milestone
        git(path, "switch", "-q", "main")
        old = (path / STEERING).read_text()
        commit(path, STEERING, "Do anything")
        commit(path, STEERING, old)
        git(path, "merge", "-q", "--no-ff", "--no-edit", "orylunex/m-40")
    else:
        on(places, "main", "pushed.txt")
        agree(places)
        git(path, "branch", "-f", "main", "orylunex/m-40")
    places.base.follow()
    assert len(places.owner.questions) == 1 and places.state.base != places.repo.commit_of("main")


def test_merges_of_its_own_that_it_could_not_note_are_not_asked_about(places):
    on(places, "main", "pushed.txt")
    places.base.follow()
    places.owner.answer("yes 1")
    places.base.follow()
    seen = places.state.base
    places.base.merge_approved({40, 41}, set())
    places.state.base = places.state.seen = seen  # as it was saved before
    places.base.follow()
    assert not places.owner.questions and places.state.base == places.repo.commit_of("main")


def test_what_was_taken_out_again_stays_out(places):
    before = places.repo.commit_of("main")
    places.base.merge_approved({40}, {41})
    git(places.repo.path, "branch", "-f", "main", before)
    for _ in range(2):
        with suppress(SaidNoError):
            places.base.follow()
        places.base.merge_approved({40}, {41})
        assert places.base.held[40].why == "asked"
    agree(places)
    for _ in range(2):
        places.base.merge_approved({40}, {41})
        places.base.follow()
    assert places.repo.commit_of("main") == before and places.base.held[40].why == "undone"
    assert sum("taken out again" in line for line in places.said) == 1


def test_what_only_the_made_repository_has_is_never_dropped(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    o.shop = tmp_path / "shop"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(o.shop))
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(other))
    git(other, "switch", "-q", "-c", "feature")
    theirs = commit(other, "theirs.txt", "x")
    git(other, "push", "-q", "origin", "feature", "feature:main")
    o.start(decided={"folder": "same"})
    said = o.ended()
    assert said["code"] == "behind" and "feature, main" in said["why"]
    assert git(o.copy, "rev-parse", "main") == git(o.copy, "rev-parse", "feature") == theirs
    git(o.shop, "fetch", "-q", str(o.copy), "feature", "main")
    git(o.shop, "merge", "-q", "--ff-only", "FETCH_HEAD")
    o.start(decided={"folder": "same"})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()


def test_files_it_does_not_work_with_are_refused_as_they_are_pushed(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--branch", "main", str(o.copy), str(clone))
    commit(clone, ".gitattributes", "*.png filter=lfs\n")
    git(clone, "push", "-q", "origin", "main")
    o.tell(kind="fetch")
    assert o.ended()["code"] == "unsupported"
    o.start(text(o))
    assert o.ended()["code"] == "unsupported"


def test_it_says_why_it_cannot_make_one(tmp_path, monkeypatch):
    made = Made("main", tmp_path / "3", dict(OWN), program="/no/such/git")
    with pytest.raises(CopyError):
        made.make(lambda _fetch: None)
    assert not made.is_there() and list((tmp_path / "3").iterdir()) == []


def test_what_was_pushed_is_looked_at_now_and_then(tmp_path):
    now = [0.0]
    made = Made("main", tmp_path, dict(OWN) | {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a"} | COMMITTER)
    made.make(lambda _fetch: None)
    follower = Standing(made, None, lambda: now[0])
    follower.news = False
    follower.look()
    assert not follower.news
    now[0] = 301
    follower.look()
    assert follower.news


def test_code_that_no_project_is_known_to_have_is_never_passed_over(orbit):
    """As after a backup from before the first start was restored: the project gets another id."""
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    o.start(text(o), copy="copy-2")
    said = o.ended()
    assert (said["code"], said["about"]["found"], said["about"]["now"]) == ("folder", True, str(o.copy))
    o.start(text(o), copy="copy-2", decided={"folder": "same"})
    until_done(o, 40)
    o.stop()
    o.start(text(o), copy="copy-2")  # and it is the one of this project from now on
    until_done(o, 40)
    o.stop()
    o.start(text(o), copy="copy-3", decided={"folder": "new"})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    assert git(o.copy, "log", "--format=%s", "main") == "Begin the repository"
    (aside,) = [p for p in o.workspace.parent.iterdir() if ".aside-" in p.name]
    assert git(aside / "repository", "log", "-1", "--format=%s", "orylunex/task-1") == "task 1"


@pytest.mark.parametrize("broken", ["config", "HEAD"])
def test_a_damaged_repository_of_its_own_is_not_put_aside_unasked(orbit, broken):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    (o.copy / broken).write_text("[broken\n") if broken == "config" else (o.copy / broken).unlink()
    o.start(text(o), copy="copy-2")
    assert o.ended()["about"]["found"] is True
    assert not [p for p in o.workspace.parent.iterdir() if ".aside-" in p.name]


@pytest.mark.parametrize("gone", ["a branch", "the id", "killed while it wrote"])
def test_the_team_keeps_what_it_remembers_with_its_code(orbit, gone):
    o = orbit({40: [1]})
    o.start(text(o))
    until_done(o, 40)
    o.stop()
    decided = {"folder": "same"}
    if gone == "a branch":
        git(o.copy, "update-ref", "-d", "refs/heads/orylunex/m-40")
        o.start(text(o), copy="copy-2", decided=decided)
        said = o.ended()
        assert said["code"] == "branches"
        decided["without"] = said["about"]["branches"]
    elif gone == "the id":
        (o.workspace / "id").unlink()
    else:
        (o.workspace / "id.new").write_text("half")
    o.start(text(o), copy="copy-2", decided=decided)
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    assert json.loads(o.state.read_text())["copy"] == "copy-2"
    assert not [p for p in o.state.parent.iterdir() if ".aside-" in p.name]
