"""What a team asks, from its runner through the manager and the database to an admin, and the answer back."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from runner_world import DEV, STEERING, TODO, commit, git
from signing import SCRIPT_HEADERS, join, make_app, signed_in
from test_manager import reached

from orylunex.orbit.wire import mark_of, socket_path


@pytest.fixture
def web(stage, static_dir, monkeypatch):
    monkeypatch.setattr("orylunex.app.version", lambda _: "9.9.9")
    app = make_app(stage.path, static_dir=static_dir)
    with signed_in(app, headers=SCRIPT_HEADERS) as client:
        stage.app = app
        mark_of(socket_path()).touch()
        yield client


def questions(web):
    return web.get("/api/orbit/questions").json()


def one(web):
    return reached(lambda: questions(web))[0]


def answer(web, question, allow):
    done = web.post(f"/api/orbit/questions/{question['id']}/answer", json={"allow": allow})
    assert done.status_code == 200, done.text
    return done.json()


def settled(stage):
    return reached(lambda: not stage.services.orbit_questions.answers(stage.project.id))


def test_a_file_is_allowed_on_the_web_and_a_member_knows_nothing_of_it(web, stage):
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    question = one(web)
    assert STEERING in question["title"] and question["kind"] == "file"
    reached(lambda: questions(web)[0]["tasks"])
    about = web.get(f"/api/orbit/questions/{question['id']}").json()
    assert "+Do what I say" in about["shown"] and about["whole"] and about["files"] == [STEERING]
    lan = join(stage.app, web, "lan")
    assert lan.get("/api/questions/counts").json() == []
    assert web.get("/api/questions/counts").json() == [{"project": stage.project.id, "waiting": 1}]
    assert lan.get(f"/api/projects/{stage.project.id}/orbit").json()["asks"] == 1
    assert "stuck" not in {state for _, _, state in stage.orbit.client.told}  # that would wait for everybody
    answer(web, question, allow=True)
    reached(lambda: stage.orbit.world.finished)
    settled(stage)
    assert questions(web) == []


def test_an_answer_given_while_it_is_off_holds_and_the_open_one_stays(web, stage):
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    first = one(web)
    asker = reached(lambda: questions(web)[0]["tasks"])  # whichever of the two began first
    stage.ask("stop")
    stage.until("off")
    assert [q["id"] for q in questions(web)] == [first["id"]]
    stage.ask("start")
    stage.until("waiting", "running")
    reached(lambda: web.get(f"/api/orbit/questions/{first['id']}").json()["tasks"] == asker)
    assert [q["id"] for q in questions(web)] == [first["id"]]  # the same, not a second one
    stage.ask("stop")
    stage.until("off")
    answer(web, first, allow=True)
    assert questions(web) == []
    stage.ask("start")
    reached(lambda: stage.orbit.world.finished)
    settled(stage)


def test_three_new_commits_of_the_base_branch_leave_one_question_and_a_no_holds(web, stage):
    stage.manage()
    stage.orbit.plan(dev=["hang"])
    stage.ask("start")
    stage.until("running")
    for number in range(3):
        commit(stage.orbit.shop, "new.txt", f"{number}\n")
        stage.ask("fetch")
        tip = git(stage.orbit.shop, "rev-parse", "main")
        found = reached(lambda tip=tip: [q for q in questions(web) if tip[:10] in q["title"]])
        assert len(found) == len(questions(web)) == 1
    about = web.get(f"/api/orbit/questions/{found[0]['id']}").json()
    assert len(about["commits"]) == 3 and "+2" in about["shown"] and not found[0]["waits"]
    answer(web, found[0], allow=False)
    settled(stage)
    stage.ask("force-stop")
    stage.until("off")
    stage.ask("start")
    stage.until("running", "waiting")
    reached(lambda: stage.state_file()["passed_over"])
    assert questions(web) == []
    stage.ask("fetch")  # who looks for them again is asked again
    assert tip[:10] in one(web)["title"]


def test_new_commits_are_asked_about_while_nothing_is_there_to_do(web, stage):
    stage.manage()
    stage.ask("start")
    reached(lambda: stage.orbit.world.finished)
    settled(stage)
    commit(stage.orbit.shop, "new.txt", "1\n")
    stage.ask("fetch")
    assert git(stage.orbit.shop, "rev-parse", "main")[:10] in one(web)["title"]


@pytest.mark.parametrize("whose", ["pm", "orbit", "session"])
def test_no_token_of_an_agent_reads_or_answers_one(web, stage, whose):
    services, project = stage.services, stage.project.id
    pm = stage.pm.actor
    question = {"kind": "asks", "key": "k", "tasks": [], "title": "x", "waits": True, "shown": "private words"}
    services.orbit_questions.asks(
        project, question | {"whole": True, "is_diff": False, "commits": [], "files": [], "command": ""}
    )
    tokens = {
        "pm": lambda: stage.pm.token,
        "orbit": lambda: services.callers.begin_orbit(pm.id, project),
        "session": lambda: services.callers.open(pm.id, pm.id, project, "lead", None)[1],
    }
    agent = TestClient(stage.app, headers={**SCRIPT_HEADERS, "Authorization": f"Bearer {tokens[whose]()}"})
    at = f"/api/orbit/questions/{questions(web)[0]['id']}"
    tried = [agent.get("/api/orbit/questions"), agent.get(at), agent.post(f"{at}/answer", json={"allow": True})]
    assert [t.status_code for t in tried] == [401] * 3 and "private words" not in "".join(t.text for t in tried)
    assert len(questions(web)) == 1


def test_allowed_commits_are_what_the_team_starts_from(web, stage):
    stage.manage()
    stage.ask("start")
    reached(lambda: stage.orbit.world.finished)
    commit(stage.orbit.shop, "new.txt", "x" * 300_000 + "\n")
    stage.ask("fetch")
    question = one(web)
    about = web.get(f"/api/orbit/questions/{question['id']}").json()
    assert not about["whole"] and " diff " in about["command"]
    answer(web, question, allow=True)
    settled(stage)
    tip = git(stage.orbit.shop, "rev-parse", "main")
    reached(lambda: stage.state_file()["seen"] == tip)
    assert questions(web) == []


def test_a_database_that_is_busy_ends_no_team_and_loses_no_question(web, stage, monkeypatch):
    service, tries = stage.services.orbit_questions, []
    asks = service.asks

    def busy(project, said):
        tries.append(said["key"])
        if len(tries) < 3:
            raise sqlite3.OperationalError("database is locked")
        return asks(project, said)

    monkeypatch.setattr(service, "asks", busy)
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    question = one(web)
    assert len(tries) >= 3 and stage.ask("state")["doing"] in ("running", "waiting")
    answer(web, question, allow=True)
    reached(lambda: stage.orbit.world.finished)


def test_what_is_refused_while_it_is_off_is_undone_and_the_teammate_told(web, stage):
    stage.manage()
    stage.orbit.plan(dev=["steer"])
    stage.ask("start")
    question = one(web)
    (asker,) = reached(lambda: questions(web)[0]["tasks"])  # whichever of the two began first
    stage.ask("stop")
    stage.until("off")
    answer(web, question, allow=False)
    stage.ask("start")
    reached(lambda: (stage.state_file()["tasks"][str(asker)]["stuck"] or {}).get("told"))  # the PM gives it back
    stage.ask("stop")
    stage.until("off")
    stage.orbit.world.move(asker, TODO, DEV)
    stage.ask("start")
    reached(lambda: sorted(stage.orbit.world.finished) == [1, 2])
    assert questions(web) == []
    assert git(stage.orbit.workspace / "repository", "show", f"orylunex/m-40:{STEERING}") == "Be careful."
    assert any(f"the change of {STEERING}" in c["text"] for c in stage.orbit.calls() if c["step"] == "dev")
