"""What a runner that opens one session per task asks: /agent/ready; and a session of one task
(the header X-Orylunex-Task)."""

import json
from datetime import date, timedelta

import pytest
from starlette.testclient import TestClient

from orylunex.actors.roster import Wanted
from orylunex.assistant.errors import ToolError
from orylunex.assistant.http import build_app
from orylunex.tasks.models import TaskStatus, TaskType

TALK = "11111111-2222-3333-4444-555555555555"
MILESTONE = {"type": TaskType.MILESTONE, "due": date(2027, 3, 1)}


@pytest.fixture
def ready():
    """The answer of `ready` for the agent of a `connect` call."""
    return lambda call, project="WK": json.loads(
        call.gateway.session(call.credentials).ask("ready", {"project": project})
    )


@pytest.fixture
def scoped():
    """Calls a tool in a session that works on one task."""

    def make(call, task_id):
        def run(tool, **arguments):
            session = call.gateway.session(call.credentials)
            session.scope = task_id
            return json.loads(session.call(tool, arguments))

        return run

    return make


@pytest.fixture
def milestone(add, services):
    def make(title, *tasks, due="2027-03-01"):
        made = add(title, type=TaskType.MILESTONE, due=date.fromisoformat(due))
        for task in tasks:
            services.dependencies.add(made.id, task.id)
        return made

    return make


def turn_of(answer, task):
    return next(t["turn"] for t in answer["tasks"] if t["id"] == task.id)


def finish(services, task):
    return services.tasks.update(task.id, status=TaskStatus.DONE)


# ---------------- a task of an agent ----------------


def test_the_tasks_are_those_has_work_counts(ready, agent, add, services, milestone):
    mine = agent.agent.id
    low, high = add("Low", assignee_id=mine, priority="low"), add("High", assignee_id=mine, priority="high")
    blocker = add("Blocker")
    blocked = add("Blocked", assignee_id=mine)
    services.dependencies.add(blocked.id, blocker.id)
    goal = milestone("M1", high)
    answer = ready(agent)
    assert [(t["id"], t["milestone"]) for t in answer["tasks"]] == [(high.id, goal.id), (low.id, None)]
    assert agent("has_work")["actionable"] == 2
    assert answer["actor"] == mine and answer["paused"] is False and "pm" not in answer
    before = answer["cursor"]
    finish(services, blocker)  # it comes into the list, and nobody gave it anything new
    after = ready(agent)
    assert blocked.id in [t["id"] for t in after["tasks"]] and after["cursor"] != before


def test_turn_moves_with_what_others_give_the_agent_only(ready, agent, connect, add, services, last_question):
    task = add("Build", assignee_id=agent.agent.id)
    lead = connect("developer", name="lead-bot", gateway=None)
    turns = [turn_of(ready(agent), task)]
    agent("add_comment", id=task.id, body="Mine")
    lead("add_comment", id=task.id, body="Another agent's")
    version = agent("get_task", id=task.id)["version"]
    agent("update_tasks", tasks=[{"id": task.id, "version": version, "status": "in_progress"}])
    assert turn_of(ready(agent), task) == turns[0]
    services.comments.add(task.id, "A person's")
    turns.append(turn_of(ready(agent), task))
    agent("ask_human", id=task.id, question="Which?")
    assert ready(agent)["tasks"] == []  # it waits for its own question
    services.questions.answer(last_question(), "This one")
    turns.append(turn_of(ready(agent), task))
    services.tasks.update(task.id, assignee_id=lead.agent.id)
    services.tasks.update(task.id, assignee_id=agent.agent.id)
    turns.append(turn_of(ready(agent), task))
    assert turns == sorted(set(turns))


def test_a_pause_changes_paused_only(ready, agent, add, services, work):
    add("Build", assignee_id=agent.agent.id)
    before = ready(agent)
    services.projects.set_agents_paused(work.id, True)
    after = ready(agent)
    assert after.pop("paused") is True and before.pop("paused") is False
    assert after.pop("cursor") != before.pop("cursor")
    assert after == before


def test_changes_left_moves_no_cursor(ready, agent, add):
    other = add("Other")
    before = ready(agent)
    agent("add_comment", id=other.id, body="Seen")
    after = ready(agent)
    assert (before["changes_left"], after["changes_left"]) == (200, 199)
    assert before["cursor"] == after["cursor"]


# ---------------- milestones ----------------


