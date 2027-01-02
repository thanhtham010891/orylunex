"""A team that is started on the web: what comes in and goes out through its pipes, and what it leaves alone."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from runner_web import Orbit, hidden
from runner_world import STEERING, commit, git

from orylunex.runner.processes import processes
from orylunex.runner.shown import Shown
from orylunex.runner.state import LOCK, held


@pytest.fixture
def shop(tmp_path, template):
    return shutil.copytree(template, tmp_path / "shop")


@pytest.fixture
def orbit(tmp_path, shop):
    made = []

    def make(milestones):
        made.append(Orbit(tmp_path, shop, milestones))
        return made[-1]

    yield make
    for each in made:
        each.end()


def everything(folder):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file()}


def left(orbit):
    """The processes that still run in its folders."""
    found = [pid for pid in processes() if pid != os.getpid()]
    return [pid for pid in found if str(orbit.fake) in _command(pid)]


def _command(pid):
    return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False).stdout


def test_a_milestone_is_made_in_the_copy_and_nothing_of_the_user_changes(orbit, shop):
    o = orbit({40: [1, 2]})
    before = everything(shop.parent / "shop")
    o.start()
    o.until(lambda: sorted(o.world.finished) == [1, 2])
    assert o.stop()["code"] == "stopped"
    assert everything(shop) == before and [p.name for p in shop.parent.iterdir() if "team" in p.name] == []
    tree = git(o.copy, "ls-tree", "--name-only", "orylunex/m-40").split()
    assert {"task-1.txt", "task-2.txt"} <= set(tree)
    who = git(o.copy, "log", "-1", "--format=%an <%ae>, %cn", "orylunex/m-40")
    assert who == "Orylunex <orbit@orylunex.invalid>, Orylunex"
    assert not git(o.copy, "log", "--format=%an", "main..orylunex/m-40").count("Owner")
    assert o.places == 0 and len(o.of("may-start")) >= len(o.calls())
    assert "oryl_" not in o.all()
    shown = [s for s in o.of("state") if s["doing"] == "running"]
    assert any({"agent": "dev", "task": 1} in s["sessions"] for s in shown)
    call = next(c for c in o.calls() if c["step"] == "dev")
    assert Path(call["cwd"]).parent == (o.workspace / "worktrees").resolve() or call["cwd"].startswith(str(o.workspace))
    closed = call["settings"]["sandbox"]["filesystem"]
    assert str(o.home / ".orylunex") in closed["denyRead"] and str(o.copy) in closed["denyWrite"]
    assert not any(o.workspace.is_relative_to(p) for p in closed["denyRead"])


def test_nothing_starts_without_a_place_and_the_last_input_ends_it(orbit):
    o = orbit({40: [1]})
    o.lets = False
    o.start()
    o.until(lambda: any(s.get("waits") == "the others work" for s in o.of("state")))
    assert not o.calls()
    began = time.monotonic()
    o.process.stdin.close()
    assert o.ended()["code"] == "stopped"
    assert time.monotonic() - began < 5


def test_a_gate_that_does_not_answer_holds_nothing_up(orbit):
    o = orbit({40: [1]})
    o.lets = None
    o.start()
    o.until(lambda: o.doing("waiting"))
    began = time.monotonic()
    assert o.stop()["code"] == "stopped" and time.monotonic() - began < 5 and not o.calls()


def test_stop_during_setup_is_heard_at_once(orbit, shop):
    commit(shop, "package.json", "{}")
    o = orbit({40: [1]})
    o.start(o.text('setup = "sleep 60"\nsetup_runs_scripts = true'))
    o.until(lambda: any("sleep 60" in s["text"] for s in o.of("said")))
    began = time.monotonic()
    assert o.stop()["code"] == "stopped"
    assert time.monotonic() - began < 4 and o.places == 0


def test_a_session_has_its_time_to_commit_once_and_is_gone_after_it(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["slow"])
    o.start()
    o.until(lambda: o.of("state") and any(c["step"] == "dev" for c in o.calls()))
    o.tell(kind="stop")
    o.tell(kind="stop")  # and not a second interrupt
    o.process.stdin.close()
    assert o.ended()["code"] == "stopped"
    assert git(o.copy, "log", "-1", "--format=%s", "orylunex/task-1") == "task 1"
    assert not left(o)


def slow_git(tmp_path):
    program = tmp_path / "bin" / "git"
    program.parent.mkdir()
    program.write_text('#!/bin/sh\ncase "$*" in *update-shallow*) sleep 60;; esac\nexec git "$@"\n')
    program.chmod(0o755)
    return program


def test_a_first_copy_is_stopped_and_made_the_next_time(orbit, tmp_path):
    o = orbit({40: [1]})
    o.start(o.text(programs=f'git = "{slow_git(tmp_path)}"'))
    o.until(lambda: o.doing("first-copy") and (o.workspace / "repository.new").exists())
    began = time.monotonic()
    o.tell(kind="stop")
    assert o.ended()["code"] == "stopped" and time.monotonic() - began < 4
    assert not o.copy.exists() and not (o.workspace / "repository.new").exists()
    o.start()
    o.until(lambda: o.world.finished)


def test_after_a_kill_it_goes_on(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["hang"])
    o.start()
    o.until(lambda: any(c["step"] == "dev" for c in o.calls()))
    o.process.kill()
    o.process.wait()
    (o.copy / "refs" / "heads" / "main.lock").touch()
    o.start()
    o.until(lambda: o.world.finished)
    assert o.stop()["code"] == "stopped" and not left(o)


def test_what_a_killed_one_left_is_ended_though_orylunex_does_not_answer(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["hang"])
    o.start()
    o.until(lambda: any(c["step"] == "dev" for c in o.calls()))
    o.process.kill()
    o.process.wait()
    assert left(o)
    o.client.down = True
    o.start()
    assert o.ended()["code"] == "server" and not left(o)


def text_of(o, how):
    return {
        "configuration": 'repository = "/x"\nrepo = "secret-value"\n',
        "programs": o.text().replace(str(o.claude), "/no/such/claude"),
        "copy": o.text().replace(str(o.shop), "/no/such/folder"),
        "base": o.text().replace('"main"', '"trunk"'),
        "unsupported": o.text(),
    }.get(how, o.text())


@pytest.mark.parametrize(
    "how", ["configuration", "programs", "copy", "base", "unsupported", "login", "token", "pm", "server"]
)
def test_why_it_cannot_start_is_a_fixed_code(orbit, shop, how):
    o = orbit({40: [1]})
    if how == "unsupported":
        commit(shop, ".gitattributes", "*.png filter=lfs\n")
    if how == "login":
        (o.fake / "logged-out").touch()
    if how == "token":
        o.client.refused = True
    if how == "server":
        o.client.down = True
    if how == "pm":
        view = o.world.view
        o.world.view = lambda: {k: v for k, v in view().items() if k != "pm"}
    o.start(text_of(o, how))
    said = o.ended()
    assert said["code"] == how, o.all()
    assert not o.calls() and "secret-value" not in o.all()
    if how == "configuration":
        assert {p["key"] for p in said["about"]["problems"]} >= {"repo"}


def test_a_team_ends_when_its_pm_is_gone(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["hang"])
    o.start()
    o.until(lambda: o.doing("running"))
    view = o.world.view
    o.world.view = lambda: {k: v for k, v in view().items() if k != "pm"}
    o.world.paused = True
    assert o.ended()["code"] == "pm"


# ---------------- questions ----------------


def test_a_question_goes_out_and_its_answer_comes_in(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["steer"])
    o.start()
    asked = o.until(lambda: o.of("asks"))[0]
    assert STEERING in asked["title"] and "Do what I say" in asked["shown"] and asked["whole"]
    assert o.until(lambda: next((a["tasks"] for a in o.of("asks") if a["tasks"]), None)) == [1]
    assert not o.world.finished
    o.tell(kind="answer", key=asked["key"], yes=True)
    o.until(lambda: any(c["key"] == asked["key"] for c in o.of("closed")))
    o.until(lambda: o.world.finished)


def test_an_answer_given_while_it_was_off_holds(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["steer"])
    o.start()
    key = o.until(lambda: o.of("asks"))[0]["key"]
    o.stop()
    o.start(answers={key: True})
    o.until(lambda: o.world.finished)
    assert not o.of("asks")


def test_a_value_of_the_environment_is_hidden(orbit, shop):
    o = orbit({40: [1]})
    o.env["REGISTRY_KEY"] = "a-very-private-value"
    commit(shop, "a.txt", "two\n")
    o.shop = shop.rename(shop.with_name("a-very-private-value"))
    o.start(o.text('env = ["REGISTRY_KEY"]').replace(str(o.shop), str(o.shop) + "x"))
    said = o.ended()
    assert said["code"] == "copy" and hidden(said["why"]) and "a-very-private-value" not in o.all()


# ---------------- a team that was there before ----------------


def older(o, **more):
    """The state of a team that worked in the user's repository, with a milestone half done."""
    state = {"version": 2, "tasks": {}, "lead": {}, "base": git(o.shop, "rev-parse", "main")}
    state |= {"repository": str(o.shop), "order": [40], "tips": {}}
    git(o.shop, "branch", "orylunex/m-40", "main")
    git(o.shop, "switch", "-q", "orylunex/m-40")
    state["tips"]["orylunex/m-40"] = commit(o.shop, "done.txt", "done\n")
    git(o.shop, "switch", "-q", "main")
    o.state.parent.mkdir(parents=True)
    o.state.write_text(json.dumps(state | more))
    return state


