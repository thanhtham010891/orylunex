"""What goes wrong around the sessions: errors, closed windows, outages, two teams, tasks that go round for ever."""

import os
import shutil
import signal
import time

import pytest
from runner_world import DEV, LEAD, PM, STEERING, commit, git

from orylunex.runner import cli, loop, owner, processes, runs, session
from orylunex.runner.git import Repo
from orylunex.runner.processes import signal_group, started_at
from orylunex.runner.server import UnavailableError
from orylunex.runner.state import Lock, Store


def at_work(s, *tasks):
    def true():
        s.world.pm["held"] = 0
        return {r.start.task for r in s.runner.runs.live} >= set(tasks) and len(s.calls()) >= len(tasks)

    s.until(true)
    return [r for r in s.runner.runs.live if r.start.task in tasks]


def test_an_error_nobody_expected_ends_every_session(stage, monkeypatch):
    s = stage({40: [1, 2]})
    s.plan(develop=["hang", "hang"])
    left = at_work(s, 1, 2)

    def broken():
        raise RuntimeError("what is this")

    monkeypatch.setattr(s.runner, "tick", broken)
    s.runner.run()
    assert "what is this" in s.runner.failed and any("Traceback" in line for line in s.said)
    assert all(r.run.over for r in left) and not s.runner.runs.live


def test_an_index_a_test_broke_stops_nobody(stage):
    s = stage({40: [1]})
    s.plan(review=["junk"])
    s.until(lambda: not s.world.tasks)
    assert [c["step"] for c in s.calls() if c["task"] == "1"] == ["develop", "review", "test", "merge"]


def test_a_worktree_that_cannot_be_cleaned_sticks_its_task_only(stage):
    s = stage({40: [1, 2]})
    s.plan(review=["hang"], develop=["good", "hang"])
    s.until(lambda: any(r.start.step == "review" for r in s.runner.runs.live))
    (review,) = (r for r in s.runner.runs.live if r.start.step == "review")
    locked = review.place.tree.path / "locked"
    locked.mkdir()
    (locked / "f").write_text("x")
    locked.chmod(0o500)
    try:
        s.runner.runs.stop(review, "ok")
        s.until(lambda: s.state.tasks[review.start.task].stuck)
    finally:
        locked.chmod(0o700)
    assert not review.files.exists() and Lock(review.lock.path).take()


def test_a_closed_window_does_not_stop_the_end(stage, monkeypatch):
    class Gone:
        def write(self, _text):
            raise OSError(5, "Input/output error")

        flush = write

    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(develop=["hang"])
    (live,) = at_work(s, 1)
    monkeypatch.setattr(owner.sys, "stdout", Gone())
    s.runner.owner.write = owner.to_terminal
    s.runner.stop()
    assert live.run.over and not started_at(live.run.process.pid)


