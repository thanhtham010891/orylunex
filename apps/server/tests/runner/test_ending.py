"""How a team ends: all its sessions together, by itself when it cannot go on, and what stays for the next start."""

import os
import shutil
import time

import pytest
from runner_world import commit, git

from orylunex.runner import loop
from orylunex.runner.private import private_paths
from orylunex.runner.probe import logged_in
from orylunex.runner.processes import processes, started_at
from orylunex.runner.server import UnavailableError


def test_sessions_that_take_no_notice_end_together_before_orylunex_is_asked(stage, monkeypatch):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    monkeypatch.setattr(loop, "KILL_AFTER", 2)
    s = stage({40: [1, 2, 3]})
    s.plan(dev=["deaf"] * 3)
    s.until(lambda: all((s.folder / f"deaf-{task}").exists() for task in (1, 2, 3)))
    lives, over = list(s.runner.runs.live), []

    def ready(_project):
        over.append([live.run.over for live in lives])
        raise UnavailableError("down")

    s.client.ready = ready
    began = time.monotonic()
    s.runner.stop()
    assert time.monotonic() - began < 5  # one after the other: more than 6
    assert over and all(all(each) for each in over)
    assert not s.runner.runs.live and [s.state.tasks[t].runs for t in (1, 2, 3)] == [0, 0, 0]


def test_a_login_that_is_gone_stops_the_team_and_counts_against_no_task(stage, monkeypatch):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    s.plan(dev=["error"])
    (s.folder / "logged-out").touch()
    s.runner.run()
    assert "not logged in" in s.runner.failed
    assert s.state.tasks[1].runs == 0 and s.state.tasks[1].stuck is None


def test_a_missing_folder_of_claude_is_no_login_and_is_not_made(tmp_path):
    folder = tmp_path / "claude-work"
    assert not logged_in("/bin/echo", {"CLAUDE_CONFIG_DIR": str(folder)})
    assert not folder.exists() and logged_in("/no/such/claude", {})


def test_a_base_branch_that_is_gone_stops_the_team(stage, repo, monkeypatch):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1]})
    git(repo.path, "switch", "-q", "--detach")
    git(repo.path, "branch", "-q", "-D", "main")
    s.runner.run()
    assert "main is gone" in s.runner.failed and not s.of("dev")
    assert 1 not in s.state.tasks or s.state.tasks[1].stuck is None


def test_setup_runs_again_when_a_runner_was_killed_as_it_made_the_worktree(stage, tmp_path, repo, monkeypatch):
    commit(repo.path, "package.json", "{}")
    (tmp_path / "npm").write_text("#!/bin/sh\n")
    (tmp_path / "npm").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    s = stage({40: [1]}, 'setup = "npm install --ignore-scripts"')
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    assert "task-1" in s.state.setups
    s.runner.runs.stop(live, "cut")
    s.quiet()
    shutil.rmtree(live.place.tree.path, ignore_errors=True)  # on a busy machine the task may be done, and it is gone
    places = s.runner.runs.places

    def killed(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(places.repo, "worktree", killed)
    with pytest.raises(KeyboardInterrupt):
        places.of(live.start, dict(os.environ))
    assert "task-1" not in s.store.load()[0].setups


def test_the_files_of_the_owners_git_settings_are_closed(tmp_path, monkeypatch, make_team):
    home = tmp_path / "home"
    (home / ".config" / "git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    (tmp_path / "token.inc").write_text("[x]\ny = 1\n")
    (home / "work.inc").write_text(f"[include]\npath = {tmp_path}/token.inc\npath = {home}/.gitconfig\n")
    (home / ".gitconfig").write_text('[includeIf "gitdir:~/work/"]\npath = work.inc\n[include]\npath = ~/gone.inc\n')
    closed = private_paths(make_team())
    assert {str(tmp_path / "token.inc"), str(home / "work.inc")} <= set(closed) and str(home / "gone.inc") not in closed


def test_the_start_of_a_process_is_the_same_in_every_time_zone(monkeypatch):
    began = started_at(os.getpid())
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    assert began and started_at(os.getpid()) == began == processes()[os.getpid()][1]