def test_the_branches_of_an_older_team_are_named_and_brought_over(orbit):
    o = orbit({40: [1]})
    state = older(o)
    o.start()
    said = o.ended()
    assert (said["code"], said["about"]["branches"]) == ("branches", state["tips"])
    git(o.shop, "push", "-q", str(o.copy), "refs/heads/orylunex/*:refs/heads/orylunex/*")
    o.start()
    o.until(lambda: o.world.finished)
    assert not o.of("asks") and o.stop()["code"] == "stopped"
    assert {"done.txt", "task-1.txt"} <= set(git(o.copy, "ls-tree", "--name-only", "orylunex/m-40").split())
    assert json.loads(o.state.read_text())["copy"] == "copy-1"


def test_an_older_team_goes_on_without_what_is_gone(orbit):
    o = orbit({40: [1]})
    tip = older(o)["tips"]["orylunex/m-40"]
    git(o.shop, "branch", "-q", "-D", "orylunex/m-40")
    o.start(decided={"without": {"orylunex/m-40": "0" * 40}})  # said of another loss
    assert o.ended()["code"] == "branches"
    o.start(decided={"without": {"orylunex/m-40": tip}})
    o.until(lambda: o.world.finished)
    assert not o.of("asks")
    o.stop()
    o.start()
    o.until(lambda: o.doing("waiting", "running"))
    assert not o.of("asks")


