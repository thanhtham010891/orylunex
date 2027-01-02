"""The code of the tasks, on real repositories: told once a session ended, merged once its closing was agreed. The
sessions' own part is done here by hand."""

import shutil
from unittest.mock import Mock

import pytest
from runner_world import ACCEPTANCE, DEV, DOING, PM, STEERING, TODO, commit, git

from orylunex.runner import merging
from orylunex.runner.choose import WORK, Start, observe
from orylunex.runner.server import NotFoundError, UnavailableError

ENV = {"PATH": "/usr/bin:/bin"}
M40, M41 = "orylunex/m-40", "orylunex/m-41"


class Desk:
    """A runner whose sessions are written by the test."""

    def __init__(self, stage):
        self.stage = stage

    def __getattr__(self, name):
        return getattr(self.stage, name)

    @property
    def places(self):
        return self.runner.runs.places

    def work(self, task, name="", text="x\n", milestone=40):
        """What a teammate commits on a task."""
        place = self.places.of(Start(DEV, WORK, task, 1, milestone), ENV)
        self.state.task(task).milestone = milestone
        done = commit(place.tree.path, name or f"{task}.txt", text)
        assert self.places.tip_of(task) == done
        return done

    def close(self, *tasks):
        """The task goes to the lead, who closes it."""
        for task in tasks:
            self.world.move(task, ACCEPTANCE, PM)
            self.world.unreported.add(task)
            self.report()
            self.world.close(task)

    def report(self, never=""):
        self.runner.code.unreported = set(self.world.view()["team"]["unreported"])
        return self.runner.code.report(self.world.view(), set(), lambda *_: never)

    def merge(self, view=None):
        return self.runner.code.merge(view or self.world.view(), set())

    def go(self):
        self.report()
        self.merge()

    def tip(self, branch=M40):
        return self.repo.commit_of(branch)

    def files(self, branch=M40):
        return set(self.repo.files(self.tip(branch)))


@pytest.fixture
def desk(stage):
    return Desk(stage({40: [1, 2], 41: [3]}))


def test_a_clean_merge_closes_the_task_and_touches_no_checkout(desk, repo):
    work = desk.work(1)
    before = desk.tip()
    desk.close(1)
    desk.go()
    assert desk.world.finished == [1] and "1.txt" in desk.files()
    assert git(repo.path, "log", "-1", "--format=%P|%s|%an", M40) == (
        f"{before} {work}|Merge orylunex/task-1 into {M40}|Orylunex"
    )
    assert repo.commit_of("main") == before and git(repo.path, "status", "--porcelain") == ""
    assert [c[0] for c in desk.client.calls] == ["code", "begin", "end"]


def test_two_in_a_row_are_both_in(desk):
    desk.work(1), desk.work(2)
    desk.close(1, 2)
    desk.go()
    assert desk.world.finished == [1, 2] and {"1.txt", "2.txt"} <= desk.files()


def test_a_conflict_moves_nothing_and_gives_the_task_back(desk):
    desk.work(1, "a.txt", "one of 1\n"), desk.work(2, "a.txt", "one of 2\n")
    desk.close(1, 2)
    desk.go()
    after_one = desk.tip()
    assert desk.world.finished == [1] and desk.world.given_back == [(2, {"conflicts": ["a.txt"]})]
    assert desk.state.tasks[2].conflict == ["a.txt"]
    # Its teammate takes the milestone's branch in, and the next merge is clean.
    place = desk.places.of(Start(DEV, WORK, 2, 1, 40), ENV)
    assert place.home == after_one
    git(place.tree.path, "merge", "-q", "-X", "ours", "-m", "settle", M40)
    desk.close(2)
    desk.go()
    assert desk.world.finished == [1, 2] and desk.state.tasks[2].conflict == []


def test_a_commit_after_the_closing_was_agreed_ends_it(desk):
    old = desk.work(1)
    desk.close(1)
    desk.report()
    new = desk.work(1, "more.txt")
    decided = desk.world.decided
    desk.merge()
    assert not desk.world.finished and not desk.world.closing and "1.txt" not in desk.files()
    assert desk.world.decided > decided and desk.world.codes[1] == new != old
    desk.world.close(1)
    desk.go()
    assert {"1.txt", "more.txt"} <= desk.files()


def test_a_task_without_commits_closes_without_a_merge(desk):
    desk.places.of(Start(DEV, WORK, 1, 1, 40), ENV)
    desk.close(1)
    desk.go()
    assert desk.world.finished == [1] and desk.client.calls == [("code", 1, None)]


