"""The agents' states on the Activity page: `GET
/api/team/presence`, read apart from the activity, with whether work waits for an agent that is not seen."""

from datetime import timedelta

from orylunex.actors.models import actor_ref
from orylunex.core.db import Database
from orylunex.core.sqlfuncs import count_queries
from orylunex.services import build_services
from orylunex.team.models import Presence
from orylunex.team.repository import PresenceRepository
from orylunex.team.sessions import SessionNote, SessionRepository, SessionStep


def note(db, row):
    with db.transaction() as conn:
        PresenceRepository.note(conn, row)


def by_agent(services, project=None):
    return {p.actor_id: p for p in services.team.presence(project)}


def test_each_agent_has_its_state_and_whether_work_waits_for_it(services, db, clock):
    web = services.projects.add("Web", code="WEB")
    dev = services.actors.add_agent("dev-bot", {web.id: "developer"}).actor
    tester = services.actors.add_agent("test-bot", {web.id: "tester"}).actor
    viewer = services.actors.add_agent("look-bot", {web.id: "viewer"}).actor
    now = clock.now
    note(db, Presence(dev.id, now, asked_at=now - timedelta(minutes=2)))
    note(db, Presence(tester.id, now - timedelta(hours=1), asked_at=now - timedelta(hours=1)))
    services.tasks.add("Build", project_id=web.id, assignee_id=tester.id)
    services.tasks.add("Look", project_id=web.id, assignee_id=viewer.id)
    found = by_agent(services)
    assert set(found) == {dev.id, tester.id, viewer.id}  # the agents only, never the person
    assert (found[dev.id].state, found[dev.id].seen_at, found[dev.id].has_work) == ("waiting", now, False)
    assert (found[tester.id].state, found[tester.id].has_work) == ("not_seen", True)
    assert (found[viewer.id].state, found[viewer.id].seen_at, found[viewer.id].has_work) == ("not_seen", None, False)
    assert [found[a.id].seen_minutes for a in (dev, tester, viewer)] == [0, 60, None]
    clock.now += timedelta(minutes=34)
    assert by_agent(services)[dev.id].state == "not_seen"


def test_a_disabled_agent_has_no_work_waiting(services):
    web = services.projects.add("Web", code="WEB")
    dev = services.actors.add_agent("dev-bot", {web.id: "developer"}).actor
    services.tasks.add("Build", project_id=web.id, assignee_id=dev.id)
    assert by_agent(services)[dev.id].has_work is True
    services.actors.set_disabled(dev.public_id, True)
    assert by_agent(services)[dev.id].has_work is False


def test_work_in_a_paused_project_or_another_project_does_not_count(services, clock):
    web = services.projects.add("Web", code="WEB")
    api = services.projects.add("API", code="API")
    dev = services.actors.add_agent("dev-bot", {web.id: "developer", api.id: "developer"}).actor
    services.tasks.add("Build", project_id=api.id, assignee_id=dev.id)
    assert by_agent(services)[dev.id].has_work is True
    assert by_agent(services, web.id)[dev.id].has_work is False
    services.projects.set_agents_paused(api.id, True)
    assert by_agent(services)[dev.id].has_work is False
    other = services.projects.add("Other", code="OTH")
    assert by_agent(services, other.id) == {}


def test_the_states_take_as_many_statements_for_1_and_for_30_agents(services):
    web = services.projects.add("Web", code="WEB")

    def statements(names):
        for name in names:
            agent = services.actors.add_agent(name, {web.id: "developer"}).actor
            services.tasks.add("Build", project_id=web.id, assignee_id=agent.id)
        with count_queries() as count:
            services.team.presence()
        return count.statements

    services.actors.add_agent("pm-bot", {web.id: "pm"})
    assert statements(["dev-0"]) == statements([f"dev-{i}" for i in range(1, 30)])