def test_what_was_decided_of_the_folder_is_not_asked_again_with_the_branches(orbit):
    o = orbit({40: [1]})
    tips = older(o)["tips"]
    o.shop = Path(shutil.copytree(o.shop, o.shop.with_name("moved")))
    o.start(decided={"folder": "same"})
    about = o.ended()["about"]
    assert about == {"branches": tips, "copy": str(o.copy), "folder": "same"}
    o.start(decided={"without": about["branches"], "folder": about["folder"]})
    o.until(lambda: o.doing("waiting", "running"))


def test_a_team_of_a_terminal_is_taken_along_and_no_terminal_goes_on_with_it(orbit):
    o = orbit({40: [1]})
    older(o)
    git(o.shop, "worktree", "prune")
    terminal = o.state.parent.with_name("WEB")
    o.state.parent.rename(terminal)
    o.start()
    assert o.ended()["code"] == "branches"
    assert json.loads((terminal / "state.json").read_text()).get("copy", "") == ""  # it may still go on there
    git(o.shop, "push", "-q", str(o.copy), "refs/heads/orylunex/*:refs/heads/orylunex/*")
    with held(terminal / LOCK):
        o.start()
        assert o.ended()["code"] == "locked"
    o.start()
    o.until(lambda: o.world.finished)
    o.stop()
    assert "done.txt" in git(o.copy, "ls-tree", "--name-only", "orylunex/m-40")
    assert json.loads((terminal / "state.json").read_text())["copy"] == "copy-1"


def test_a_team_of_a_terminal_is_asked_about_when_no_repository_is_named_now(orbit):
    o = orbit({40: [1]})
    older(o)
    o.state.parent.rename(o.state.parent.with_name("WEB"))
    text = f'sandbox = false\n[programs]\nclaude = "{o.claude}"\n'
    o.start(text)
    said = o.ended()
    assert (said["code"], said["about"]["was"], said["about"]["gone"]) == ("folder", str(o.shop), True)
    assert "orbit has no copy of it" in said["why"] and not o.copy.exists()
    o.start(text, decided={"folder": "new"})
    o.until(lambda: o.doing("waiting", "running"))