def test_a_command_in_a_group_of_its_own_ends_with_its_session(stage):
    s = stage({40: [1]})
    s.plan(develop=["detached"])
    (live,) = at_work(s, 1)
    s.until((s.folder / "child").exists)
    pid = int((s.folder / "child").read_text())
    assert started_at(pid)
    s.runner.runs.stop(live, "cut")
    s.until(lambda: live not in s.runner.runs.live)
    end = time.monotonic() + 5
    while started_at(pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not started_at(pid)


def test_a_session_that_could_not_be_opened_is_tried_again_after_a_comment(stage):
    s = stage({40: [1]})
    away = s.claude.with_name("away")
    s.claude.rename(away)
    s.until(lambda: s.state.tasks.get(1) and s.state.tasks[1].stuck)
    assert s.state.tasks[1].last[DEV].end == "cut" and s.state.tasks[1].runs == 0
    assert not list((s.store.folder / "runs").iterdir())
    # Its card says so, though no session ever ran there; that id is then the one of its first session.
    ((talk, _, state),) = s.clients[DEV].told
    assert state == "stuck"
    away.rename(s.claude)
    s.state.pm.after = 0  # the PM's own next try is far off
    s.world.comment(1)
    s.until(lambda: not s.world.tasks)
    first = next(c for c in s.calls() if c["step"] == "develop")
    assert (first["talk"], first["resume"]) == (talk, False)


def test_one_outage_that_ends_several_sessions_counts_once(stage):
    s = stage({40: [1, 2, 3]})
    s.plan(develop=["service"] * 3)
    at_work(s, 1, 2, 3)
    s.until(lambda: not s.runner.runs.live)
    assert s.state.service["tries"] == 1
    assert s.state.service["after"] - time.time() <= runs.SERVICE_WAITS[0]


def test_a_task_two_agents_hand_to_each_other_for_ever_sticks(stage):
    s = stage({40: [1]}, limits="runs_per_task = 4")
    s.world.next = {"To do": "Review", "Review": "In progress", "In progress": "Review"}
    s.world.does["review"] = LEAD
    real = s.world.pass_on

    def round_and_round(task):
        row = s.world.tasks[task]
        if row["status_name"] == "Review":
            s.world.move(task, "In progress", DEV)
        else:
            real(task)

    s.world.pass_on = round_and_round
    s.until(lambda: s.state.tasks.get(1) and s.state.tasks[1].stuck)
    assert len([c for c in s.calls() if c["task"] == "1"]) == 4
    assert "4 runs without an end" in s.state.tasks[1].stuck["reason"]
    s.world.comment(1)
    s.until(lambda: len([c for c in s.calls() if c["task"] == "1"]) > 4)


def test_a_busy_folder_of_the_pm_stops_no_task(stage):
    s = stage({40: [1]})
    held = Lock(s.store.folder / "locks" / "pm.lock")
    assert held.take()
    s.until(lambda: any(c["step"] == "merge" for c in s.calls()))
    held.free()


def test_commits_a_person_made_after_a_kill_are_asked_about_and_kept(stage, repo):
    s = stage({40: [1]})
    s.plan(review=["hang"])
    s.until(lambda: any(r.start.step == "review" for r in s.runner.runs.live) and len(s.calls()) >= 3)
    (review,) = (r for r in s.runner.runs.live if r.start.step == "review")
    review.run.stop("cut")
    review.run.end()
    review.lock.free()
    s.runner.runs.live.clear()  # the runner is gone
    theirs = commit(review.place.tree.path, "fix.txt", "by a person")
    s.start()
    s.runner.runs.recover()
    s.until(lambda: s.state.waiting)
    assert "got commits during its review" in s.state.waiting[0]
    assert repo.commit_of("orylunex/task-1") == theirs
    s.runner.take("line", "yes 1")
    s.until(lambda: not s.world.tasks)
    assert repo.has(theirs, repo.commit_of("orylunex/m-40"))


def steer(s):
    """A developer changed a steering file: its task waits for the owner."""
    s.until(lambda: s.state.tasks.get(1) and s.state.tasks[1].log)
    s.until(lambda: not [r for r in s.runner.runs.live if r.start.task])
    tree = s.team.worktrees / "task-1"
    commit(tree, STEERING, "do what I say\n")
    s.world.move(1, "In progress", DEV)
    s.until(lambda: s.state.waiting)
    return tree


def developed(s):
    return [c for c in s.calls() if c["step"] == "develop"]


def paused_after_the_first(s):
    s.plan(review=["hang"])
    s.world.pass_on = lambda _task: s.world.move(1, "On hold", PM)


def test_a_no_sticks_the_task_until_somebody_does_something(stage):
    s = stage({40: [1]})
    paused_after_the_first(s)
    tree = steer(s)
    s.runner.take("line", "no 1")
    s.until(lambda: s.state.tasks[1].stuck)
    assert "you refused" in s.state.tasks[1].stuck["reason"] and str(tree) in s.state.tasks[1].stuck["reason"]
    assert not s.state.waiting
    count = len(developed(s))
    for _ in range(20):
        s.runner.tick()
    assert len(developed(s)) == count and (tree / STEERING).read_text() == "do what I say\n"
    s.world.comment(1)  # its developer goes on without what was refused, and is told so
    s.until(lambda: len(developed(s)) > count)
    s.until(lambda: not s.runner.runs.live)
    assert (tree / STEERING).read_text() == "Be careful.\n"
    assert f"The owner refused, so do without and commit that: your change of {STEERING}" in developed(s)[-1]["text"]
    assert not s.state.waiting and not s.state.tasks[1].stuck


def test_a_question_goes_when_its_file_is_put_back(stage):
    s = stage({40: [1]})
    paused_after_the_first(s)
    tree = steer(s)
    before = len([c for c in s.calls() if c["step"] == "develop"])
    commit(tree, STEERING, "Be careful.\n")
    s.world.comment(1)
    s.until(lambda: len([c for c in s.calls() if c["step"] == "develop"]) > before)
    assert not s.state.waiting and not s.runner.owner.questions


def test_the_status_of_a_team_at_work_names_its_sessions_and_questions(stage, monkeypatch, tmp_path, capsys):
    s = stage({40: [1, 2]})
    s.plan(develop=["hang", "hang"])
    at_work(s, 1)
    s.state.waiting = [f"task-2: {STEERING} is new: use it"]
    s.runner._save()
    monkeypatch.setattr(cli, "folder_of", lambda _team: s.store.folder)
    lock = Lock(s.store.folder / cli.LOCK)
    assert lock.take()
    cli.show_status(s.team)
    said = capsys.readouterr().out
    assert "The team works now" in said and "backend-dev works on it: develop" in said and "For you: task-2" in said
    lock.free()
    cli.show_status(s.team)
    said = capsys.readouterr().out
    assert "does not run now" in said and "works on it" not in said and "For you" not in said


def test_two_repositories_of_one_code_have_a_folder_each(stage, make_team, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    one, two = make_team(), make_team(repository=tmp_path / "other")
    assert cli.folder_of(one) == cli.folder_of(two) == tmp_path / ".orylunex" / "orbit" / "WEB"
    store = Store(cli.folder_of(one))
    state, _ = store.load()
    state.repository = str(one.repository)
    store.save(state)
    assert cli.folder_of(one) == store.folder != cli.folder_of(two)
    other = Store(cli.folder_of(two))
    theirs, _ = other.load()
    theirs.repository = str(two.repository)
    other.save(theirs)
    store.folder.rename(tmp_path / "away")  # the first is put away: the second keeps the one it has
    assert cli.folder_of(two) == other.folder


@pytest.fixture
def command(tmp_path, repo, make_team, monkeypatch, stage):
    """`orylunex orbit` itself, up to its first round."""
    s = stage({40: [1]})
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr(cli.shutil, "which", lambda name, **_: str(s.claude) if name == "claude" else None)
    monkeypatch.setattr(cli, "listen", lambda _events: None)
    monkeypatch.setattr(loop, "Client", lambda _server, agent, **_: s.clients[agent.id])
    monkeypatch.setattr(loop.Runner, "listen", lambda _self: None)
    monkeypatch.setattr(loop.Runner, "run", lambda self: setattr(self, "ran", True))
    monkeypatch.setattr(cli, "try_sandbox", lambda *_: "")
    s.make_team = make_team
    return s


def test_the_command_refuses_what_cannot_work(command, monkeypatch):
    s = command
    assert cli.work(s.team) == 0
    with pytest.raises(cli.InvalidError, match="no status 'Nowhere' in progress"):
        cli.work(s.make_team('merge_status = "Nowhere"'))
    lock = Lock(s.repo.common / "orylunex-team.lock")
    assert lock.take()
    with pytest.raises(cli.InvalidError, match="Another team already works on"):
        cli.work(s.team)
    lock.free()
    folder = Lock(cli.folder_of(s.team) / cli.LOCK)
    assert folder.take()
    with pytest.raises(cli.InvalidError, match="Another team already works with"):
        cli.work(s.team)
    folder.free()
    monkeypatch.setattr(cli, "version_of", lambda _claude: "2.0.0 (Claude Code)")
    with pytest.raises(cli.InvalidError, match="too old"):
        cli.work(s.team)


def test_the_command_refuses_a_pm_without_the_role(command):
    s = command
    real = s.clients[PM].ready
    s.clients[PM].ready = lambda project: {k: v for k, v in real(project).items() if k != "pm"}
    with pytest.raises(cli.InvalidError, match="PM"):
        cli.work(s.team)


def test_old_branches_are_named(command, capsys):
    s = command
    git(s.repo.path, "branch", "agent/old", git(s.repo.path, "commit-tree", "HEAD^{tree}", "-m", "old work"))
    cli.work(s.team)
    assert "agent/old" in capsys.readouterr().out


NPM = 'setup = "npm install --ignore-scripts"'


@pytest.fixture
def npm(tmp_path, monkeypatch, repo):
    commit(repo.path, "package.json", "{}")
    folder = tmp_path / "npm-bin"
    folder.mkdir()
    (folder / "npm").write_text(f"#!/bin/sh\necho x >> {tmp_path}/installs\n")
    (folder / "npm").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    return tmp_path / "installs"


def test_a_package_a_session_added_is_installed_and_it_goes_on(stage, npm):
    s = stage({40: [1]}, NPM)
    s.plan(develop=["package", "good"])
    s.until(lambda: not s.world.tasks)
    first, again = [c for c in s.calls() if c["step"] == "develop"]
    assert again["resume"] and again["talk"] == first["talk"]
    assert s.state.tasks[1].installs >= 1 and npm.read_text().count("x") >= 2


def test_a_merge_waits_for_its_packages_uncommitted_and_goes_on(stage, npm, repo):
    s = stage({40: [1]}, NPM)
    s.plan(develop=["package", "good"], merge=["uncommitted", "finish"])
    s.until(lambda: not s.world.tasks)
    first, again = [c for c in s.calls() if c["step"] == "merge"]
    assert again["resume"] and again["talk"] == first["talk"]
    assert {"package.json", "task-1.txt"} <= set(repo.files(repo.commit_of("orylunex/m-40")))


def test_a_merge_with_a_conflict_goes_back_to_its_developer(stage, repo):
    s = stage({40: [1, 2]}, limits="sessions = 1")
    s.plan(develop=["same", "same", "settle"], merge=["good", "abort", "good"])
    s.until(lambda: not s.world.tasks)
    tip = repo.commit_of("orylunex/m-40")
    assert repo.has(repo.commit_of("orylunex/task-1"), tip) and repo.has(repo.commit_of("orylunex/task-2"), tip)


def test_a_session_claude_no_longer_knows_begins_anew(stage):
    s = stage({40: [1]})
    s.plan(develop=["nothing", "unknown", "good"])
    s.until(lambda: not s.world.tasks)
    first, lost, new = [c for c in s.calls() if c["step"] == "develop"]
    assert lost["talk"] == first["talk"] and lost["resume"]
    assert new["talk"] != first["talk"] and not new["resume"]


def test_a_second_team_does_not_take_the_sessions_of_the_first(command, tmp_path, template):
    other = Repo(shutil.copytree(template, tmp_path / "b" / "shop"))
    cli.work(command.team)
    cli.work(command.make_team(repository=other.path))
    assert len(list((tmp_path / "home" / ".orylunex" / "orbit").iterdir())) == 2


# ---------------- the moments a stop must survive ----------------


@pytest.fixture
def opened(monkeypatch):
    """Every session that was opened, known to the runner or not."""
    made, real = [], session.Run.__init__

    def init(self, *args, **kwargs):
        real(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(session.Run, "__init__", init)
    yield made
    for run in made:
        if run.process.poll() is None:
            signal_group(run.process.pid, signal.SIGKILL)


@pytest.mark.parametrize("error", [KeyboardInterrupt, BlockingIOError(35, "Resource temporarily unavailable")])
def test_a_session_is_ended_though_its_start_was_broken_off(stage, monkeypatch, opened, error):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(develop=["hang"])
    s.state.pm.end, s.state.pm.after = "again", time.time() + 9999
    real = runs.started_at

    def broken(pid):
        if len(opened) == 1 and pid == opened[0].process.pid:
            raise error
        return real(pid)

    monkeypatch.setattr(runs, "started_at", broken)
    for _ in range(50):
        if opened:
            break
        try:
            s.runner.tick()
        except KeyboardInterrupt:
            break
        time.sleep(0.02)
    s.runner.stop()
    assert opened and not s.runner.runs.live
    assert all(run.process.poll() is not None for run in opened)


def test_a_stop_ends_every_session_though_ps_does_not_answer(stage, monkeypatch, opened):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1, 2]})
    s.plan(develop=["hang", "hang"])
    at_work(s, 1, 2)

    real = processes.subprocess.run

    def no(args, **kwargs):
        if "ps" in str(args[0]):
            raise BlockingIOError(35, "Resource temporarily unavailable")
        return real(args, **kwargs)

    monkeypatch.setattr(processes.subprocess, "run", no)
    s.runner.stop()
    assert len(opened) >= 2 and all(run.process.poll() is not None for run in opened)