def test_questions_that_wait_for_the_pm_are_work_for_it(services, db, tmp_path, clock):
    web = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {web.id: "pm"}).actor
    dev = services.actors.add_agent("dev-bot", {web.id: "developer"}).actor
    task = services.tasks.add("Build", project_id=web.id)
    as_dev = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(dev))
    as_dev.questions.ask(task.id, "To the PM?", recipient_id=pm.id)
    assert by_agent(services)[pm.id].has_work is True
    clock.now += timedelta(hours=5)  # it waits for the person now
    assert by_agent(services)[pm.id].has_work is False


def test_the_route_answers_in_utc_and_refuses_a_wrong_query(client, tmp_path, clock):
    project = client.post("/api/projects", json={"name": "Web"}).json()
    agent = client.post(
        "/api/agents", json={"name": "dev-bot", "projects": [{"project_id": project["id"], "role": "developer"}]}
    )
    actor_id = agent.json()["agent"]["actor_id"]
    db = Database(tmp_path / "orylunex.db")
    try:
        note(db, Presence(actor_id, clock.now, asked_at=clock.now))
    finally:
        db.close()
    answer = client.get("/api/team/presence", params={"project": project["id"]})
    assert answer.status_code == 200
    assert answer.json() == [
        {
            "actor_id": actor_id,
            "state": "waiting",
            "seen_at": clock.now.isoformat(),
            "seen_minutes": 0,
            "has_work": False,
        }
    ]
    assert client.get("/api/team/presence").json()[0]["actor_id"] == actor_id
    assert client.get("/api/team/presence", params={"project": "none"}).status_code == 422
    assert client.get("/api/team/presence", params={"other": 1}).status_code == 422


STEPS = [SessionStep(1_790_000_000, "done", "Edit a.py"), SessionStep(1_790_000_001, "running", "$ npm test")]


def test_the_sessions_people_should_know_of(client, tmp_path, clock):
    web = client.post("/api/projects", json={"name": "Web"}).json()["id"]
    body = {"name": "dev-bot", "projects": [{"project_id": web, "role": "developer"}]}
    agent = client.post("/api/agents", json=body).json()["agent"]["actor_id"]
    tasks = [
        client.post("/api/tasks", json={"title": t, "project_id": web, "assignee_id": agent}).json()["id"]
        for t in ("Runs", "Silent", "Stuck", "Over")
    ]
    db = Database(tmp_path / "orylunex.db")
    try:
        with db.transaction() as conn:
            for n, (task, state) in enumerate(zip(tasks, ("running", "running", "stuck", "ended"), strict=True)):
                SessionRepository.note(conn, SessionNote(f"s{n}", agent, web, task, "develop", state), clock.now)
        clock.now += timedelta(minutes=12)
        with db.transaction() as conn:
            SessionRepository.note(
                conn, SessionNote("s0", agent, web, tasks[0], "develop", "running", STEPS), clock.now
            )
    finally:
        db.close()
    found = {s["task_id"]: (s["state"], s["heard"], s["minutes"]) for s in client.get("/api/team/sessions").json()}
    assert found == {tasks[0]: ("running", True, 12), tasks[1]: ("running", False, 12), tasks[2]: ("stuck", True, 12)}
    (first, *others) = client.get("/api/team/sessions").json()
    newest = {"at": "2026-09-21T14:13:21+00:00", "state": "running", "text": "$ npm test"}
    assert (first["id"], first["doing"], others[0]["doing"]) == ("s0", newest, None)
    steps = client.get("/api/team/sessions/s0/steps").json()
    assert [s["text"] for s in steps] == ["Edit a.py", "$ npm test"] and steps[1] == newest
    assert client.get("/api/team/sessions/none/steps").json() == []
    assert client.get("/api/team/presence").json()[0]["state"] == "working"
    for task in tasks[1:]:  # the work moved on
        version = client.get(f"/api/tasks/{task}").json()["version"]
        client.patch(f"/api/tasks/{task}", json={"assignee_id": None, "version": version}).raise_for_status()
    assert [s["task_id"] for s in client.get("/api/team/sessions").json()] == [tasks[0]]
