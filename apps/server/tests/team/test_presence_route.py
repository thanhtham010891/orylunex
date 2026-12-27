"""The agents' states on the Activity page: `GET
/api/team/presence`, read apart from the activity, with whether work waits for an agent that is not seen."""

from datetime import timedelta

from teammates import add_teammate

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
    api = services.projects.add("API", code="API")  # it has no PM, whose runner would ask for them
    dev = services.actors.add_agent("dev-bot", {web.id: "pm"}).actor
    mate = add_teammate(db, services, "test-bot", api.id)
    idle = add_teammate(db, services, "look-bot", api.id)
    now = clock.now
    note(db, Presence(dev.id, now, asked_at=now - timedelta(minutes=2)))
    note(db, Presence(mate.id, now - timedelta(hours=1), asked_at=now - timedelta(hours=1)))
    services.tasks.add("Build", project_id=api.id, assignee_id=mate.id)
    found = by_agent(services)
    assert set(found) == {dev.id, mate.id, idle.id}  # the agents only, never the person
    assert (found[dev.id].state, found[dev.id].seen_at, found[dev.id].has_work) == ("waiting", now, False)
    assert (found[mate.id].state, found[mate.id].has_work) == ("not_seen", True)
    assert (found[idle.id].state, found[idle.id].seen_at, found[idle.id].has_work) == ("not_seen", None, False)
    assert [found[a.id].seen_minutes for a in (dev, mate, idle)] == [0, 60, None]
    clock.now += timedelta(minutes=34)
    assert by_agent(services)[dev.id].state == "not_seen"


def test_a_teammate_works_while_its_session_runs_and_then_waits_with_its_pm(services, db, clock):
    """It called a tool a minute ago, as an agent run by hand would have, but its session has ended."""
    web = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {web.id: "pm"}).actor
    ann = add_teammate(db, services, "ann", web.id)
    task = services.tasks.add("Build", project_id=web.id, assignee_id=ann.id)

    def said(state):
        with db.transaction() as conn:
            at = SessionNote("s1", ann.id, web.id, task.id, "work", state)
            SessionRepository.note(conn, at, clock.now)

    said("running")
    note(db, Presence(ann.id, clock.now, tool_at=clock.now))
    assert by_agent(services)[ann.id].state == "working"
    said("ended")
    assert by_agent(services)[ann.id].state == "not_seen"  # no runner asks
    note(db, Presence(pm.id, clock.now, asked_at=clock.now))
    assert by_agent(services, web.id)[ann.id].state == "waiting"
    clock.now += timedelta(minutes=16)
    assert by_agent(services)[ann.id].state == "not_seen"


def test_a_disabled_agent_has_no_work_waiting(services, db):
    web = services.projects.add("Web", code="WEB")
    dev = add_teammate(db, services, "dev-bot", web.id)
    services.tasks.add("Build", project_id=web.id, assignee_id=dev.id)
    assert by_agent(services)[dev.id].has_work is True
    services.actors.set_disabled(dev.public_id, True)
    assert by_agent(services)[dev.id].has_work is False


def test_a_disabled_teammate_does_not_wait_with_its_pm(services, db, clock):
    web = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {web.id: "pm"}).actor
    ann = add_teammate(db, services, "ann", web.id)
    note(db, Presence(pm.id, clock.now, asked_at=clock.now))
    assert by_agent(services)[ann.id].state == "waiting"
    services.actors.set_disabled(ann.public_id, True)
    assert by_agent(services)[ann.id].state == "not_seen"


def test_work_in_a_paused_project_or_another_project_does_not_count(services, db, clock):
    web = services.projects.add("Web", code="WEB")
    api = services.projects.add("API", code="API")
    dev = add_teammate(db, services, "dev-bot", web.id, api.id)
    services.tasks.add("Build", project_id=api.id, assignee_id=dev.id)
    assert by_agent(services)[dev.id].has_work is True
    assert by_agent(services, web.id)[dev.id].has_work is False
    services.projects.set_agents_paused(api.id, True)
    assert by_agent(services)[dev.id].has_work is False
    other = services.projects.add("Other", code="OTH")
    assert by_agent(services, other.id) == {}


def test_the_states_take_as_many_statements_for_1_and_for_30_agents(services, db):
    web = services.projects.add("Web", code="WEB")

    def statements(names):
        for name in names:
            agent = add_teammate(db, services, name, web.id)
            services.tasks.add("Build", project_id=web.id, assignee_id=agent.id)
        with count_queries() as count:
            services.team.presence()
        return count.statements

    services.actors.add_agent("pm-bot", {web.id: "pm"})
    assert statements(["dev-0"]) == statements([f"dev-{i}" for i in range(1, 30)])


def test_questions_that_wait_for_the_pm_are_work_for_it(services, db, tmp_path, clock):
    web = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {web.id: "pm"}).actor
    dev = add_teammate(db, services, "dev-bot", web.id)
    task = services.tasks.add("Build", project_id=web.id)
    as_dev = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(dev))
    as_dev.questions.ask(task.id, "To the PM?", recipient_id=pm.id)
    assert by_agent(services)[pm.id].has_work is True
    clock.now += timedelta(hours=5)  # it waits for the person now
    assert by_agent(services)[pm.id].has_work is False


def test_the_route_answers_in_utc_and_refuses_a_wrong_query(client, tmp_path, clock):
    project = client.post("/api/projects", json={"name": "Web"}).json()
    agent = client.post(
        "/api/agents", json={"name": "dev-bot", "projects": [{"project_id": project["id"], "role": "pm"}]}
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
    body = {"name": "dev-bot", "projects": [{"project_id": web, "role": "pm"}]}
    agent = client.post("/api/agents", json=body).json()["agent"]["actor_id"]
    tasks = [
        client.post("/api/tasks", json={"title": t, "project_id": web, "assignee_id": agent}).json()["id"]
        for t in ("Runs", "Silent", "Stuck", "Over")
    ]
    db = Database(tmp_path / "orylunex.db")
    try:
        with db.transaction() as conn:
            for n, (task, state) in enumerate(zip(tasks, ("running", "running", "stuck", "ended"), strict=True)):
                SessionRepository.note(conn, SessionNote(f"s{n}", agent, web, task, "work", state), clock.now)
        clock.now += timedelta(minutes=12)
        with db.transaction() as conn:
            SessionRepository.note(conn, SessionNote("s0", agent, web, tasks[0], "work", "running", STEPS), clock.now)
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
