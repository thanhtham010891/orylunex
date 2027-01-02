"""The JSON API of proposals: people read them and decide. The call runs in the web process, as its proposer's."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from orylunex.agents import agent_features
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.assistant.policy import SharedPolicy
from orylunex.services import build_services

GOAL = {"ref": "m", "title": "Beta", "type": "milestone", "due": "2026-12-21", "description": "Long"}


@pytest.fixture
def pm(client, tmp_path, files_dir, clock):
    """The PM of WK, connected as `orylunex mcp` connects it: with a database connection of its own."""
    base = build_services(client.app.state.db, files_dir, clock=clock)
    project = base.projects.add("Work", code="WK")
    made = base.actors.add_agent("pm-bot", {project.id: "pm"})
    gateway = AgentGateway(SharedPolicy(tmp_path / "orylunex.db"), 200, agent_features(files_dir, clock))
    credentials = Credentials(made.actor.public_id, made.token)

    def call(tool, **arguments):
        return json.loads(gateway.session(credentials).call(tool, arguments))

    call.project, call.id = project.id, made.actor.id
    yield call
    gateway.close()


@pytest.fixture
def held(client, pm, add_task):
    old = add_task(client, "Old", project_id=pm.project, assignee_id=pm.id)
    tasks = [{"ref": "a", "title": "A", "due": "2026-12-18", "blocked_by": [old["id"]]}, {**GOAL, "blocked_by": ["a"]}]
    return pm("create_plan", project="WK", tasks=tasks, why="The Brief asks for it")["proposal"], old


def test_the_waiting_ones_and_what_one_would_change(client, pm, held):
    proposal, old = held
    [listed] = client.get("/api/proposals").json()
    assert (listed["id"], listed["state"], listed["waits_for"]) == (proposal, "waits_person", "a person")
    assert (listed["proposer"]["name"], listed["why"]) == ("pm-bot", "The Brief asks for it")
    assert listed["tasks"] == [{"id": old["id"], "title": "Old"}]
    for query, count in ((f"project={pm.project}", 1), ("project=99", 0), (f"task={old['id']}", 1), ("task=99", 0)):
        assert len(client.get(f"/api/proposals?{query}").json()) == count
    one = client.get(f"/api/proposals/{proposal}").json()
    assert [(c["act"], c["new"], c["blocked_by"], c["blocked_by_new"]) for c in one["changes"]] == [
        ("make", 1, None, None),
        ("make", 2, None, None),
        ("link", 1, old["id"], None),
        ("link", 2, None, 1),
    ]
    assert {"name": "due", "before": None, "after": "2026-12-21"} in one["changes"][1]["fields"]
    assert one["plan"]["last_due_date"] == "2026-12-21"
    assert (one["problem"], one["texts"], one["earlier"]) == (None, [], [])
    assert len(client.get("/api/tasks").json()) == 1  # reading it saved nothing


def test_approve_makes_the_changes_as_the_proposer(client, pm, held):
    proposal, _ = held
    answer = client.post(f"/api/proposals/{proposal}/approve")
    assert (answer.status_code, answer.json()["state"], answer.json()["decided_by"]["name"]) == (200, "applied", "Me")
    beta = next(t for t in client.get("/api/tasks").json() if t["title"] == "Beta")
    events = client.get(f"/api/tasks/{beta['id']}/history").json()
    assert "created" in {e["type"] for e in events} and {e["actor"]["id"] for e in events} == {pm.id}
    assert client.get("/api/proposals").json() == []
    again = client.post(f"/api/proposals/{proposal}/approve")
    assert (again.status_code, again.json()["code"]) == (409, "already_decided")


def test_a_change_of_a_page_names_it_apart_from_the_tasks(client, pm):
    words = client.post(f"/api/projects/{pm.project}/wiki", json={"title": "Words"}).json()
    page = client.post(f"/api/projects/{pm.project}/wiki", json={"title": "Stage", "text": "One row"}).json()
    held = pm("write_page", page=page["id"], version=1, text="Two rows", below=words["id"], why="It moved")["proposal"]
    [listed] = client.get(f"/api/proposals?task={page['id']}").json()
    named = [{"id": page["id"], "title": "Stage"}, {"id": words["id"], "title": "Words"}]
    assert (listed["id"], listed["tasks"], listed["pages"]) == (held, [], named)
    [change] = client.get(f"/api/proposals/{held}").json()["changes"]
    assert (change["act"], change["task"], change["page"], change["title"]) == (
        "change_page",
        None,
        page["id"],
        "Stage",
    )
    assert change["fields"] == [
        {"name": "text", "before": "One row", "after": "Two rows"},
        {"name": "below", "before": None, "after": "Words"},
    ]
    assert client.post(f"/api/proposals/{held}/approve").json()["state"] == "applied"
    now = client.get(f"/api/wiki/{page['id']}").json()
    assert (now["text"], now["parent_id"], now["confirmed_by"]["name"]) == ("Two rows", words["id"], "Me")


def test_a_proposal_still_names_the_pages_it_trashed(client, pm):
    wiki = f"/api/projects/{pm.project}/wiki"
    inside, top = (client.post(wiki, json={"title": title}).json()["id"] for title in ("Backups", "Server"))
    client.put(f"/api/wiki/{inside}/place", json={"parent_id": top})
    held = pm("trash_page", page=top, version=1, why="Old")["proposal"]
    named = [{"id": top, "title": "Server"}, {"id": inside, "title": "Backups"}]
    assert client.get(f"/api/proposals/{held}").json()["pages"] == named
    client.post(f"/api/proposals/{held}/approve")
    assert client.get(f"/api/proposals/{held}").json()["pages"] == named


def test_approve_takes_a_note_its_proposer_reads(client, pm, held):
    url = f"/api/proposals/{held[0]}/approve"
    assert client.post(url, json={"note": "x" * 2_001}).status_code == 422
    assert client.post(url, json={"reason": "Go on"}).status_code == 422
    answer = client.post(url, json={"note": " Next time, one milestone\n"}).json()
    assert (answer["state"], answer["reason"]) == ("applied", "Next time, one milestone")
    [mine] = pm("my_work")["proposals"]
    assert (mine["state"], mine["reason"]) == ("applied", "Next time, one milestone")


@pytest.mark.parametrize("body", [{}, {"note": ""}, {"note": "  "}])
def test_a_blank_note_is_none(client, pm, held, body):
    answer = client.post(f"/api/proposals/{held[0]}/approve", json=body).json()
    assert (answer["state"], answer["reason"]) == ("applied", "")
    assert "reason" not in pm("my_work")["proposals"][0]


def test_send_back_needs_a_reason(client, pm, held):
    proposal, _ = held
    assert client.post(f"/api/proposals/{proposal}/send-back", json={"reason": " "}).status_code == 422
    answer = client.post(f"/api/proposals/{proposal}/send-back", json={"reason": "Smaller, please"}).json()
    assert (answer["state"], answer["reason"]) == ("sent_back", "Smaller, please")
    assert client.get("/api/proposals/99").status_code == 404


def test_a_paused_project_answers_409_and_it_waits_on(client, pm, held):
    proposal, _ = held
    build_services(client.app.state.db, "unused").projects.set_agents_paused(pm.project, True)
    answer = client.post(f"/api/proposals/{proposal}/approve")
    assert (answer.status_code, answer.json()["code"]) == (409, "agents_paused")
    assert client.get("/api/proposals").json()[0]["state"] == "waits_person"


def test_two_people_decide_at_once_and_one_wins(client, held):
    proposal, _ = held
    calls = [("approve", {}), ("send-back", {"json": {"reason": "No"}})] * 3
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda c: client.post(f"/api/proposals/{proposal}/{c[0]}", **c[1]).status_code, calls))
    assert sorted(answers) == [200, 409, 409, 409, 409, 409]
    made = [t for t in client.get("/api/tasks").json() if t["title"] == "Beta"]
    assert len(made) == (client.get(f"/api/proposals/{proposal}").json()["state"] == "applied")


def test_what_waits_for_a_person_is_counted_with_the_questions(client, pm, held, add_task):
    def counts():
        return {c["project"]: c["waiting"] for c in client.get("/api/questions/counts").json()}

    proposal, old = held
    assert counts() == {pm.project: 1}
    pm("ask_human", id=old["id"], question="Which one?")
    assert [p["id"] for p in client.get("/api/proposals?person=true").json()] == [proposal]
    asked = client.get(f"/api/questions?project={pm.project}").headers["X-Total-Count"]
    assert counts() == {pm.project: 1 + int(asked)}
    with client.app.state.db.transaction() as conn:
        conn.execute("UPDATE proposals SET state = 'waits_merge' WHERE id = ?", (proposal,))
    assert client.get("/api/proposals?person=true").json() == []
    assert len(client.get("/api/proposals").json()) == 1
    assert counts().get(pm.project, 0) == int(asked)