def test_milestones_name_their_open_tasks_and_what_these_wait_for(ready, agent, add, services, milestone):
    mine = agent.agent.id
    done, asked, blocked, pending = (add(t, assignee_id=mine) for t in ("Done", "Asked", "Blocked", "Pending"))
    services.dependencies.add(blocked.id, asked.id)
    later = milestone("Later", due="2027-06-01")
    first = milestone("First", done, asked, blocked, pending)
    services.dependencies.add(later.id, first.id)  # a milestone is no task of another one
    finish(services, done)
    services.tasks.update(pending.id, status=TaskStatus.PENDING)
    agent("ask_human", id=asked.id, question="Which?")
    found = ready(agent)["milestones"]
    assert [(m["id"], m["tasks"]) for m in found] == [(first.id, 4), (later.id, 0)]
    assert {t["id"]: t["waits"] for t in found[0]["open"]} == {
        asked.id: "question",
        blocked.id: "blocker",
        pending.id: "pending",
    }


def test_a_task_of_two_milestones_is_loose_and_one_of_a_far_milestone_is_counted(
    ready, agent, add, milestone, monkeypatch
):
    mine = agent.agent.id
    both, alone, far = (add(t, assignee_id=mine) for t in ("Both", "Alone", "Far"))
    add("Nobody's")
    milestone("A", both, due="2027-02-01")
    milestone("B", both, due="2027-02-02")
    milestone("C", far, due="2027-02-03")
    assert ready(agent)["loose_left_out"] == 0
    monkeypatch.setattr("orylunex.team.ready.MAX_MILESTONES", 2)
    answer = ready(agent)
    assert [t["id"] for t in answer["loose"]] == [both.id, alone.id]
    assert answer["loose_left_out"] == 1  # Far is open, and shown nowhere
    monkeypatch.setattr("orylunex.team.ready.MAX_LOOSE", 1)
    assert ready(agent)["loose_left_out"] == 2


def test_a_begun_task_nobody_has_any_more_is_still_told(ready, do, agent, add, services):
    """Named nowhere, it would look finished, and its session would be ended."""
    ann = do("set_team", project="WK", team=[{"name": "ann", "about": "Codes", "model": "sonnet"}])["team"][0]["id"]
    task = add("Quick fix", assignee_id=ann)
    say = {"id": TALK, "project": "WK", "actor": ann, "task": task.id, "step": "work", "state": "running"}
    do.gateway.session(do.credentials).ask("session", say)
    services.tasks.update(task.id, assignee_id=None)
    add("Nobody's, and nobody began it")
    answer = ready(agent)
    assert [(t["id"], t["assignee"]) for t in answer["loose"]] == [(task.id, None)]
    assert answer["loose_left_out"] == 0


def test_an_open_task_tells_when_a_person_last_did_something_on_it(ready, agent, add, services, milestone):
    """What frees a task that only a person can free: no agent's own doing counts."""
    task = add("Build", assignee_id=agent.agent.id)
    milestone("M1", task)

    def person():
        return ready(agent)["milestones"][0]["open"][0]["person"]

    begun = person()
    agent("add_comment", id=task.id, body="Mine")
    version = agent("get_task", id=task.id)["version"]
    agent("update_tasks", tasks=[{"id": task.id, "version": version, "status": "in_progress"}])
    assert person() == begun > 0
    comment = services.comments.add(task.id, "A person's")
    assert person() == comment.id > begun


def test_only_statuses_in_progress_can_be_the_one_that_merges(ready, agent, services, work):
    kept = {s.name for s in services.projects.statuses(work.id) if s.category == "in_progress"}
    assert set(ready(agent)["statuses"]) == kept


def test_nothing_of_another_project_is_named(ready, connect, services, work, add):
    secret = services.projects.add("Secret", color="blue", code="ZU")
    dev = connect("developer", name="dev-bot")
    task = add("Build", assignee_id=dev.agent.id)
    goal = services.tasks.add("Hidden", project_id=secret.id, **MILESTONE)
    services.dependencies.add(goal.id, task.id)
    answer = ready(dev)
    assert answer["tasks"][0]["milestone"] is None and answer["milestones"] == []
    with pytest.raises(ToolError, match="Project ZU not found"):
        ready(dev, "ZU")
    # Whoever a person gave a task is told by id, also from outside the project.
    stranger = services.actors.add_agent("stranger", {secret.id: "developer"}).actor
    theirs = add("Theirs", assignee_id=stranger.id)
    assert {"id": theirs.id, "assignee": stranger.id}.items() <= ready(dev)["loose"][-1].items()


# ---------------- the PM ----------------


