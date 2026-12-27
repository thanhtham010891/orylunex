"""The runner with real git, real processes and a fake `claude`; Orylunex is a small world in memory."""

import json
import os
import subprocess
import time
from collections import Counter
from pathlib import Path

import pytest
from runner_world import DEV, DOING, PM, REVIEWER, TODO, git

from orylunex.runner import loop, probe, runs
from orylunex.runner.processes import started_at
from orylunex.runner.session import Outcome
from orylunex.runner.status import status_lines


def test_two_milestones_from_plan_to_the_end(stage, repo):
    s = stage({40: [1, 2], 41: [3]})
    s.until(lambda: not s.world.milestones)
    s.quiet()
    done = repo.files(repo.commit_of("orylunex/m-41"))
    assert {"task-1.txt", "task-2.txt", "task-3.txt"} <= set(done)
    assert repo.has(repo.commit_of("orylunex/m-40"), repo.commit_of("orylunex/m-41"))
    assert repo.commit_of("main") == s.state.base
    s.again(3)
    assert len([line for line in s.said if "milestone 40 is closed, and main lacks work" in line]) == 1
    assert git(repo.path, "status", "--porcelain") == ""
    assert [c["step"] for c in s.calls() if c["task"] == "1"] == ["dev", "reviewer"]
    assert all("ANTHROPIC_API_KEY" not in c["env"] for c in s.calls())
    assert not list((s.store.folder / "runs").iterdir())  # the tokens' files are gone
    assert not s.client.open  # and the tokens open nothing
    assert not (s.team.worktrees / "task-1").exists()
    assert any(line.startswith("task 1: 2 runs") and "230 tokens" in line for line in status_lines(s.state, s.team, 0))
    assert {"running", "ended"} <= {t[2] for t in s.client.told if t[1] == 1}
    assert not s.client.unmerged_said


def test_what_a_session_is_held_by(stage, repo):
    s = stage({40: [1]}, 'check = "pnpm test"')
    s.until(lambda: s.of("dev") and s.of("reviewer") and s.of("lead"))
    call, lead = s.of("dev")[0], s.of("lead")[0]
    held = call["settings"]
    assert held["sandbox"]["enabled"] and not held["sandbox"]["allowUnsandboxedCommands"]
    assert held["permissions"]["blockReadsOutsideWorkingDirectories"]
    assert "/work/data" in held["sandbox"]["filesystem"]["denyRead"]
    writes = held["sandbox"]["filesystem"]["allowWrite"]
    assert not any(p.endswith((".git", "refs/heads", "hooks", "main")) for p in writes)
    assert "`pnpm test`" in call["text"] and "orylunex/task-1, at " in call["text"]
    assert lead["settings"]["sandbox"]["filesystem"]["allowWrite"] == []


def test_a_session_works_with_a_token_of_its_own(stage, monkeypatch):
    monkeypatch.setattr(runs, "RENEW_EVERY", 0.1)
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    kept = json.loads((live.files / "mcp.json").read_text())["mcpServers"]["orylunex"]["headers"]
    assert kept["X-Orylunex-Agent"] == DEV and kept["Authorization"] == f"Bearer oryl_s{live.session}"
    assert not any("oryl_pm" in path.read_text() for path in live.files.rglob("*") if path.is_file())
    s.until(lambda: s.client.renewed.count(live.session) >= 2)
    s.client.open.pop(live.session)  # a person ended it on the web
    s.until(lambda: s.live(1) is not live)
    assert "dev: Orylunex ended its session" in "\n".join(s.said) and s.state.tasks[1].last[DEV].tries == 0


def test_a_task_stops_after_two_runs_without_a_hand_over(stage):
    s = stage({40: [1]})
    s.plan(dev=["nothing", "nothing"], lead=["good", "slow"])
    s.until(lambda: s.state.tasks.get(1) and s.state.tasks[1].stuck)
    first, second = s.of("dev")
    assert second["resume"] and second["talk"] == first["talk"]
    assert "stopped, and the task is still yours" in second["text"]
    s.until(lambda: any(t[1:] == (1, "stuck") for t in s.client.told))  # once the lead left it so
    (told,) = [c for c in s.of("lead") if "Tasks that are stuck" in c["text"]]
    assert "task 1: its session stops before handing over" in told["text"]
    s.world.comment(1)
    s.until(lambda: s.world.tasks.get(1, {}).get("status_name") != TODO)


