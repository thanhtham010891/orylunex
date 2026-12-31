"""What goes wrong around the sessions: errors, closed windows, outages, two teams, tasks that go round for ever."""

import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
from dataclasses import replace

import pytest
from runner_world import DEV, DOING, PM, REVIEWER, STEERING, TODO, commit, git

from orylunex.runner import choose, cli, loop, owner, processes, runs, session, start
from orylunex.runner import commits as runner_git
from orylunex.runner.git import Repo
from orylunex.runner.orbitfile import Lead
from orylunex.runner.processes import signal_group, started_at
from orylunex.runner.quota import Allowance
from orylunex.runner.server import Client, NoAnswerError, NotFoundError, UnavailableError
from orylunex.runner.state import Lock, Store, lock_of


def at_work(s, *tasks):
    def true():
        s.world.pm["held"] = 0
        return {r.start.task for r in s.runner.runs.live} >= set(tasks) and len(s.calls()) >= len(tasks)

    s.until(true)
    return [r for r in s.runner.runs.live if r.start.task in tasks]


def test_an_error_nobody_expected_ends_every_session(stage, monkeypatch):
    s = stage({40: [1, 2]})
    s.plan(dev=["hang", "hang"])
    left = at_work(s, 1, 2)

    def broken():
        raise RuntimeError("what is this")

    monkeypatch.setattr(s.runner, "tick", broken)
    s.runner.run()
    assert "what is this" in s.runner.failed and any("Traceback" in line for line in s.said)
    assert all(r.run.over for r in left) and not s.runner.runs.live


def test_an_index_a_test_broke_stops_nobody(stage):
    """Its task cannot be closed before its code is told, which git reads with the index."""
    s = stage({40: [1]})
    s.plan(reviewer=["junk"])
    s.until(lambda: not s.world.tasks)
    assert [c["step"] for c in s.calls() if c["task"] == "1"] == ["dev", "reviewer"]


def test_a_worktree_that_cannot_be_read_sticks_its_task_only(stage):
    s = stage({40: [1, 2]})
    s.plan(reviewer=["hang"], dev=["good", "hang"])
    s.until(lambda: any(r.start.agent == REVIEWER for r in s.runner.runs.live))
    (review,) = (r for r in s.runner.runs.live if r.start.agent == REVIEWER)
    review.place.tree.path.rename(s.folder / "away")
    review.place.tree.path.symlink_to(s.repo.path)  # in place of the worktree: git would work in the owner's own
    s.runner.runs.stop(review, "ok")
    s.until(lambda: s.state.tasks[review.start.task].stuck)
    assert "is a link" in s.state.tasks[review.start.task].stuck["reason"]
    assert not review.files.exists() and Lock(review.lock.path).take()


def test_a_closed_window_does_not_stop_the_end(stage, monkeypatch):
    class Gone:
        def write(self, _text):
            raise OSError(5, "Input/output error")

        flush = write

    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = at_work(s, 1)
    monkeypatch.setattr(owner.sys, "stdout", Gone())
    s.runner.owner.write = owner.to_terminal
    s.runner.stop()
    assert live.run.over and not started_at(live.run.process.pid)


def test_a_command_in_a_group_of_its_own_ends_with_its_session(stage):
    s = stage({40: [1]})
    s.plan(dev=["detached"])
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
    s.state.lead.end = "done"  # the lead saw it, and left it so
    s.state.tasks[1].stuck["told"] = True
    s.runner.tick()
    ((talk, _, state),) = [t for t in s.client.told if t[1] == 1]
    assert state == "stuck"
    away.rename(s.claude)
    s.state.lead.end, s.state.lead.after = "again", 0  # the lead's own next try is far off
    s.world.comment(1)
    s.until(lambda: not s.world.tasks)
    first = next(c for c in s.calls() if c["step"] == "dev")
    assert (first["talk"], first["resume"]) == (talk, False)


def test_one_outage_that_ends_several_sessions_counts_once(stage):
    s = stage({40: [1, 2, 3]})
    s.plan(dev=["service"] * 3)
    at_work(s, 1, 2, 3)
    s.until(lambda: not s.runner.runs.live)
    assert s.state.service["tries"] == 1
    assert s.state.service["after"] - time.time() <= runs.SERVICE_WAITS[0]