def test_the_pm_is_told_what_came_to_it_and_dealing_with_it_moves_no_turn(ready, do, agent, add, services):
    me = do.agent.id
    task = add("Accept", assignee_id=me)
    first = ready(do)
    assert first["tasks"] == [] and first["pm"]["turn"] > 0 and first["pm"]["held"] == 1
    do("my_work")
    assert ready(do)["cursor"] == first["cursor"]
    services.comments.add(task.id, "Look at the colours")
    second = ready(do)["pm"]
    assert second["turn"] > first["pm"]["turn"]
    version = do("get_task", id=task.id)["version"]
    do("update_tasks", tasks=[{"id": task.id, "version": version, "assignee_id": agent.agent.id}])
    after = ready(do)["pm"]
    assert (after["turn"], after["activity"], after["held"]) == (second["turn"], second["activity"], 0)
    services.tasks.delete(task.id)  # by a person: news, and it gives the PM nothing
    assert ready(do)["pm"]["turn"] == second["turn"]
    assert ready(do)["pm"]["activity"] > second["activity"]


def test_a_task_the_pm_was_made_the_owner_of_still_counts_once_handed_on(ready, do, agent, add, services):
    task = add("Made for the PM", assignee_id=do.agent.id)
    turn = ready(do)["pm"]["turn"]
    services.tasks.update(task.id, assignee_id=agent.agent.id)
    assert ready(do)["pm"]["turn"] == turn


def test_a_question_and_a_mention_start_the_pm(ready, do, agent, add, services, clock):
    task = add("Build", assignee_id=agent.agent.id)
    turns = [ready(do)["pm"]["turn"]]
    agent("ask_human", id=task.id, question="Which?")
    asked = ready(do)["pm"]
    assert asked["held"] == 1
    turns.append(asked["turn"])
    clock.now += timedelta(hours=5)  # it waits for the people now: nothing new for the PM
    later = ready(do)["pm"]
    assert (later["turn"], later["activity"], later["held"]) == (asked["turn"], asked["activity"], 0)
    agent("add_comment", id=task.id, body=f"@{do.agent.id} please look")
    turns.append(ready(do)["pm"]["turn"])
    assert turns == sorted(set(turns))


def test_handover_is_a_milestone_whose_tasks_are_finished_until_the_pm_asks(
    ready, do, add, services, milestone, last_question
):
    task = add("Last one", assignee_id=do.agent.id)
    goal = milestone("M1", task)
    milestone("Empty")
    assert ready(do)["pm"]["handover"] == []
    version = do("get_task", id=task.id)["version"]
    do("update_tasks", tasks=[{"id": task.id, "version": version, "status": "done"}])  # by the PM itself
    assert ready(do)["pm"]["handover"] == [goal.id]
    do("ask_human", id=goal.id, question="May it go in?")
    assert ready(do)["pm"]["handover"] == []
    turn = ready(do)["pm"]["turn"]
    services.questions.answer(last_question(), "Yes")
    answered = ready(do)["pm"]
    assert answered["handover"] == [goal.id] and answered["turn"] > turn


def test_unassigned_work_is_held_by_the_pm(ready, do, add):
    add("Nobody's")
    assert ready(do)["pm"]["held"] == 1


# ---------------- the routes ----------------


@pytest.fixture
def client(services, work, gateway_of, clock):
    gateway = gateway_of()

    def agent(name, role="developer"):
        made = services.actors.add_agent(name, {work.id: role})
        return made.actor, {"x-orylunex-agent": made.actor.public_id, "authorization": f"Bearer {made.token}"}

    with TestClient(build_app(gateway, frozenset({"localhost"}), clock=clock), base_url="http://localhost") as found:
        found.agent = agent
        yield found


def rpc(client, headers, method, **params):
    response = client.post(
        "/mcp",
        headers={**headers, "accept": "application/json, text/event-stream", "content-type": "application/json"},
        content=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}),
    )
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_the_ready_route_answers_and_refuses(client, add, services):
    actor, dev = client.agent("dev-bot")
    _, viewer = client.agent("eyes", "viewer")
    add("Build", assignee_id=actor.id)
    found = client.get("/agent/ready?project=wk", headers=dev)
    assert found.status_code == 200 and len(found.json()["tasks"]) == 1
    codes = {
        path: client.get(f"/agent/ready{path}", headers=dev).status_code
        for path in ("", "?project=ZU", "?project=%20", "?project=WK&project=WK", "?project=WK&x=1")
    }
    assert list(codes.values()) == [400, 404, 400, 400, 400]
    assert client.get("/agent/ready?project=ZU", headers=dev).json() == {"error": "not found"}
    assert client.get("/agent/ready?project=WK", headers=viewer).status_code == 403
    assert client.get("/agent/ready?project=ZU", headers=viewer).status_code == 404
    assert client.get("/agent/ready?project=WK").status_code == 401
    # An idle agent of a runner reads "waiting", as one whose loop asks.
    assert next(p.state for p in services.team.presence() if p.actor_id == actor.id) == "waiting"


