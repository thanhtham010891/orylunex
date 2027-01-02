"""The log of an orbit, from the button to what an admin reads of it."""

import sqlite3
from importlib.metadata import version

import pytest
from runner_world import commit
from signing import SCRIPT_HEADERS, join, make_app, signed_in
from test_manager import reached

from orylunex.core.acting import acting
from orylunex.manager.diary import Diary
from orylunex.orbit.journal import FOLDER, page, runs
from orylunex.orbit.wire import mark_of, socket_path


def kept(stage):
    return runs(stage.folder / FOLDER, stage.services.orbit.copy_of(stage.project.id))


def lines(stage, run=0, **more):
    found, copy = kept(stage), stage.services.orbit.copy_of(stage.project.id)
    folder = stage.folder / FOLDER
    return page(folder, found[run]["id"], copy, most=1000, **more)["lines"] if len(found) > run else []


def said(stage, **more):
    return "\n".join(f"{x.get('who', '')}|{x.get('task', '')}|{x['text']}" for x in lines(stage, **more))


def test_a_run_from_its_start_to_its_end(stage):
    stage.manage()
    stage.ask("start")
    reached(lambda: "dev|1|ended" in said(stage))
    stage.ask("fetch")
    stage.ask("stop")
    stage.until("off")
    log = said(stage)
    order = ["Me||starts", "||checks the login of Claude Code", "pm.web||starts", "dev|1|starts", "dev|1|ended"]
    order += ["Me||asks for new commits", "Me||stops it", "||stopped"]
    assert [log.index(words) for words in order] == sorted(log.index(words) for words in order), log
    assert "oryl_" not in log and not lines(stage, errors=True)
    assert [run["by"] for run in kept(stage)] == ["Me"]


def test_each_press_of_start_is_a_run_and_a_restart_too(stage):
    stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    stage.ask("start")  # it is on already
    stage.ask("restart")
    reached(lambda: len(kept(stage)) == 2)
    assert said(stage, run=1).endswith("||stopped")


def test_the_service_starts_again_and_nobody_pressed(stage):
    manager = stage.manage()
    stage.ask("start")
    stage.until("running", "waiting")
    manager.close()
    stage.managers[-1][1].close()
    stage.manage()
    reached(lambda: len(kept(stage)) == 2)
    assert kept(stage)[0]["by"] == "" and "as the service was started" in said(stage)


def test_a_start_that_fails_says_why_and_what_to_do(stage):
    stage.manage()
    stage.configure(stage.orbit.text().replace('"main"', '"nowhere"'))
    stage.ask("start")
    stage.until("off")
    reached(lambda: lines(stage, errors=True))
    (last,) = lines(stage, errors=True)
    assert last["text"].startswith("stopped: ") and "nowhere" in last["text"]


def test_a_setup_that_fails_is_followed_to_its_cause_without_what_it_printed(stage):
    commit(stage.orbit.shop, "package.json", "{}")
    commit(stage.orbit.shop, "prepare.sh", "echo very-private\nexit 3\n")
    stage.configure(stage.orbit.text('setup = "sh prepare.sh"\nsetup_runs_scripts = true'))
    stage.manage()
    stage.ask("start")
    reached(lambda: lines(stage, errors=True))
    wrong = lines(stage, errors=True)[0]
    assert "ended with 3" in wrong["text"] and ".setup.log" in wrong["text"]
    assert "very-private" not in str(lines(stage))


@pytest.fixture
def web(stage, static_dir):
    app = make_app(stage.path, static_dir=static_dir)
    with signed_in(app, headers=SCRIPT_HEADERS) as client:
        stage.app = app
        yield client


def test_an_admin_reads_it_over_http_also_without_the_service(web, stage):
    at = f"/api/projects/{stage.project.id}/orbit/log"
    assert web.get(at).json() == []
    manager = stage.manage(version=version("orylunex"))
    mark_of(socket_path()).touch()
    web.post(f"/api/projects/{stage.project.id}/orbit/start", json={})
    reached(lambda: "dev|1|ended" in said(stage))
    manager.close()
    (run,) = web.get(at).json()
    found = web.get(f"{at}/{run['id']}").json()
    assert found["lines"][0]["text"] == "starts" and found["lines"][-1]["text"] == "stopped"
    assert {x["task"] for x in web.get(f"{at}/{run['id']}?task=1").json()["lines"]} == {1}
    assert web.get(f"{at}/{run['id']}?errors=true").json()["lines"] == []
    assert web.get(f"{at}/{run['id']}?after={found['end']}").json()["lines"] == []


def test_nobody_else_reads_it_and_a_name_leads_nowhere_else(web, stage):
    at = f"/api/projects/{stage.project.id}/orbit/log"
    for name in ("20260101-000000-000000", "..%2Fstate", "code"):
        assert web.get(f"{at}/{name}").status_code in (404, 422)
    assert web.get("/api/projects/999/orbit/log").status_code == 404
    ann = join(stage.app, web, "ann")
    assert ann.get(at).status_code == 403 and ann.get(f"{at}/20260101-000000-000000").status_code == 403


def test_what_it_asks_and_the_answer_are_in_it(stage):
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    (question,) = reached(lambda: stage.services.orbit_questions.open(stage.project.id))
    reached(lambda: "||asks: " in said(stage))
    stage.services.orbit_questions.answer(question.id, allow=True)
    stage.ask("answered")
    reached(lambda: "allowed: " in said(stage))
    assert [x.get("then") for x in lines(stage) if x["text"].startswith("asks: ")] == [
        "Answer it under Waiting for you"
    ]


def test_it_says_who_answered_and_a_new_run_what_still_waits(stage):
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    (question,) = reached(lambda: stage.services.orbit_questions.open(stage.project.id))
    reached(lambda: "||asks: " in said(stage))
    stage.ask("stop")
    stage.until("off")
    stage.ask("start")
    reached(lambda: len(kept(stage)) == 2 and "||asks: " in said(stage))
    with acting(stage.admin):
        stage.services.orbit_questions.answer(question.id, allow=True)
    stage.ask("answered")
    reached(lambda: "Me||allowed: " in said(stage))


def test_a_database_nobody_can_write_in_leaves_no_run_without_a_log(stage, monkeypatch):
    real, broken = stage.services.orbit.stopped_by_itself, [1]

    def stopped(*args):
        if broken:
            broken.pop()
            raise sqlite3.OperationalError("database is locked")
        real(*args)

    monkeypatch.setattr(stage.services.orbit, "stopped_by_itself", stopped)
    stage.configure(stage.orbit.text().replace('"main"', '"nowhere"'))
    stage.manage()
    stage.ask("start")
    reached(lambda: stage.wanted().reason)
    reached(lambda: any(x["text"].startswith("stopped: ") for x in lines(stage)))
    assert not broken and len(kept(stage)) == 1
    # Its reason is written down later, and nothing starts again for that.
    assert not any("started again in" in x.get("then", "") for x in lines(stage))
    assert "nowhere" in lines(stage)[-1]["text"] and stage.wanted().reason == "base"


def test_what_goes_wrong_before_a_run_is_in_it(tmp_path):
    diary = Diary(tmp_path)
    diary.left("could not be ended: process 1")
    diary.begins("Me", "a1")
    (run,) = runs(tmp_path / FOLDER, "a1")
    found = page(tmp_path / FOLDER, run["id"], "a1")["lines"]
    assert [x["text"] for x in found] == ["starts", "could not be ended: process 1"]