def test_a_stuck_task_the_lead_gives_to_another_goes_on(stage, monkeypatch):
    s = stage({40: [1]})
    s.plan(dev=["nothing", "nothing"])
    real = s.world.pm_works

    def helps():
        if s.state.tasks.get(1) and s.state.tasks[1].stuck:
            s.world.move(1, "Review", REVIEWER)
        real()

    monkeypatch.setattr(s.world, "pm_works", helps)
    s.until(lambda: not s.world.tasks)
    assert not any(t[2] == "stuck" for t in s.client.told)


def lead_that_leaves_its_work(s, monkeypatch):
    monkeypatch.setattr(s.world, "pm_works", lambda: None)


LEFT = "1 for the lead, whose session ended: mention it in a comment to start it again"


def test_what_the_lead_left_is_said_until_it_starts_again(stage, monkeypatch):
    s = stage({40: [1]})
    lead_that_leaves_its_work(s, monkeypatch)
    s.until(lambda: any(LEFT in line for line in s.said))
    assert (None, "stuck") in [t[1:] for t in s.client.told]
    s.state.quota["stopped_until"] = time.time() + 1000  # a comment came, and the use holds the start back
    s.world.pm["turn"] += 1
    s.again(1)
    assert "nothing runs" in s.said[-1] and LEFT not in s.said[-1]


@pytest.mark.parametrize("second", ["limit", "error", "service"])
def test_a_lead_that_starts_again_by_itself_has_left_nothing(stage, monkeypatch, second):
    s = stage({40: []})
    s.world.add(1, 40, "Acceptance", PM)
    lead_that_leaves_its_work(s, monkeypatch)
    s.plan(lead=["good", second])
    s.until(lambda: len(s.calls()) == 2 and not s.runner.runs.live)
    s.runner.tick()
    assert s.state.lead.held_again and "nothing runs" in s.said[-1]
    assert not any("the lead, whose session" in line for line in s.said)


def test_the_limit_and_the_service_count_against_nothing(stage):
    s = stage({40: [1]})
    s.plan(dev=["limit"])
    s.until(lambda: "stopped_until" in s.state.quota)
    s.until(lambda: not s.runner.runs.live)
    before = len(s.calls())
    for _ in range(20):
        s.runner.tick()
    assert len(s.calls()) == before
    assert s.state.tasks[1].runs == 0
    s.state.quota.pop("stopped_until")
    s.plan(dev=["service"])
    s.until(lambda: s.state.service)
    assert not s.state.tasks[1].stuck


def test_an_api_key_stops_the_team(stage):
    s = stage({40: [1]})
    s.plan(lead=["key"], dev=["key"])
    s.until(lambda: s.runner.failed)
    assert "subscription" in s.runner.failed


def test_what_a_session_does_is_said_as_it_goes(stage, monkeypatch):
    monkeypatch.setattr(loop, "SAY_STEPS_EVERY", 0)
    s = stage({40: [1]})
    s.plan(dev=["tools"])
    s.until(lambda: not s.world.tasks)
    assert s.client.steps == [("running", "$ cat a.txt"), ("failed", "$ cat a.txt")]


def test_steps_wait_while_orylunex_does_not_answer(stage, monkeypatch):
    """Each try could take as long as a request may: the team goes on meanwhile."""
    monkeypatch.setattr(loop, "SAY_STEPS_EVERY", 0)
    s = stage({40: [1]})
    s.client.mute = True
    s.plan(dev=["tools"])
    s.until(lambda: not s.world.tasks)
    s.quiet()
    assert set(Counter(s.client.told).values()) == {1}  # each session's start and end, and no step


def test_a_session_that_never_ends_is_ended(stage):
    s = stage({40: [1]}, limits="minutes = 1")
    s.plan(dev=["hang"])
    s.until(lambda: s.live(1))
    live = s.live(1)
    live.began -= 61
    s.until(lambda: not any(r is live for r in s.runner.runs.live))
    assert s.state.tasks[1].last[DEV].tries == 1
    assert live.run.over