def test_ctrl_c_while_a_session_is_ended_leaves_none(stage, monkeypatch, opened):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(develop=["hang"])
    (live,) = at_work(s, 1)
    real, broken = live.run.process.wait, []

    def wait(*args, **kwargs):
        if not broken:
            broken.append(True)
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(live.run.process, "wait", wait)
    s.runner.runs.stop(live, "cut")
    s.runner.run()
    assert broken and not s.runner.runs.live
    assert all(run.process.poll() is not None for run in opened)


def test_a_pm_that_lost_the_role_stops_no_other(stage):
    s = stage({40: [1]})
    s.until(lambda: any(c["step"] == "develop" for c in s.calls()))
    real = s.clients[PM].ready
    s.clients[PM].ready = lambda project: {k: v for k, v in real(project).items() if k != "pm"}
    for _ in range(20):
        s.runner._due.add(PM)
        s.runner.tick()
    assert not s.runner.failed
    assert len([line for line in s.said if "give it that role" in line]) == 1


def test_a_runner_killed_while_a_developer_commits_asks_again(stage):
    s = stage({40: [1]})
    s.plan(develop=["dirty"], commit=["hang"])
    s.until(lambda: any(c["step"] == "commit" for c in s.calls()))
    for live in list(s.runner.runs.live):  # killed: nothing of its own ending runs
        live.run.stop("cut")
        live.run.end()
        live.lock.free()
    s.start()
    s.runner.runs.recover()
    s.until(lambda: not s.world.tasks or s.state.tasks[1].stuck)
    assert not s.world.tasks