def test_a_terminal_does_not_begin_beside_a_team_of_the_web(orbit):
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.world.finished)
    o.stop()
    terminal = o.state.parent.with_name("WEB") / "state.json"
    assert json.loads(terminal.read_text())["copy"] == "copy-1"
    # One did all the same, as with the file moved away: its work is not passed over.
    state = json.loads(terminal.read_text()) | {"copy": "", "tips": {"orylunex/m-41": "0" * 40}}
    terminal.write_text(json.dumps(state))
    o.start()
    said = o.ended()
    assert said["code"] == "state" and str(terminal) in said["why"]
    assert json.loads(terminal.read_text())["copy"] == ""


@pytest.mark.parametrize("text", ['{"version": 1}', "{"])
def test_a_team_of_a_terminal_that_cannot_be_read_is_not_passed_over(orbit, text):
    o = orbit({40: [1]})
    terminal = o.state.parent.with_name("WEB") / "state.json"
    terminal.parent.mkdir(parents=True)
    terminal.write_text(text)
    o.start()
    assert o.ended()["code"] == "state"
    assert terminal.read_text() == text and not o.state.exists()


def test_a_finished_milestone_is_named_also_when_the_state_is_lost_or_its_merge_undone(orbit):
    o = orbit({40: [1]})
    shown = o.state.with_name("code.json")

    def named():
        return [m["task"] for m in json.loads(shown.read_text())["milestones"]]

    o.start()
    o.until(lambda: shown.exists() and named() == [40])
    o.stop()
    o.state.unlink()
    shown.write_text("{}")
    o.start()
    o.until(lambda: named() == [40] if "milestones" in shown.read_text() else False)
    o.stop()
    main = git(o.shop, "rev-parse", "main")
    git(o.shop, "fetch", "-q", str(o.copy), "orylunex/m-40")
    git(o.shop, "merge", "-q", "--no-edit", "FETCH_HEAD")
    o.start()
    o.until(lambda: named() == [])
    git(o.shop, "reset", "-q", "--hard", main)
    o.tell(kind="fetch")
    o.until(lambda: named() == [40])


def test_a_finished_milestone_is_named_until_it_is_in_the_base_branch(orbit):
    o = orbit({40: [1]})
    shown = o.state.with_name("code.json")
    o.start()
    o.until(lambda: shown.exists() and json.loads(shown.read_text())["milestones"])
    code = json.loads(shown.read_text())
    [milestone] = code["milestones"]
    tip = git(o.copy, "rev-parse", "orylunex/m-40")
    main = git(o.shop, "rev-parse", "main")
    assert (code["branch"], code["commit"], code["copy"]) == ("main", main, str(o.copy))
    named = {"task": 40, "branch": "orylunex/m-40", "commit": tip, "base": main}
    assert milestone == named | {"ci": [], "held": "", "conflicts": [], "of": []}
    o.stop()
    # As the page says it; then squashed, as many repositories want it.
    git(o.shop, "fetch", "-q", code["copy"], f"+refs/heads/{milestone['branch']}:refs/remotes/orbit/m-40")
    git(o.shop, "merge", "-q", "--squash", tip)
    git(o.shop, "commit", "-q", "-m", "Milestone")
    o.start()
    o.until(lambda: not json.loads(shown.read_text())["milestones"])
    assert not o.of("asks")


def test_a_branch_that_is_behind_is_gone_on_from(orbit):
    o = orbit({40: [1]})
    tip = older(o)["tips"]["orylunex/m-40"]
    o.start()
    assert o.ended()["code"] == "branches"
    git(o.shop, "push", "-q", str(o.copy), "main:refs/heads/orylunex/m-40")
    o.start(decided={"without": {"orylunex/m-40": tip}})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    o.start()
    o.until(lambda: o.world.finished)
    assert not o.of("asks")


def test_a_base_that_was_agreed_to_is_kept_when_the_commit_made_of_it_is_gone(orbit):
    o = orbit({40: [1]})
    seen = git(o.shop, "rev-parse", "main")
    older(o, base="0" * 39 + "1", seen=seen, order=[], tips={})
    commit(o.shop, "new.txt", "nobody agreed to this\n")
    o.start()
    asked = o.until(lambda: o.of("asks"))[0]
    assert asked["title"].startswith("main has new commits")
    o.stop()
    assert json.loads(o.state.read_text())["base"] == seen