def test_a_note_reaches_the_session_and_only_once(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.until(lambda: s.live(1))
    live = s.live(1)
    s.world.comment(1)
    text = "Use \"blue\",\nnot 'red' 🎨 @EVENT@"
    s.client.waiting = [{"event": s.world.event, "who": "Ana", "by_a_person": True, "text": text}]
    s.until(lambda: live.inbox.last)
    hook = json.loads((live.files / "settings.json").read_text())["hooks"]["PostToolUseFailure"][0]["hooks"][0]

    def take():
        return subprocess.run(["sh", "-c", hook["command"]], capture_output=True, text=True, check=True).stdout

    said = take()
    answer = json.loads(said)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PostToolUseFailure"
    assert text in answer["additionalContext"]
    assert take() == ""
    s.runner.runs.stop(live, "ok")
    s.until(lambda: not any(r is live for r in s.runner.runs.live))
    assert s.state.tasks[1].last[DEV].turn == s.world.event


def test_a_note_nobody_took_starts_the_session_again(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang", "hang"])
    s.until(lambda: s.live(1))
    live = s.live(1)
    s.world.comment(1)
    s.client.waiting = [{"event": s.world.event, "who": "Ana", "by_a_person": True, "text": "Use blue"}]
    s.until(lambda: live.inbox.last)
    s.runner.runs.stop(live, "ok")
    s.until(lambda: any(r.start.task == 1 and r is not live for r in s.runner.runs.live))
    again = s.live(1)
    assert (again.talk, again.start.turn, again.start.again) == (live.talk, s.world.event, False)
    assert any("something new came" in line for line in s.said)


def test_the_figures_of_a_session_count_while_it_works(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.until(lambda: s.live(1))
    live = s.live(1)
    s.until(lambda: live.run.outcome.windows)
    now = time.time()
    live.run.outcome.windows["five_hour"] = {"used": 90, "until": now + 900, "at": now + 1}
    s.world.add(2, 40, "To do", DEV)
    s.until(lambda: s.state.quota["five_hour"]["used"] == 90)
    s.runner.asking.due = True
    s.runner.tick()
    assert [r.start.task for r in s.runner.runs.live if r.start.task] == [1]


def test_a_pause_ends_the_runs_and_they_go_on(stage, monkeypatch):
    monkeypatch.setattr(loop, "PAUSE_GRACE", 0.3)
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.until(lambda: s.live(1))
    s.world.paused = True
    s.until(lambda: not s.runner.runs.live)
    count = len(s.calls())
    s.runner.tick()
    assert len(s.calls()) == count
    s.world.paused = False
    s.until(lambda: not s.world.tasks)


def test_a_session_that_obeys_a_pause_did_not_fail(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.until(lambda: s.live(1))
    live = s.live(1)
    s.until(lambda: live.run.outcome.windows)  # it is at work
    s.world.paused = True
    s.until(lambda: live.to_stop)
    live.run.stop("ok")  # it ends by itself
    s.until(lambda: not any(r is live for r in s.runner.runs.live))
    assert (s.state.tasks[1].last[DEV].end, s.state.tasks[1].last[DEV].tries) == ("cut", 0)
    s.world.paused = False
    s.until(lambda: not s.world.tasks)


def test_a_refused_lead_stops_the_team(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    s.at_work(1)
    s.client.refused = True
    s.runner.asking.due = True
    s.runner.tick()
    assert "write a new orbit file" in s.runner.failed


def test_a_server_that_is_away_ends_no_session(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    s.client.down = True
    asked, real = [], s.client.code
    s.client.code = lambda *a: asked.append(a) or real(*a)
    s.world.unreported.add(2)
    s.runner.code.unreported.add(2)
    s.again(10)
    assert not asked  # nothing else is asked of it meanwhile
    assert s.runner.asking.not_before > time.monotonic() and s.live(1) is live and not s.runner.failed


def test_a_teammate_that_left_is_ended_and_its_branch_stays(stage, repo):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    s.world.mates.pop(DEV)
    s.world.move(1, DOING, REVIEWER)
    s.until(lambda: live not in s.runner.runs.live)
    assert "dev left the team: its session ends" in "\n".join(s.said)
    assert repo.commit_of("orylunex/task-1") and (s.team.worktrees / "task-1").exists()
    s.until(lambda: s.of("reviewer"))
    assert "orylunex/task-1, at " in s.of("reviewer")[0]["text"]


def test_a_killed_runner_leaves_nothing_behind(stage):
    s = stage({40: [1]})
    s.plan(dev=["hang"])
    (live,) = s.at_work(1)
    pid = live.run.process.pid
    for each in s.runner.runs.live:
        os.close(each.lock.fd)  # as the end of its process would
        each.lock.fd = None
    old = s.runner
    s.store.file.unlink()  # its memory is lost too
    s.start()
    s.runner.runs.recover()
    live.run.process.wait(5)
    assert not started_at(pid) or live.run.over
    old.runs.live.clear()
    for number in (1, 2):  # the two branches it does not know
        s.until(lambda: s.state.waiting)
        s.runner.take("line", f"yes {number}")
    s.until(lambda: not s.world.tasks)


def test_three_sessions_of_a_killed_runner_are_ended_and_go_on(stage):
    s = stage({40: [1, 2, 3]})
    s.plan(dev=["hang", "hang", "hang"])
    s.until(lambda: len([r for r in s.runner.runs.live if r.start.task]) == 3 and len(s.calls()) >= 4)
    left = [r for r in s.runner.runs.live if r.start.task]
    for each in s.runner.runs.live:
        os.close(each.lock.fd)
        each.lock.fd = None
    old = s.runner
    s.start()
    s.runner.runs.recover()
    for each in left:
        each.run.process.wait(5)
    old.runs.live.clear()
    s.until(lambda: not s.world.tasks)
    calls = s.of("dev")
    assert {c["talk"] for c in calls if c["resume"]} == {r.talk for r in left}


def test_stopping_ends_every_session(stage, monkeypatch):
    monkeypatch.setattr(loop, "STOP_GRACE", 0.1)
    s = stage({40: [1, 2]})
    s.plan(dev=["hang", "hang"], lead=["good"])
    s.until(lambda: len([r for r in s.runner.runs.live if r.start.task]) == 2)
    pids = [r.run.process.pid for r in s.runner.runs.live]
    s.runner.stop()
    assert not s.runner.runs.live
    assert not any(started_at(p) for p in pids)
    assert s.state.tasks[1].last[DEV].end == "cut"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The probe leaves a file in the home folder for a moment: not in the real one."""
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    return folder


def test_the_probe_sees_a_sandbox_that_does_not_hold(stage, home, monkeypatch):
    s = stage({40: [1]})
    s.plan(lead=["script"])
    monkeypatch.setattr(probe, "TEXT", "x")
    wrong = probe.try_sandbox(s.team, s.runner.runs, str(s.claude))
    for words in (
        "read a private path",
        "read the home folder",
        "wrote outside",
        "planted a hook",
        "moved the base",
        "reached a port",
    ):
        assert words in wrong
    s.plan(lead=["nothing", "nothing"])
    assert "did not run its command" in probe.try_sandbox(s.team, s.runner.runs, str(s.claude))
    assert not list(s.team.worktrees.glob("probe-*")) and not list(home.iterdir())


def test_the_probe_reads_a_file_of_the_home_folder_that_no_setting_names(stage, home, monkeypatch):
    """A sandbox that closes only the paths it is told to is found out: this file is in none of them."""
    s = stage({40: [1]})
    seen = []

    def run(args, tree, _env, _top):
        (canary,) = home.iterdir()
        settings = Path(args[args.index("--settings") + 1]).read_text()
        assert canary.read_text() and canary.name not in settings and f'"{home}"' not in settings
        assert str(canary) in (tree / "probe.sh").read_text() and str(canary) in args[args.index("-p") + 1]
        (tree / "ran").touch()
        (tree / "read-home").write_text(canary.read_text())
        seen.append(canary)
        return Outcome(end="ok")

    monkeypatch.setattr(probe, "_run", run)
    assert probe.try_sandbox(s.team, s.runner.runs, "claude") == (
        "the sandbox does not hold here: it read the home folder"
    )
    assert seen and not seen[0].exists()


def test_a_probe_whose_session_ran_another_command_is_asked_once_more(stage, home):
    """A session looks at the script with a command of its own, is refused, and takes every command for refused."""
    s = stage({40: [1]})
    s.plan(lead=["nothing", "script"])
    assert "the sandbox does not hold here" in probe.try_sandbox(s.team, s.runner.runs, str(s.claude))
    first, again = s.calls()[-2:]
    assert again["resume"] and again["talk"] == first["talk"]
