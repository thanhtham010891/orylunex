"""A project without code: orbit makes its repository, works in it, and merges what was approved."""

import json
import shutil
from contextlib import suppress
from dataclasses import replace

import pytest
from runner_web import Orbit
from runner_world import commit, git

from orylunex.runner.commits import OWN
from orylunex.runner.copy import CopyError
from orylunex.runner.made import Made, Standing
from orylunex.runner.owner import SaidNoError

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
    o.until(lambda: heard(o, "milestone 40 is not merged into main"))
    o.until(lambda: code(o)["milestones"][0]["conflicts"] == ["task-1.txt"])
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
    commit(repo.path, "first.txt", "1")
    git(repo.path, "branch", "orylunex/m-40")
    commit(repo.path, "second.txt", "2")
    git(repo.path, "branch", "orylunex/m-41")
    git(repo.path, "reset", "-q", "--hard", "HEAD~2")
    git(repo.path, "switch", "-q", "--detach")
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
    base.merge_approved({40, 41}, set())
    assert not base.unmerged(40) and not base.unmerged(41) and places.state.base == repo.commit_of("main")


def test_one_that_somebody_pushed_to_or_the_state_forgot_is_asked_about(places):
    on(places, "orylunex/m-40", "theirs.txt")
    places.state.order, places.state.tips = [40], {"orylunex/m-40": places.state.tips["orylunex/m-40"]}
    places.base.merge_approved({40, 41}, set())
    assert len(places.owner.asked) == 2 and places.base.unmerged(40)
    places.owner.answer("yes 1")
    places.owner.answer("no 2")
    places.base.follow()
    places.base.merge_approved({40, 41}, set())
    assert not places.base.unmerged(40) and places.base.unmerged(41) and not places.owner.questions


def test_what_was_taken_out_again_stays_out(places):
    before = places.repo.commit_of("main")
    places.base.merge_approved({40}, {41})
    git(places.repo.path, "branch", "-f", "main", before)
    for _ in range(2):
        with suppress(SaidNoError):
            places.base.follow()
        places.base.merge_approved({40}, {41})
    assert places.repo.commit_of("main") == before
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