def test_a_viewer_runs_nothing_and_a_wrong_session_is_400(client, add, services):
    viewer, eyes = client.agent("eyes", "viewer")
    pm_actor, pm = client.agent("pm-bot", "pm")
    task = add("Look", assignee_id=viewer.id)
    about = {"project": "WK", "actor": pm_actor.id, "task": None, "step": "lead", "state": "running"}

    def put(given, **changes):
        return client.put(f"/agent/sessions/{TALK}", headers=given, json=about | changes).status_code

    assert client.get(f"/agent/notes?task={task.id}&after=0", headers=eyes).status_code == 403
    assert put(eyes) == 403 and put(eyes, project="ZU") == 404
    assert next(p.state for p in services.team.presence() if p.actor_id == viewer.id) != "working"
    wrong = [{"task": task.id}, {"step": "work"}, {"step": "develop"}, {"step": "deputy"}, {"actor": None}]
    assert [put(pm, **changes) for changes in wrong] == [400] * 5  # not a failure of Orylunex
    deep = client.put(f"/agent/sessions/{TALK}", headers=pm, content='{"a":' + "[" * 200_000)
    assert deep.status_code == 400
    assert put(pm) == 204


def test_the_sessions_and_notes_of_a_team_are_its_pms(client, add, services, work):
    pm_actor, pm = client.agent("pm-bot", "pm")
    dev_actor, dev = client.agent("dev-bot")
    ann = services.roster.set_team(work.id, [Wanted(None, "ann", None, "Codes", "sonnet")]).team[0].id
    task, other = add("Build", assignee_id=ann), add("Other", assignee_id=dev_actor.id)
    about = {"project": "WK", "actor": ann, "task": task.id, "step": "work", "state": "running"}

    def put(given, talk=TALK, **changes):
        # The answer comes first, and it is noted after it: 404 shows in what is kept.
        client.put(f"/agent/sessions/{talk}", headers=given, json=about | changes)
        return [(s.actor_id, s.task_id) for s, _, _ in services.team.shown_sessions()]

    refused = [
        put(dev),
        put(dev, actor=dev_actor.id, task=other.id),  # an agent with a token of its own is no teammate
        put(pm, actor=dev_actor.id, task=other.id),
        put(pm, actor=ann, task=None, step="lead"),
        put(pm, actor=pm_actor.id),
    ]
    assert refused == [[]] * 5
    assert put(pm) == [(ann, task.id)]
    assert next(p.state for p in services.team.presence() if p.actor_id == ann) == "working"
    event = services.comments.add(task.id, "Use blue")

    def notes(given, about=task):
        return client.get(f"/agent/notes?task={about.id}&after=0", headers=given)

    assert [n["event"] for n in notes(pm).json()["notes"]] == [event.id]
    mine = add("The PM's own", assignee_id=pm_actor.id)
    assert [notes(dev).status_code, notes(pm, mine).status_code] == [404, 404]


def test_the_internal_tools_are_no_tools_of_an_agent(client):
    _, dev = client.agent("dev-bot")
    assert not {"ready", "session", "left_unmerged"} & {t["name"] for t in rpc(client, dev, "tools/list")["tools"]}
    refused = rpc(client, dev, "tools/call", name="ready", arguments={"project": "WK"})
    assert refused["isError"] and refused["content"][0]["text"] == "There is no tool named ready"


# ---------------- a session of one task ----------------


def test_the_header_limits_a_request_and_no_other(client, add):
    actor, dev = client.agent("dev-bot")
    mine, other = add("Mine", assignee_id=actor.id), add("Other")
    one = {**dev, "x-orylunex-task": str(mine.id)}

    def comment(headers, task):
        return rpc(client, headers, "tools/call", name="add_comment", arguments={"id": task.id, "body": "Hi"})

    assert not comment(one, mine).get("isError")
    text = comment(one, other)["content"][0]["text"]
    assert text == f"Nothing was changed. This session works on task {mine.id} only."
    assert not comment(dev, other).get("isError")
    names = {t["name"]: t["description"] for t in rpc(client, one, "tools/list")["tools"]}
    assert {"get_task", "get_brief", "update_tasks", "add_comment", "attach_text", "ask_human"} <= set(names)
    assert not {"my_work", "has_work", "claim_task", "release_task", "create_tasks", "link_tasks"} & set(names)
    assert not [n for n, description in names.items() if "my_work" in description]
    assert rpc(client, one, "prompts/list")["prompts"] == []
    for wrong in ("0", "x", "12,13", "-1", "9" * 30):
        assert client.get("/agent/ready?project=WK", headers={**dev, "x-orylunex-task": wrong}).status_code == 400
    assert client.get("/agent/ready?project=WK", headers={"x-orylunex-task": "x"}).status_code == 401