def test_a_task_two_teammates_hand_to_each_other_for_ever_sticks(stage):
    s = stage({40: [1]}, limits="runs_per_task = 4")
    s.world.next["Review"] = (DOING, DEV)
    s.until(lambda: s.state.tasks.get(1) and s.state.tasks[1].stuck)
    assert len([c for c in s.calls() if c["task"] == "1"]) == 4
    assert "4 runs without an end" in s.state.tasks[1].stuck["reason"]
    s.world.comment(1)
    s.until(lambda: len([c for c in s.calls() if c["task"] == "1"]) > 4)


def test_a_busy_folder_of_the_lead_stops_no_task(stage):
    s = stage({40: [1]})
    held = Lock(s.store.folder / "locks" / "lead.lock")
    assert held.take()
    s.until(lambda: s.world.tasks[1]["agent"] == PM)
    held.free()


def test_commits_a_person_made_after_a_kill_are_kept(stage, repo):
    s = stage({40: [1]})
    s.plan(reviewer=["hang"])
    s.until(lambda: s.of("reviewer"))
    live = s.live(1)
    live.run.stop("cut")
    live.run.end()
    live.lock.free()
    s.runner.runs.live.clear()  # the runner is gone
    theirs = commit(live.place.tree.path, "fix.txt", "by a person")
    s.start()
    s.runner.runs.recover()
    s.until(lambda: not s.world.tasks)
    assert repo.has(theirs, repo.commit_of("orylunex/m-40"))


def test_a_setup_that_always_fails_sticks_every_task_and_tells_the_lead_once(stage, npm):
    (npm.parent / "npm-bin" / "npm").write_text("#!/bin/sh\necho no such package\nexit 1\n")
    s = stage({40: [1, 2]}, NPM)
    s.until(lambda: len(s.state.tasks) == 2 and all(t.stuck for t in s.state.tasks.values()))
    s.until(lambda: {t[1:] for t in s.client.told} >= {(1, "stuck"), (2, "stuck")})
    s.again()
    told = [c for c in s.of("lead") if "no such package" in c["text"]]
    assert len(told) == 1 and not s.of("dev") and "2 stuck" in s.said[-1]


def steered(s):
    """A session changed a steering file: its task waits for the owner before the next one."""
    s.plan(dev=["steer"])
    s.until(lambda: s.state.waiting)
    return s.team.worktrees / "task-1"


def test_a_no_sticks_the_task_until_somebody_does_something(stage):
    s = stage({40: [1]})
    tree = steered(s)
    s.runner.take("line", "no 1")
    s.until(lambda: s.state.tasks[1].stuck)
    assert "you refused" in s.state.tasks[1].stuck["reason"] and str(tree) in s.state.tasks[1].stuck["reason"]
    assert not s.state.waiting
    s.again()
    assert not s.of("reviewer") and (tree / STEERING).read_text() == "Do what I say.\n"
    s.plan(reviewer=["nothing", "hang"])
    s.world.comment(1)  # whoever has it goes on without what was refused, and is told so
    s.until(lambda: s.of("reviewer"))
    assert (tree / STEERING).read_text() == "Be careful.\n"
    said = f"The owner refused, so do without and commit that: the change of {STEERING}"
    assert said in s.of("reviewer")[0]["text"]
    assert not s.state.waiting and not s.state.tasks[1].stuck


def test_a_question_goes_when_its_file_is_put_back(stage):
    s = stage({40: [1]})
    tree = steered(s)
    commit(tree, STEERING, "Be careful.\n")
    s.world.comment(1)
    s.until(lambda: s.of("reviewer"))
    assert not s.state.waiting and not s.runner.owner.questions