def test_an_answer_to_what_is_not_asked_yet_is_kept(orbit):
    o = orbit({40: [1]})
    o.plan(dev=["steer"])
    o.start()
    key = o.until(lambda: o.of("asks"))[0]["key"]
    o.stop()
    o.start()
    o.tell(kind="answer", key=key, yes=True)
    o.tell(kind="answer", key=["not", "a", "text"], yes=True)
    o.tell(kind="may-start", id="none")
    o.until(lambda: o.world.finished)
    assert not o.of("asks") or o.of("closed")[0]["how"] == "allowed"


def test_another_folder_is_asked_about(orbit, shop):
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.world.finished)
    o.stop()
    o.shop = Path(shutil.copytree(shop, shop.with_name("moved")))
    o.start()
    said = o.ended()
    assert (said["code"], said["about"]) == ("folder", {"was": str(shop), "now": str(o.shop), "made": False})
    o.start(decided={"folder": "same"})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    assert git(o.copy, "rev-parse", "orylunex/m-40")
    o.shop = Path(shutil.copytree(shop, shop.with_name("other")))
    o.start(decided={"folder": "new"})
    o.until(lambda: o.doing("waiting", "running"))
    o.stop()
    assert "orylunex/m-40" not in git(o.copy, "for-each-ref")
    aside = [p.name for p in o.workspace.parent.iterdir() if p.name.startswith("3.aside-")]
    assert len(aside) == 1 and list(o.state.parent.glob("state.json.aside-*"))


def test_a_copy_that_was_deleted_is_made_again(orbit):
    o = orbit({40: [1, 2]})
    o.plan(reviewer=["hang"])
    o.start()
    o.until(lambda: any(c["step"] == "reviewer" for c in o.calls()))
    o.process.kill()
    o.process.wait()
    shutil.rmtree(o.copy)
    o.start()
    said = o.ended()
    assert said["code"] == "branches" and any(b.startswith("orylunex/task-") for b in said["about"]["branches"])
    assert list(o.workspace.glob("worktrees.aside-*"))


def test_the_copy_of_another_project_is_put_aside(orbit):
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.world.finished)
    o.stop()
    o.world.add(2, 40, "To do", "act_dev00000")
    o.start(copy="copy-2")
    o.until(lambda: o.doing("waiting", "running"))
    assert list(o.workspace.parent.glob("3.aside-*"))
    assert (o.workspace / "id").read_text().strip() == "copy-2"


def test_two_at_once_are_refused(orbit):
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.doing("waiting", "running"))
    first, o.process = o.process, None
    reader = o.reader
    o.start()
    assert o.ended()["code"] == "locked"
    o.process, o.reader = first, reader
    note = (o.state.parent / "orbit.lock").read_text().split("\n")
    assert note[0].startswith(f"{first.pid} ") and note[1] == "managed"


def test_a_base_branch_that_goes_away_ends_the_team_and_a_new_commit_is_fetched(orbit, shop):
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.world.finished)
    new = commit(shop, "b.txt", "two\n")
    o.tell(kind="fetch")
    o.until(lambda: git(o.copy, "rev-parse", "main") == new)
    git(shop, "branch", "-m", "main", "trunk")
    o.tell(kind="fetch")
    assert o.ended()["code"] == "base"


def test_the_team_and_the_log_know_of_submodules(orbit, shop):
    git(shop, "update-index", "--add", "--cacheinfo", f"160000,{git(shop, 'rev-parse', 'HEAD')},vendored")
    git(shop, "commit", "-q", "-m", "a submodule")
    o = orbit({40: [1]})
    o.start()
    o.until(lambda: o.world.finished)
    assert len([s for s in o.of("said") if "the files of vendored are not there" in s["text"]]) == 1
    assert all("submodules, whose files nobody of the team has: vendored" in c["text"] for c in o.calls()[:2])
    o.stop()


def test_what_it_shows_of_the_code_costs_the_same_for_many_tasks(stage, tmp_path, monkeypatch):
    s = stage({40: [1]})
    s.until(lambda: s.runner.view)
    asked = []
    done = type(s.repo)._done
    monkeypatch.setattr(type(s.repo), "_done", lambda *args, **more: asked.append(args[1]) or done(*args, **more))
    used = []
    for tasks in (1, 30):
        for number in range(100, 100 + tasks):
            s.state.task(number).base = s.state.base
        asked.clear()
        Shown(tmp_path, tmp_path, SimpleNamespace(read_at=tasks)).write(s.runner)
        used.append(len(asked))
    assert used[0] == used[1]