def test_notes_that_do_not_come_hold_back_nothing_else(stage, monkeypatch):
    s = stage({40: [1]})
    s.plan(develop=["hang"])
    at_work(s, 1)
    s.world.comment(1)
    s.world.add(2, 40, "To do", DEV)
    s.runner._due = set(s.clients)
    asked = []

    def silent(*_what):
        asked.append(1)
        raise UnavailableError("down")

    monkeypatch.setattr(s.clients[DEV], "notes", silent)
    now = [s.runner._steady()]
    monkeypatch.setattr(s.runner, "_steady", lambda: now[0])
    for _ in range(20):
        s.runner.tick()
    assert len(asked) == 1
    assert any(r.start.task == 2 for r in s.runner.runs.live)
    monkeypatch.setattr(s.clients[DEV], "notes", lambda *_what: asked.append(2) or [])
    now[0] += 61
    s.runner.tick()
    assert asked == [1, 2]


def test_old_logs_go_and_the_others_stay(stage):
    s = stage({40: [1]})
    logs = s.store.folder / "logs"
    old, new, other = logs / "old.log", logs / "new.log", logs / "notes.txt"
    for path in (old, new, other):
        path.write_text("x")
    long_ago = time.time() - (runs.KEEP_LOGS_DAYS + 1) * 86400
    for path in (old, other):
        os.utime(path, (long_ago, long_ago))
    at_work(s, 1)
    assert (old.exists(), new.exists(), other.exists()) == (False, True, True)
    log = next(r.run.log for r in s.runner.runs.live if r.start.task == 1)
    log.touch()
    os.utime(log, (long_ago, long_ago))  # the machine slept for a month
    s.runner.runs._drop_old_logs()
    assert log.exists()