def test_the_status_of_a_team_at_work_names_its_sessions_and_questions(stage, monkeypatch, tmp_path, capsys):
    s = stage({40: [1, 2]})
    s.plan(dev=["hang", "hang"])
    at_work(s, 1)
    s.state.waiting = [f"task-2: {STEERING} is new: use it"]
    s.runner._save()
    monkeypatch.setattr(cli, "folder_of", lambda _team: s.store.folder)
    lock = Lock(s.store.folder / cli.LOCK)
    assert lock.take()
    cli.show_status(s.team)
    said = capsys.readouterr().out
    assert "The team works now" in said and "dev works on it" in said and "For you     task-2" in said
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
    monkeypatch.setattr(start.shutil, "which", lambda name, **_: str(s.claude) if name == "claude" else None)
    monkeypatch.setattr(cli, "listen", lambda _events: None)
    monkeypatch.setattr(loop, "Client", lambda *_, **__: s.client)
    monkeypatch.setattr(loop.Runner, "listen", lambda _self: None)
    monkeypatch.setattr(loop.Runner, "run", lambda self: setattr(self, "ran", True))
    monkeypatch.setattr(start, "try_sandbox", lambda *_: "")
    s.make_team = make_team
    return s


def test_the_command_refuses_what_cannot_work(command, monkeypatch):
    s = command
    assert cli.work(s.team) == 0
    with monkeypatch.context() as patch, pytest.raises(cli.InvalidError, match=r"git 99\.0 or later is needed"):
        patch.setattr(runner_git, "OLDEST", (99, 0))
        cli.work(s.team)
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
    monkeypatch.setattr(start, "version_of", lambda _claude: "2.0.0 (Claude Code)")
    with pytest.raises(cli.InvalidError, match="too old"):
        cli.work(s.team)


def test_the_command_refuses_a_lead_without_the_role(command):
    s = command
    real = s.client.ready
    s.client.ready = lambda project: {k: v for k, v in real(project).items() if k not in ("pm", "team")}
    with pytest.raises(cli.InvalidError, match="PM"):
        cli.work(s.team)


def test_the_command_refuses_a_folder_of_backups_the_file_does_not_name(command, tmp_path):
    s = command
    real = s.client.ready
    s.client.ready = lambda project: real(project) | {"private_folders": [str(tmp_path)]}
    with pytest.raises(cli.InvalidError, match="private_paths"):
        cli.work(s.team)


def test_a_team_at_work_stops_when_the_backups_go_to_a_folder_it_may_read(stage, tmp_path):
    s = stage({40: [1]})
    real = s.client.ready
    s.client.ready = lambda project: real(project) | {"private_folders": [str(tmp_path)]}
    s.again()
    assert "private_paths" in s.runner.failed and not s.calls()


def test_the_command_refuses_the_state_of_an_older_orylunex(command):
    folder = cli.folder_of(command.team)
    Store(folder).file.write_text('{"version": 1}')
    with pytest.raises(cli.InvalidError, match="older Orylunex"):
        cli.work(command.team)
    assert (folder / "state.json").read_text() == '{"version": 1}'
    with pytest.raises(cli.InvalidError, match=r"state\.json away, only that file"):  # the orbit file may be beside it
        cli.work(command.team)
    (folder / "state.json").unlink()
    assert cli.work(command.team) == 0


def test_the_command_refuses_a_project_that_is_worked_on_from_the_web(command):
    store = Store(cli.folder_of(command.team))
    state, _ = store.load()
    state.copy = "copy-1"
    store.save(state)
    with pytest.raises(cli.InvalidError, match="from the web"):
        cli.work(command.team)


def test_a_start_that_got_no_answer_does_not_change_whose_state_it_is(command):
    """A wrong address in the orbit file: once it is right again, nobody is told to move the state away."""
    s = command
    assert cli.work(s.team) == 0
    real, wrong = s.client.ready, replace(s.team, server="http://127.0.0.1:1")

    def away(_project):
        raise UnavailableError("does not answer")

    s.client.ready = away
    with pytest.raises(cli.InvalidError, match="does not answer"):
        cli.work(wrong)
    s.client.ready = real
    s.said.clear()
    assert cli.work(s.team) == 0
    assert Store(cli.folder_of(s.team)).load()[0].server == s.team.server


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
    s.plan(dev=["package", "good"])
    s.until(lambda: not s.world.tasks)
    first, again = [c for c in s.calls() if c["step"] == "dev"]
    assert again["resume"] and again["talk"] == first["talk"]
    assert s.state.tasks[1].installs >= 1 and npm.read_text().count("x") >= 2


