"""The tasks the agents can do no more on, which wait for a person."""

from datetime import timedelta

import pytest

from orylunex.core.db import Database
from orylunex.team.sessions import SessionNote, SessionRepository, SessionStep

WHY = [SessionStep(1_790_000_000, "failed", "The setup command of the project fails.")]


@pytest.fixture
def web(client):
    return client.post("/api/projects", json={"name": "Web"}).json()["id"]


@pytest.fixture
def bots(client, web):
    def add(name, role):
        body = {"name": name, "projects": [{"project_id": web, "role": role}]}
        return client.post("/api/agents", json=body).json()["agent"]["actor_id"]

    return [add("dev-bot", "pm")]


@pytest.fixture
def task(client, web, bots):
    body = {"title": "Build", "project_id": web, "assignee_id": bots[0]}
    return client.post("/api/tasks", json=body).json()["id"]


@pytest.fixture
def say(tmp_path, web, clock):
    """What a runner says of a session on a task, a minute after what was before."""

    def say(actor, task, state, steps=None, talk="s1"):
        clock.now += timedelta(minutes=1)
        db = Database(tmp_path / "orylunex.db")
        try:
            with db.transaction() as conn:
                SessionRepository.note(conn, SessionNote(talk, actor, web, task, "work", state, steps), clock.now)
        finally:
            db.close()
        clock.now += timedelta(minutes=1)

    return say


@pytest.fixture
def seen(client):
    """The ids of the stuck tasks; the count and the cards say the same."""

    def seen():
        found = [s["task"]["id"] for s in client.get("/api/team/stuck").json()]
        assert sum(c["waiting"] for c in client.get("/api/questions/counts").json()) == len(found)
        assert [s["task_id"] for s in client.get("/api/team/sessions").json() if s["state"] == "stuck"] == found
        return found

    return seen


def test_a_stuck_task_is_listed_with_why_and_counted(client, web, bots, task, say, seen):
    assert seen() == []
    say(bots[0], task, "stuck", WHY)
    assert seen() == [task]
    (one,) = client.get("/api/team/stuck", params={"project": web}).json()
    assert one.pop("since").endswith("+00:00")
    assert one == {
        "task": {"id": task, "title": "Build"},
        "project_id": web,
        "actor": {"id": bots[0], "name": "dev-bot", "kind": "agent"},
        "reason": WHY[0].text,
    }
    assert client.get("/api/questions/counts").json() == [{"project": web, "waiting": 1}]
    assert client.get("/api/team/stuck", params={"project": web + 1}).json() == []
    assert client.get("/api/team/stuck", params={"project": "none"}).status_code == 422


@pytest.mark.parametrize("state", ["done", "failed"])
def test_an_older_runner_gives_no_reason(client, bots, task, say, state):
    say(bots[0], task, "stuck", [SessionStep(1_790_000_000, state, "$ npm test")])
    assert client.get("/api/team/stuck").json()[0]["reason"] is None


@pytest.mark.parametrize("state", ["running", "ended", "failed"])
def test_it_leaves_once_the_agents_go_on(bots, task, say, seen, state):
    say(bots[0], task, "stuck", WHY)
    say(bots[0], task, state)
    assert seen() == []


def test_it_leaves_once_a_person_did_something_and_comes_back_when_stuck_again(client, bots, task, say, seen):
    say(bots[0], task, "stuck", WHY)
    assert client.post(f"/api/tasks/{task}/comments", json={"body": "Use the other one"}).status_code == 201
    assert seen() == []
    say(bots[0], task, "stuck", WHY)
    assert seen() == [task]


def test_what_an_agent_does_does_not_take_it_off(client, bots, task, say, seen, clock):
    say(bots[0], task, "stuck", WHY)
    with client.app.state.db.transaction() as conn:
        conn.execute(
            "INSERT INTO events (task_id, type, changes, created_at, actor_id) VALUES (?, 'commented', '{}', ?, ?)",
            (task, clock.now.isoformat(), bots[0]),
        )
    assert seen() == [task]


def test_a_finished_or_trashed_task_does_not_wait(client, bots, task, say, seen):
    say(bots[0], task, "stuck", WHY)
    with client.app.state.db.transaction() as conn:
        conn.execute("UPDATE tasks SET status = 'done', completed_at = created_at WHERE id = ?", (task,))
    assert seen() == []
    with client.app.state.db.transaction() as conn:
        trashed = "UPDATE tasks SET status = 'open', completed_at = NULL, deleted_at = created_at WHERE id = ?"
        conn.execute(trashed, (task,))
    assert seen() == []


def test_a_task_nobody_has_waits_once(client, bots, task, say, seen):
    with client.app.state.db.transaction() as conn:
        conn.execute("UPDATE tasks SET assignee_id = NULL WHERE id = ?", (task,))
        (had_it,) = conn.execute("SELECT id FROM actors WHERE id <> ? LIMIT 1", (bots[0],)).fetchone()
    say(had_it, task, "stuck", WHY, talk="s0")
    say(bots[0], task, "stuck", WHY)
    assert seen() == [task]
    say(bots[0], task, "ended")
    assert seen() == []