def test_a_reopened_task_goes_on_from_its_branch_and_is_merged_again(desk):
    first = desk.work(1)
    desk.close(1)
    desk.go()
    desk.places.drop(1)
    desk.world.add(1, 40, TODO, DEV)
    second = desk.work(1, "again.txt")
    assert desk.repo.has(first, second)
    desk.close(1)
    desk.go()
    assert desk.world.finished == [1, 1] and "again.txt" in desk.files()


@pytest.mark.parametrize("moved", [False, True])
def test_a_runner_killed_around_the_move_merges_once(desk, monkeypatch, moved):
    work = desk.work(1)
    desk.close(1)
    desk.report()
    real = desk.repo.move_branch

    def killed(*args):
        if moved:
            real(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(desk.repo, "move_branch", killed)
    # Nothing of its own ending runs: what it wrote before the move is what is left.
    kept = []
    save = desk.places.save
    monkeypatch.setattr(desk.places, "save", lambda: (save(), kept.append(desk.store.file.read_text())))
    with pytest.raises(KeyboardInterrupt):
        desk.merge()
    monkeypatch.setattr(desk.repo, "move_branch", real)
    desk.store.file.write_text(kept[0])
    assert desk.repo.has(work, desk.tip()) == moved
    desk.stage.start()
    assert desk.state.merging == M40
    desk.runner.runs.recover()
    desk.go()
    assert desk.world.finished == [1] and not desk.state.waiting
    assert git(desk.repo.path, "rev-list", "--count", "--merges", M40) == "1"


def test_a_merge_whose_answer_was_lost_is_said_again(desk, monkeypatch):
    desk.work(1)
    desk.close(1)
    desk.report()
    real = desk.client.end_merge

    def lost(*_args, **_how):
        raise UnavailableError("down")

    monkeypatch.setattr(desk.client, "end_merge", lost)
    with pytest.raises(UnavailableError):
        desk.merge()
    tip = desk.tip()
    monkeypatch.setattr(desk.client, "end_merge", real)
    desk.merge()
    assert desk.world.finished == [1] and desk.tip() == tip


def test_a_closing_a_person_dropped_just_before_merges_nothing(desk):
    desk.work(1)
    desk.close(1)
    desk.report()
    view, before = desk.world.view(), desk.tip()
    desk.world.closing.clear()
    assert desk.merge(view)
    assert desk.tip() == before and not desk.world.finished
    assert "its closing was dropped" in desk.said[-1]


def test_a_closing_dropped_during_the_merge_leaves_the_task_open_and_says_so(desk, monkeypatch):
    desk.work(1)
    desk.close(1)
    desk.report()
    real = desk.repo.move_branch
    monkeypatch.setattr(desk.repo, "move_branch", lambda *a: (real(*a), desk.world.closing.clear()))
    desk.merge()
    assert "1.txt" in desk.files() and not desk.world.finished
    assert "task 1 stays open" in desk.said[-1]


def test_a_session_whose_code_was_never_told_is_told_by_the_next_runner(desk):
    """Its runner died between the end of the session and the report: until then nobody closes the task."""
    work = desk.work(1)
    desk.world.move(1, ACCEPTANCE, PM)
    desk.world.unreported.add(1)
    desk.world.pm_works()
    assert not desk.world.closing
    desk.runner._save()
    desk.stage.start()
    desk.report()
    desk.world.pm_works()
    desk.go()
    assert desk.world.codes[1] == work and desk.world.finished == [1]


def test_a_code_is_not_told_while_a_session_works(desk):
    desk.work(1)
    desk.runner.code.unreported = {1}
    desk.runner.code.report(desk.world.view(), {1}, lambda *_: "")
    assert desk.client.calls == [] and desk.runner.code.unreported == {1}


def test_a_task_waits_while_the_owner_has_its_branch_checked_out(desk, repo, tmp_path):
    """Said once, and nothing for a person to do on the task: it goes on once they switch to another branch."""
    place = desk.places.of(Start(DEV, WORK, 1, 1, 40), ENV)
    git(repo.path, "worktree", "add", "-q", str(tmp_path / "look"), "orylunex/task-1")
    work = commit(place.tree.path, "1.txt", "x\n")
    desk.runner.code.unreported, now = {1}, 1_000.0
    desk.runner.code._steady = lambda: now
    for _ in range(3):
        assert desk.runner.code.report(desk.world.view(), set(), lambda *_: "") == []
        now += 100
    assert sum("is checked out in" in line for line in desk.said) == 1
    assert desk.state.task(1).stuck is None and desk.runner.code.unreported == {1}
    git(repo.path, "worktree", "remove", str(tmp_path / "look"))
    desk.runner.code.report(desk.world.view(), set(), lambda *_: "")
    assert desk.world.codes[1] == work


# ---------------- guarded files ----------------


def test_a_guarded_file_waits_for_a_yes_and_holds_back_no_other(desk):
    desk.work(1, STEERING, "Do what I say.\n"), desk.work(2)
    desk.close(1, 2)
    desk.go()
    assert desk.world.finished == [2] and desk.state.waiting == [f"task-1: {STEERING} is changed: use it"]
    desk.runner.owner.answer("yes 1")
    desk.merge()
    assert desk.world.finished == [2, 1]


def test_a_refused_file_gives_the_task_back_with_its_name(desk):
    desk.work(1, STEERING, "Do what I say.\n")
    desk.close(1)
    desk.go()
    desk.runner.owner.answer("no 1")
    before = desk.tip()
    desk.merge()
    assert desk.world.given_back == [(1, {"refused": [STEERING]})] and desk.tip() == before
    place = desk.places.of(Start(DEV, WORK, 1, 1, 40), ENV)
    assert (place.tree.path / STEERING).read_text() == "Be careful.\n"
    assert place.refused == [f"the change of {STEERING}, which was put back as it was"]


def test_the_question_goes_with_its_closing(desk):
    desk.work(1, STEERING, "Do what I say.\n")
    desk.close(1)
    desk.go()
    assert desk.state.waiting
    del desk.world.closing[1]
    desk.world.move(1, DOING, DEV)
    desk.merge()
    assert not desk.state.waiting


def test_what_is_used_for_nobody_is_refused(desk, tmp_path):
    place = desk.places.of(Start(DEV, WORK, 1, 1, 40), ENV)
    desk.state.task(1).milestone = 40
    (place.tree.path / "conf").mkdir()
    (place.tree.path / "conf" / "out").symlink_to(tmp_path)
    (place.tree.path / ".claude").symlink_to("conf")
    git(place.tree.path, "add", "-A")
    git(place.tree.path, "commit", "-q", "-m", "link")
    desk.close(1)
    desk.go()
    ((task, how),) = desk.world.given_back
    assert task == 1 and "outside" in how["unfit"][0] and not desk.world.finished


# ---------------- the branches around it ----------------


def test_a_base_branch_that_moved_is_taken_in_after_a_yes(desk, repo):
    desk.work(1)
    commit(repo.path, "new.txt", "n\n")
    desk.close(1)
    desk.go()
    assert desk.world.finished == [1] and "new.txt" not in desk.files()  # the team goes on without
    desk.runner.owner.answer("yes 1")
    desk.work(2)
    desk.close(2)
    desk.go()
    assert {"new.txt", "1.txt", "2.txt"} <= desk.files()


def test_a_base_in_conflict_stops_no_merge_and_is_the_leads(desk, repo):
    desk.work(1, "a.txt", "of the team\n")
    desk.close(1)
    desk.go()
    desk.state.base = commit(repo.path, "a.txt", "of the owner\n")
    desk.work(2)
    desk.close(2)
    desk.go()
    assert desk.world.finished == [1, 2]
    (apart,) = desk.state.apart.values()
    assert (apart["milestone"], apart["of"], apart["files"]) == (40, "main", ["a.txt"])
    assert len([line for line in desk.said if "cannot take in main" in line]) == 1
    # A task that merges it into its own branch settles it.
    desk.world.add(4, 40, TODO, DEV)
    place = desk.places.of(Start(DEV, WORK, 4, 1, 40), ENV)
    git(place.tree.path, "merge", "-q", "-X", "ours", "-m", "settle", desk.state.base)
    desk.close(4)
    desk.go()
    desk.places.bring_in(40)
    assert desk.state.apart == {}


def test_a_branch_the_owner_works_on_is_not_moved_under_them(desk, repo):
    desk.work(1)
    before = desk.tip()
    git(repo.path, "switch", "-q", M40)
    desk.close(1)
    desk.go()
    desk.merge()
    assert desk.tip() == before and not desk.world.finished
    assert len([line for line in desk.said if "is checked out" in line]) == 1
    git(repo.path, "switch", "-q", "main")
    desk.merge()
    assert desk.world.finished == [1]


def test_a_deleted_folder_that_had_the_branch_is_named(desk, repo, tmp_path):
    """Its entry stays, as the folder may be on a disk that is away: the owner is told which one, and what to do."""
    desk.work(1)
    git(repo.path, "worktree", "add", "-q", str(tmp_path / "look"), M40)
    shutil.rmtree(tmp_path / "look")
    desk.close(1)
    desk.merge()
    assert not desk.world.finished
    (said,) = [line for line in desk.said if "is checked out" in line]
    assert f"git -C {repo.path} worktree remove -f {tmp_path / 'look'}" in said
    git(repo.path, "worktree", "remove", "-f", str(tmp_path / "look"))
    desk.merge()
    assert desk.world.finished == [1]


def test_the_branch_of_a_teammate_that_left_is_merged_like_any(desk):
    desk.work(1)
    desk.world.mates.pop(DEV)
    desk.close(1)
    desk.go()
    assert desk.world.finished == [1] and "1.txt" in desk.files()


def test_a_later_milestones_work_comes_only_after_a_yes(desk):
    desk.places.milestone_tip(40)
    desk.work(3, milestone=41)
    desk.close(3)
    desk.go()
    desk.world.add(7, 41, TODO, DEV)
    desk.work(7, milestone=41)
    desk.world.tasks[7]["milestone"] = 40  # moved to the earlier one
    desk.close(7)
    desk.go()
    assert desk.state.waiting == [f"orylunex/task-7 holds work of {M41}: merge it into {M40}"]
    desk.runner.owner.answer("yes 1")
    desk.merge()
    assert desk.world.finished == [3, 7]


# ---------------- closed by a person ----------------


def test_a_task_a_person_closed_keeps_its_branch_and_says_so(desk):
    work = desk.work(1)
    desk.world.finish(1)
    for task in observe(desk.state, desk.world.view()):
        desk.runner._finished(task)
    assert desk.tip("orylunex/task-1") == work and not (desk.team.worktrees / "task-1").exists()
    desk.runner.code.tell_unmerged()
    desk.runner.code.tell_unmerged()
    assert desk.client.unmerged_said == [(1, work)]
    assert "closed with commits that are not merged" in "\n".join(desk.said)


def test_what_cannot_be_said_of_it_stops_nothing(desk, monkeypatch):
    desk.state.task(1).unmerged = "c" * 40

    def gone(*_args):
        raise NotFoundError("open again")

    monkeypatch.setattr(desk.client, "unmerged", gone)
    desk.runner.code.tell_unmerged()
    assert desk.state.tasks[1].unmerged == ""


# ---------------- with sessions ----------------


def test_a_task_closed_while_a_session_works_ends_it(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    s.world.finish(1)
    s.until(lambda: live not in s.runner.runs.live)
    s.again(3)
    assert not (s.team.worktrees / "task-1").exists()


def test_uncommitted_work_is_committed_by_who_left_it_once(stage, repo):
    s = stage({40: [1]})
    s.plan(dev=["dirty"])
    s.until(lambda: not s.world.tasks)
    (asked,) = s.of("commit")
    assert asked["resume"] and asked["talk"] == s.of("dev")[0]["talk"]
    assert "left.txt" in repo.files(repo.commit_of(M40))


def test_work_left_uncommitted_on_a_task_a_person_took_makes_nothing_stuck(stage, monkeypatch):
    s = stage({40: [1]})
    monkeypatch.setattr(merging, "is_persons", lambda task: task["id"] == 1)  # taken while it was asked to commit
    s.plan(dev=["dirty"], commit=["dirty"], reviewer=["hang"])
    s.until(lambda: any("it stays in the folder of the task" in line for line in s.said))
    assert s.state.tasks[1].stuck is None


@pytest.mark.parametrize(("ends", "asked"), [(["dirty", "dirty"], 1), (["limit", "dirty", "dirty"], 2)])
def test_a_teammate_who_commits_nothing_is_not_asked_again(stage, ends, asked):
    s = stage({40: [1]})
    s.plan(dev=["dirty"], commit=ends, reviewer=["hang"])

    def stuck():
        s.state.quota.pop("stopped_until", None)
        return s.state.tasks.get(1) and s.state.tasks[1].stuck

    s.until(stuck)
    assert len(s.of("commit")) == asked and "not committed" in s.state.tasks[1].stuck["reason"]


def test_a_conflict_goes_through_the_sessions_to_its_end(stage, repo):
    s = stage({40: [1, 2]}, limits="sessions = 1")
    s.plan(dev=["same", "same", "settle"])
    s.until(lambda: not s.world.tasks)
    tip = repo.commit_of(M40)
    assert repo.has(repo.commit_of("orylunex/task-1"), tip) and repo.has(repo.commit_of("orylunex/task-2"), tip)
    assert "The last merge of your branch met conflicts in: a.txt" in s.of("dev")[2]["text"]


def test_a_steering_file_of_a_session_waits_before_the_next_one(stage, repo):
    s = stage({40: [1]})
    s.plan(dev=["steer"])
    s.until(lambda: s.state.waiting)
    assert not s.of("reviewer")
    s.runner.owner.answer("yes 1")
    s.until(lambda: not s.world.tasks)
    assert s.of("reviewer")
    assert git(repo.path, "show", f"{M40}:{STEERING}") == "Do what I say."


def test_what_nobody_may_use_is_given_back_once_for_a_commit(desk, tmp_path):
    """Closed again as it was, it waits: the lead is not started for it for ever."""
    tree = desk.places.of(Start(DEV, WORK, 1, 1, 40), ENV).tree
    (tree.path / ".claude").symlink_to(tmp_path)
    git(tree.path, "add", "-f", ".claude")
    git(tree.path, "commit", "-q", "-m", "link")
    desk.close(1)
    desk.go()
    assert len(desk.world.given_back) == 1
    desk.world.close(1)
    desk.merge(), desk.merge()
    assert len(desk.world.given_back) == 1 and 1 in desk.world.closing and not desk.world.finished
    (tree.path / ".claude").unlink()
    git(tree.path, "commit", "-q", "-am", "no link")
    desk.world.unreported.add(1)
    desk.report()
    desk.world.close(1)
    desk.runner.code._aside.clear()
    desk.merge()
    assert desk.world.finished == [1]


def test_a_commit_in_conflict_closed_again_and_again_waits(desk):
    """Each time starts the lead, which costs quota: a few times are chance, not for ever."""
    desk.work(1, "a.txt", "one of 1\n"), desk.work(2, "a.txt", "one of 2\n")
    desk.close(1, 2)
    desk.go()
    for _ in range(5):
        desk.world.close(2)
        desk.runner.code._aside.clear()
        desk.merge()
    assert len(desk.world.given_back) == 3 and 2 in desk.world.closing
    assert any("given back 3 times" in line for line in desk.said)


def test_a_code_told_late_wakes_a_lead_that_left_something_else(stage):
    """It could not finish the task before, and what it left does not start it again."""
    s = stage({40: [1]})
    s.world.pm["held"] = 1
    s.world.next["To do"] = (ACCEPTANCE, PM)
    s.plan(dev=["dirty"], commit=["slow"])
    s.until(lambda: not s.world.tasks)
    assert s.world.finished == [1]


def test_a_merge_that_waits_for_an_answer_is_worked_out_again_only_now_and_then(desk, monkeypatch):
    desk.work(1, STEERING, "Do what I say.\n")
    desk.close(1)
    desk.go()
    looked = Mock(wraps=desk.places.may_merge)
    monkeypatch.setattr(desk.places, "may_merge", looked)
    for _ in range(5):
        desk.merge()
    assert not looked.called and not desk.world.finished
    desk.runner.owner.answer("yes 1")
    desk.merge()
    assert looked.called and desk.world.finished == [1]


def test_work_that_is_not_committed_is_looked_at_only_now_and_then(desk, monkeypatch):
    desk.work(1)
    (desk.team.worktrees / "task-1" / "left.txt").write_text("x\n")
    desk.world.move(1, ACCEPTANCE, PM)
    desk.world.unreported.add(1)
    desk.state.task(1).log = [{"agent": DEV}]
    looked = Mock(wraps=desk.places.code_of)
    monkeypatch.setattr(desk.places, "code_of", looked)
    asked = Mock(return_value="")  # no session may start now
    for _ in range(5):
        desk.runner.code.unreported = {1}
        assert desk.runner.code.report(desk.world.view(), set(), asked) == []
    assert (looked.call_count, asked.call_count) == (1, 5)  # each time something may start, this is before new work