def test_a_session_claude_no_longer_knows_begins_anew(stage):
    s = stage({40: [1]})
    s.plan(dev=["nothing", "unknown", "good"])
    s.until(lambda: not s.world.tasks)
    first, lost, new = [c for c in s.calls() if c["step"] == "dev"]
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


def test_a_session_is_ended_though_ctrl_c_came_as_it_began(stage, monkeypatch):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.state.lead.end, s.state.lead.after = "again", time.time() + 9999
    began, real = [], subprocess.Popen.__init__

    def init(self, args, *more, **how):
        real(self, args, *more, **how)
        if str(args[0]) == str(s.claude):
            began.append(self)

    class Broken(threading.Thread):
        def start(self):
            raise KeyboardInterrupt

    monkeypatch.setattr(subprocess.Popen, "__init__", init)
    monkeypatch.setattr(session.threading, "Thread", Broken)
    s.runner.run()
    (process,) = began
    try:
        assert process.returncode is not None
    finally:
        signal_group(process.pid, signal.SIGKILL)


@pytest.mark.parametrize("error", [KeyboardInterrupt, BlockingIOError(35, "Resource temporarily unavailable")])
def test_a_session_is_ended_though_its_start_was_broken_off(stage, monkeypatch, opened, error):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.state.lead.end, s.state.lead.after = "again", time.time() + 9999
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
    s.plan(dev=["hang", "hang"])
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
    s.plan(dev=["hang"])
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


def test_a_lead_that_lost_the_role_starts_nothing_and_comes_back(stage):
    s = stage({40: [1]})
    real = s.client.ready
    s.client.ready = lambda project: {k: v for k, v in real(project).items() if k not in ("pm", "team")}
    s.again()
    assert not s.runner.failed and not s.calls()
    assert len([line for line in s.said if "give it that role" in line]) == 1
    s.client.ready = real
    s.until(lambda: not s.world.tasks)


def test_a_runner_killed_while_a_teammate_commits_asks_again(stage):
    s = stage({40: [1]})
    s.plan(dev=["dirty"], commit=["hang"])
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
    s.plan(dev=["hang", "hang"])  # both stay, however long the rounds below take
    at_work(s, 1)
    s.world.comment(1)
    s.world.add(2, 40, TODO, DEV)
    s.runner.asking.due = True
    asked = []

    def silent(*_what):
        asked.append(1)
        raise UnavailableError("down")

    monkeypatch.setattr(s.client, "notes", silent)
    now = [s.runner._steady()]
    monkeypatch.setattr(s.runner, "_steady", lambda: now[0])
    monkeypatch.setattr(s.runner.asking, "steady", lambda: now[0])
    for _ in range(20):
        s.runner.tick()
    assert len(asked) == 1
    assert any(r.start.task == 2 for r in s.runner.runs.live)
    monkeypatch.setattr(s.client, "notes", lambda *_what: asked.append(2) or [])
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


# ---------------- what outlives a session ----------------


def test_what_left_the_group_of_a_session_ends_with_it(stage):
    """It ended by itself: nobody told it to."""
    s = stage({40: [1]})
    s.plan(dev=["daemon"])
    s.until(lambda: any(r.end for t in s.state.tasks.values() for r in t.last.values()))
    pid = int((s.folder / "child").read_text())
    try:
        end = time.monotonic() + 5
        while started_at(pid) and time.monotonic() < end:
            time.sleep(0.05)
        assert not started_at(pid)
        s.until(lambda: not s.world.tasks)
    finally:
        processes.kill_left({pid: started_at(pid)})


def test_a_folder_that_stays_busy_sticks_its_task_and_names_who_works_there(stage, monkeypatch, tmp_path):
    monkeypatch.setattr(loop, "ASIDE", 0.05)
    s = stage({40: [1]})
    path = tmp_path / "state" / "locks" / "task-1.lock"
    lock = Lock(path)
    assert lock.take()
    holder = subprocess.Popen(["sleep", "60"], pass_fds=(lock.fd,))
    lock.free()
    try:
        s.until(lambda: s.state.task(1).stuck)
        assert str(holder.pid) in s.state.tasks[1].stuck["reason"]
        assert not s.of("dev")
    finally:
        holder.kill()
        holder.wait()