def test_every_write_on_another_task_is_refused(scoped, agent, add, stored):
    mine, other = add("Mine", assignee_id=agent.agent.id), add("Other")
    call = scoped(agent, mine.id)
    before = stored()
    for tool, arguments in {
        "update_tasks": {
            "tasks": [
                {"id": mine.id, "version": 1, "priority": "low"},
                {"id": other.id, "version": 1, "priority": "low"},
            ]
        },
        "add_comment": {"id": other.id, "body": "Hi"},
        "attach_text": {"id": other.id, "filename": "a.txt", "content": "x"},
        "ask_human": {"id": other.id, "question": "Which?"},
        "claim_task": {"id": other.id, "version": 1},
        "my_work": {},
    }.items():
        with pytest.raises(ToolError, match=f"This session works on task {mine.id} only"):
            call(tool, **arguments)
    assert stored() == before
    assert call("get_task", id=other.id)["title"] == "Other"  # it reads the others


def test_a_session_reads_the_comments_of_its_task_in_full_people_first(scoped, agent, add, services):
    task = add("Long", assignee_id=agent.agent.id)
    services.comments.add(task.id, "A person's")
    for i in range(6):
        agent("add_comment", id=task.id, body=str(i) * 9_000)
    call = scoped(agent, task.id)
    first = call("get_task", id=task.id)
    assert [c["body"][:10] for c in first["comments"]] == ["A person's"] + [str(i) * 10 for i in (5, 4, 3, 2)]
    assert len(first["comments"][1]["body"]) == 9_000
    assert (first["comments_left_out"], first["comments_next_offset"]) == (2, 5)
    rest = call("get_task", id=task.id, comments_offset=5)
    assert [c["body"][0] for c in rest["comments"]] == ["1", "0"] and "comments_next_offset" not in rest
    plain = agent("get_task", id=task.id)  # any other session: the newest 5, cut, and the next ones on request
    assert len(plain["comments"]) == 5 and len(plain["comments"][0]["body"]) == 2_001
    assert plain["comments_next_offset"] == 5
    assert agent("get_task", id=task.id, comments_offset=5)["comments"][-1]["body"] == "A person's"


# ---------------- handing over ----------------


def test_a_new_status_without_a_new_assignee_is_warned_about(agent, connect, add, services, work):
    items = [
        {"name": s.name, "color": s.color, "category": s.category, "id": s.id}
        for s in services.projects.statuses(work.id)
    ]
    items.append({"name": "Review", "color": "violet", "category": "in_progress"})
    services.projects.set_statuses(work.id, None, items)
    review = next(s for s in services.projects.statuses(work.id) if s.name == "Review")
    lead = connect("developer", name="lead-bot")
    task = add("Build", assignee_id=agent.agent.id)

    def update(**changes):
        version = agent("get_task", id=task.id)["version"]
        return agent("update_tasks", tasks=[{"id": task.id, "version": version, **changes}]).get("warnings")

    assert update(status="in_progress") is None  # it begins
    assert update(status_id=review.id) == [f"Task {task.id} is still yours: nobody else was woken."]
    assert update(priority="high") is None
    assert update(status="in_progress", assignee_id=lead.agent.id) is None


def test_no_work_is_given_to_an_agent_that_cannot_do_it(do, connect, add, services):
    task = add("Build")
    eyes = connect("viewer", name="eyes").agent
    gone = connect("developer", name="gone").agent
    services.actors.set_disabled(gone.public_id, True)
    for actor in (eyes, gone):
        with pytest.raises(ToolError, match=f"Actor {actor.id} cannot be given work"):
            do("update_tasks", tasks=[{"id": task.id, "version": 1, "assignee_id": actor.id}])
        with pytest.raises(ToolError, match="cannot be given work"):
            do("create_tasks", project="WK", tasks=[{"title": "New", "assignee_id": actor.id}])