def test_a_session_orylunex_ends_each_time_is_a_failure(stage, monkeypatch):
    """As when another runner works for the project: it would start again for ever."""
    monkeypatch.setattr(runs, "RENEW_EVERY", 0.2)
    monkeypatch.setattr(choose, "RETRY_AFTER", (0, 0))
    s = stage({40: [1]})
    s.plan(dev=["hang"] * 9)
    s.state.lead.end, s.state.lead.after = "again", time.time() + 9999

    def ended(_number):
        raise NotFoundError("ended")

    monkeypatch.setattr(s.client, "renew", ended)
    s.until(lambda: s.state.task(1).stuck)
    assert sum("dev: starts" in line for line in s.said) == 4 and "keeps failing" in s.state.tasks[1].stuck["reason"]


def test_tokens_are_renewed_while_setup_runs_and_one_runs_at_a_time(stage, monkeypatch, npm, tmp_path):
    (tmp_path / "npm-bin" / "npm").write_text("#!/bin/sh\nsleep 2.5\n")
    monkeypatch.setattr(runs, "RENEW_EVERY", 0.2)
    monkeypatch.setattr(loop, "LONG", 1)
    s = stage({40: [1, 2]}, NPM)
    s.plan(dev=["hang", "hang"])
    s.state.lead.end, s.state.lead.after = "again", time.time() + 9999
    until = time.time() + 9999
    s.state.quota.update({name: {"used": 1, "until": until, "at": 0} for name in ("five_hour", "seven_day")})
    monkeypatch.setattr(loop.quota, "allowance", lambda *_: Allowance())
    s.runner.tick()
    assert [r.start.task for r in s.runner.runs.live] == [1]
    s.runner.tick()
    assert len(s.runner.runs.live) == 2 and 1 in s.client.renewed


def test_a_second_team_of_one_project_is_refused_in_another_repository(command, tmp_path, template):
    other = Repo(shutil.copytree(template, tmp_path / "b" / "shop"))
    where = lock_of(command.team)
    where.parent.mkdir(parents=True)
    lock = Lock(where)
    assert lock.take()
    with pytest.raises(cli.InvalidError, match="in another repository"):
        cli.work(command.make_team(repository=other.path))
    lock.free()
    here = replace(command.team, server="http://localhost:8765")
    assert lock_of(here) == where != lock_of(replace(here, server="http://localhost:8766"))


def test_what_a_killed_runner_left_is_ended_though_orylunex_is_away(command, monkeypatch):
    s = command
    ended = []
    monkeypatch.setattr(runs.Runs, "recover", lambda _self: ended.append(True))
    s.client.down = True
    with pytest.raises(cli.InvalidError, match="down"):
        cli.work(s.team)
    assert ended


def test_an_mcp_server_that_does_not_answer_says_the_command_to_run_it(command, monkeypatch):
    s = command

    def nothing(_project):
        raise NoAnswerError("Orylunex does not answer (URLError)")

    monkeypatch.setattr(s.client, "ready", nothing)
    with pytest.raises(cli.InvalidError, match=r"does not answer at .*orylunex service install --mcp"):
        cli.work(s.team)
    away = start._no_answer("https://plans.example")
    assert "on that machine" in away and "install" not in away


def test_a_proxy_that_gets_no_answer_is_no_answer(monkeypatch):
    """As a refused connection; what the MCP server itself answers is not."""
    client = Client("https://plans.example", Lead("act_1", "token"), is_here=False)

    def answers(code):
        def fail(request, timeout):
            raise urllib.error.HTTPError(request.full_url, code, "", {}, None)

        monkeypatch.setattr(client._opener, "open", fail)
        with pytest.raises(UnavailableError) as refused:
            client.ready("WEB")
        return refused.type

    assert [answers(code) for code in (502, 504, 503)] == [NoAnswerError, NoAnswerError, UnavailableError]
