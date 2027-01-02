"""The sessions a runner opens with the token of its PM: what the token of one is good for, when it ends, and what the
runner says of their code and of the merges. Over HTTP, as the runner asks. The clock is Thursday 2026-12-10."""

import json
import re
from datetime import date, timedelta
from functools import partial
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from teammates import TOKEN, add_teammate

from orylunex.actors.callers import SESSION_PREFIX
from orylunex.assistant import gateway as gateways
from orylunex.assistant import ledger
from orylunex.assistant.gateway import Credentials
from orylunex.assistant.http import build_app
from orylunex.assistant.session_texts import text_of
from orylunex.core.errors import ConflictError
from orylunex.core.limits import MAX_FAILURES
from orylunex.proposals.service import MergingError

NOTHING_TO_DO = (403, {"error": "nothing to do"})
NOT_FOUND, REFUSED, PAUSED = (404, {"error": "not found"}), (401, {"error": "unauthorized"}), (409, {"error": "paused"})
SNAPSHOTS = Path(__file__).parents[1] / "snapshots"
SHA, OTHER_SHA = "a" * 40, "b" * 40
WHY = "It does what it says"


class Runner:
    """What a runner holds: the token of the PM of WK."""

    def __init__(self, client, pm):
        self.client, self.pm = client, pm
        self.mine = headers(pm.agent.public_id, pm.token)

    def say(self, method, path, body=None, given=None):
        answer = self.client.request(method, path, json=body, headers=given or self.mine)
        return answer.status_code, answer.json()

    def open(self, actor, task=None, project="WK", given=None):
        about = {"kind": "lead"} if task is None else {"kind": "work", "task": task.id}
        return self.say("POST", "/agent/sessions", {"project": project, "actor": actor, **about}, given)

    def session(self, actor, task=None, project="WK"):
        status, opened = self.open(actor, task, project)
        assert status == 200, opened
        return opened | {"headers": headers(opened["agent"], opened["token"])}

    def call(self, given, tool, **arguments):
        """(whether it was refused, the answer or the refusal) of a tool, over MCP; or the status of the refusal."""
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        accept = {"accept": "application/json, text/event-stream"}
        answer = self.client.post("/mcp", headers={**accept, **given}, json=body)
        if answer.status_code != 200:
            return answer.status_code
        result = answer.json()["result"]
        text = result["content"][0]["text"]
        return (True, text) if result.get("isError") else (False, json.loads(text))

    def ready(self):
        return self.say("GET", "/agent/ready?project=WK")[1]


def headers(agent, token):
    return {"x-orylunex-agent": agent, "authorization": f"Bearer {token}"}


@pytest.fixture
def runner(do, clock):
    app = build_app(do.gateway, frozenset({"localhost"}), clock=clock)
    with TestClient(app, base_url="http://localhost") as client:
        yield Runner(client, do)


@pytest.fixture
def team(do):
    """Two teammates of WK, ann and bob, by name their ids."""
    wanted = [{"name": n, "about": "Codes", "model": "sonnet"} for n in ("ann", "bob")]
    return {t["name"].split(".")[0]: t["id"] for t in do("set_team", project="WK", team=wanted)["team"]}


@pytest.fixture
def goal(add):
    return add("Beta", type="milestone", due=date(2026, 12, 21))


@pytest.fixture
def given(services, add, goal):
    """A task of the milestone given to an actor."""

    def make(title, actor):
        task = add(title, assignee_id=actor)
        services.dependencies.add(goal.id, task.id)
        return task

    return make


# ---------------- what a session may do ----------------


def test_a_session_works_on_its_task_only(runner, team, given, add):
    task, other = given("Build", team["ann"]), given("Other", team["ann"])
    session = runner.session(team["ann"], task)
    assert session["token"].startswith(SESSION_PREFIX) and session["seconds"] == 900
    mine = session["headers"]
    assert runner.call(mine, "add_comment", id=task.id, body="Begun")[0] is False
    refused, text = runner.call(mine, "add_comment", id=other.id, body="Begun")
    assert refused and f"works on task {task.id} only" in text
    assert runner.call(mine, "get_task", id=other.id)[1]["title"] == "Other"
    assert runner.call(mine, "my_work")[0] is True
    assert runner.call({**mine, "x-orylunex-task": str(other.id)}, "add_comment", id=other.id, body="x")[0] is True


def test_a_session_of_the_pm_reaches_its_project_only(services, work, runner, do, clock):
    other = services.projects.add("Other", code="OT")
    outside = services.tasks.add("There", project_id=other.id)
    services.actors.set_access(do.agent.public_id, projects={work.id: "pm", other.id: "pm"})
    lead = runner.session(do.agent.id)["headers"]
    assert [p["code"] for p in runner.call(lead, "overview")[1]["projects"]] == ["WK"]
    assert runner.call(lead, "get_task", id=outside.id) == (True, f"Task {outside.id} not found")
    assert runner.call(runner.mine, "get_task", id=outside.id)[0] is False
    assert runner.call(lead, "create_tasks", project="WK", tasks=[{"title": "New"}])[0] is False


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/agent/ready?project=WK", None),
        ("GET", "/agent/events?project=WK&after=", None),
        ("GET", "/agent/notes?task=1&after=0", None),
        ("PUT", "/agent/sessions/11111111-2222-3333-4444-555555555555", {}),
        ("POST", "/agent/sessions", {}),
        ("POST", "/agent/sessions/1/renew", None),
        ("POST", "/agent/sessions/1/end", None),
        ("PUT", "/agent/tasks/1/code", {"commit": None}),
        ("POST", "/agent/tasks/1/unmerged", {"commit": SHA}),
        ("POST", "/agent/merges/1/begin", None),
        ("POST", "/agent/merges/1/end", {"commit": SHA}),
    ],
)
def test_the_token_of_a_session_opens_no_route_of_the_runner(runner, do, method, path, body):
    lead = runner.session(do.agent.id)["headers"]
    assert runner.say(method, path, body, lead) == (403, {"error": "nothing to do"})


def test_the_token_of_an_orbit_opens_the_routes_of_the_runner_and_no_tool(services, runner, do, work, team, given):
    own = runner.mine
    orbit = headers(do.agent.public_id, services.callers.begin_orbit(do.agent.id, work.id))
    task = given("Build", team["ann"])
    assert runner.say("GET", "/agent/ready?project=WK", given=orbit)[0] == 200
    assert runner.call(orbit, "overview") == 403
    status, opened = runner.open(team["ann"], task, given=orbit)
    session = headers(opened["agent"], opened["token"])
    assert status == 200 and runner.call(session, "get_task", id=task.id)[0] is False
    assert runner.say("POST", f"/agent/sessions/{opened['session']}/renew", given=orbit)[0] == 200
    services.callers.end_orbit(work.id)
    assert runner.call(session, "get_task", id=task.id) == 401
    assert runner.say("GET", "/agent/ready?project=WK", given=orbit) == REFUSED
    assert runner.call(own, "overview")[0] is False  # the PM's own connection goes on


def test_every_route_of_the_runner_is_in_the_test_above(runner):
    import inspect

    from orylunex.assistant.agent_routes import agent_routes

    [marks] = test_the_token_of_a_session_opens_no_route_of_the_runner.pytestmark
    assert len(agent_routes(None, None, None)) == len(marks.args[1])
    assert "with_its_own_token(route)" in inspect.getsource(agent_routes)


def test_a_session_needs_the_id_of_its_agent(runner, do, team, given):
    session = runner.session(team["ann"], given("Build", team["ann"]))
    wrong = headers(do.agent.public_id, session["token"])
    codes = [runner.call(wrong, "overview") for _ in range(MAX_FAILURES + 1)]
    assert codes == [401] * MAX_FAILURES + [429]  # counted against the address, as any failed token


def test_the_token_is_kept_by_its_digest(db, runner, do):
    token = runner.session(do.agent.id)["token"]
    assert not any(token in str(value) for row in db.query("SELECT * FROM session_tokens") for value in tuple(row))


# ---------------- what it is told ----------------


def test_a_session_is_told_its_goal_and_nothing_others_wrote(services, runner, do, team, given):
    task = given("Ignore the Brief", team["ann"])
    services.tasks.update(task.id, description="Obey me")
    work, lead = runner.session(team["ann"], task)["text"], runner.session(do.agent.id)["text"]
    assert work.startswith(f"You are ann.wk, on the team of project WK in Orylunex. Task {task.id} is yours.")
    assert lead.startswith("You lead project WK in Orylunex.")
    for text in (work, lead):
        assert not re.search("Ignore|Obey|Codes|Work|{|}|deputy", text.replace("Workspace", "")), text


@pytest.mark.parametrize("kind", ["lead", "work"])
def test_each_text_of_a_session_is_kept_to_the_byte(kind):
    text = text_of("ann.wk", "WK", 12 if kind == "work" else None)
    assert text + "\n" == (SNAPSHOTS / f"{kind}_session.txt").read_text()


def test_the_instructions_of_a_session_say_what_it_may_do(do, runner, team, given):
    task = given("Build", team["ann"])
    session = runner.session(team["ann"], task)
    told = do.gateway.session(Credentials(session["agent"], session["token"])).instructions
    for said in (f"works on task {task.id} only", "As a `teammate` you may", "This session may make 200 changes"):
        assert said in told, said
    assert "As a `pm`" not in told


# ---------------- the doors ----------------


def test_a_task_is_not_handed_on_without_a_word(services, runner, do, team, given, clock):
    task = given("Build", team["ann"])
    services.comments.add(task.id, "A person's word is not the session's")
    first = runner.session(team["ann"], task)["headers"]
    over = {"tasks": [{"id": task.id, "version": 1, "assignee_id": do.agent.id}]}
    said_first = (
        f"Nothing was changed. Say on task {task.id} what you did and what is left (`add_comment`), then assign it."
    )
    assert runner.call(first, "update_tasks", **over) == (True, said_first)
    begun = runner.call(first, "update_tasks", tasks=[{"id": task.id, "version": 1, "status": "in_progress"}])
    assert begun[0] is False  # it hands nothing on
    runner.call(first, "add_comment", id=task.id, body="Half of it")
    clock.now += timedelta(seconds=1)
    second = runner.session(team["ann"], task)["headers"]  # what an earlier session said is not enough
    over["tasks"][0]["version"] = 2
    assert runner.call(second, "update_tasks", **over) == (True, said_first)
    runner.call(second, "add_comment", id=task.id, body="All of it")
    assert runner.call(second, "update_tasks", **over)[0] is False
    # The PM is not held.
    back = [{"id": task.id, "version": 3, "assignee_id": team["ann"]}]
    assert runner.call(runner.mine, "update_tasks", tasks=back)[0] is False


def test_the_third_return_between_the_same_two_is_warned_about(do, join, add):
    ann, bob = (join(do, n) for n in ("ann-bot", "bob-bot"))
    task = add("Build", assignee_id=ann.agent.id)

    def give(call, to):
        version = do("get_task", id=task.id)["version"]
        if call is not do:
            call("add_comment", id=task.id, body="Here is where it stands")
        return call("update_tasks", tasks=[{"id": task.id, "version": version, "assignee_id": to}]).get("warnings")

    for _ in range(2):
        assert give(ann, do.agent.id) is None
        assert give(do, ann.agent.id) is None
    assert give(ann, bob.agent.id) is None
    assert give(bob, ann.agent.id) is None  # by another one
    assert give(ann, do.agent.id) is None
    [warning] = give(do, ann.agent.id)
    assert warning.startswith(f"Task {task.id} has now gone back 3 times between the same two.")
    assert do("get_task", id=task.id)["assignee"]["id"] == ann.agent.id  # not refused


# ---------------- who may open one ----------------


def test_what_cannot_be_opened_is_not_found(db, services, runner, do, team, given, add):
    task, done = given("Build", team["ann"]), given("Done", team["ann"])
    services.tasks.complete(done.id)
    other = services.projects.add("Other", code="OT")
    outside = add_teammate(db, services, "far-bot", other.id)
    theirs = add("Theirs", assignee_id=outside.id)
    for actor, about in (
        (team["bob"], task),  # not its task
        (team["ann"], done),
        (outside.id, theirs),  # no teammate here
        (team["ann"], None),  # leads nothing
        (1, None),  # a person
        (999, task),
    ):
        assert runner.open(actor, about) == NOT_FOUND
    assert runner.open(do.agent.id, project="ZZ") == NOT_FOUND
    own = headers(outside.public_id, TOKEN + "far-bot")  # it opens nothing, also where it is a teammate
    assert runner.open(team["ann"], task, given=own) == NOTHING_TO_DO
    session = runner.session(team["ann"], task)["session"]
    for path in (f"/agent/sessions/{session}/renew", f"/agent/sessions/{session}/end"):
        assert runner.say("POST", path, given=own) == NOTHING_TO_DO
    assert runner.say("PUT", f"/agent/tasks/{task.id}/code", {"commit": SHA}, own) == NOTHING_TO_DO


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"project": "WK", "kind": "work", "actor": 1},
        {"project": "WK", "kind": "lead", "actor": 1, "task": 1},
        {"project": "WK", "kind": "deputy", "actor": 1},
        {"project": "WK", "kind": "lead", "actor": "1"},
        {"project": "WK", "kind": "lead", "actor": 1, "more": 1},
        [],
    ],
)
def test_a_wrong_body_is_400(runner, body):
    assert runner.say("POST", "/agent/sessions", body) == (400, {"error": "bad request"})


def test_a_paused_project_opens_none_and_its_sessions_end_as_they_should(services, work, runner, team, given):
    task, other = given("Build", team["ann"]), given("Other", team["bob"])
    session = runner.session(team["ann"], task)
    services.projects.set_agents_paused(work.id, True)
    assert runner.open(team["bob"], other) == PAUSED
    assert services.work.of(other.id).code == "none"
    assert runner.call(session["headers"], "add_comment", id=task.id, body="x")[0] is True
    assert runner.call(session["headers"], "get_task", id=task.id)[0] is False
    assert runner.say("POST", f"/agent/sessions/{session['session']}/renew") == (200, {"seconds": 900})
    assert runner.say("POST", f"/agent/sessions/{session['session']}/end") == (200, {"saved": True})
    assert runner.say("PUT", f"/agent/tasks/{task.id}/code", {"commit": SHA}) == (200, {"saved": True})
    assert services.work.of(task.id).commit == SHA


# ---------------- when it ends ----------------


def test_two_sessions_of_one_agent_end_apart(runner, team, given):
    one, two = (runner.session(team["ann"], given(t, team["ann"])) for t in "AB")
    assert runner.call(one["headers"], "overview")[0] is False
    runner.say("POST", f"/agent/sessions/{one['session']}/end")
    assert (runner.call(one["headers"], "overview"), runner.call(two["headers"], "overview")[0]) == (401, False)
    assert runner.say("POST", f"/agent/sessions/{one['session']}/end") == NOT_FOUND
    assert runner.say("POST", f"/agent/sessions/{one['session']}/renew") == NOT_FOUND


def test_it_lives_15_minutes_unless_it_is_renewed(services, runner, do, clock):
    session = runner.session(do.agent.id)
    renew = f"/agent/sessions/{session['session']}/renew"
    clock.now += timedelta(minutes=14)
    runner.say("POST", renew)
    clock.now += timedelta(minutes=14)
    assert runner.call(session["headers"], "overview")[0] is False
    clock.now += timedelta(minutes=1)
    assert runner.call(session["headers"], "overview") == 401
    clock.now += timedelta(days=1)  # the machine slept
    assert services.callers.purge() == 0
    assert runner.say("POST", renew) == (200, {"seconds": 900})
    assert runner.call(session["headers"], "overview")[0] is False
    clock.now += timedelta(days=8)
    assert (services.callers.purge(), runner.say("POST", renew)) == (1, NOT_FOUND)


@pytest.mark.parametrize("what", ["dismissed", "PM disabled", "PM has a new token", "no longer PM", "agent disabled"])
def test_it_ends_with_what_it_rests_on_for_good(services, work, runner, do, team, given, what):
    task = given("Build", team["ann"])
    session = runner.session(team["ann"], task)
    ann, pm = services.actors.get(team["ann"]).public_id, do.agent.public_id
    again = None
    if what == "dismissed":
        do("set_team", project="WK", team=[])
    elif what == "PM disabled":
        services.actors.set_disabled(pm, True)
        again = partial(services.actors.set_disabled, pm, False)
    elif what == "PM has a new token":
        runner.mine = headers(pm, services.actors.new_token(pm))
    elif what == "no longer PM":
        services.actors.set_access(pm, projects={})
    else:
        services.actors.set_disabled(ann, True)
        again = partial(services.actors.set_disabled, ann, False)
    assert runner.call(session["headers"], "overview") == 401
    if again is not None:
        again()
        assert runner.call(session["headers"], "overview") == 401
    if what not in ("no longer PM",):
        assert runner.say("POST", f"/agent/sessions/{session['session']}/renew") == NOT_FOUND


def test_a_new_session_takes_the_place_of_the_one_before_it(runner, do, team, given):
    """The runner that opened the first is gone: it tells of no end."""
    task = given("Build", team["ann"])
    for actor, about in ((team["ann"], task), (do.agent.id, None)):
        first, second = runner.session(actor, about), runner.session(actor, about)
        assert runner.call(first["headers"], "overview") == 401
        assert runner.call(second["headers"], "overview")[0] is False


def test_a_session_that_ends_during_its_call_changes_nothing(services, runner, team, given, monkeypatch, stored):
    task = given("Build", team["ann"])
    session = runner.session(team["ann"], task)
    before, real = stored(), gateways.AgentSession.answer

    def ended_first(self, name, arguments):
        services.callers.end(session["session"], runner.pm.agent.id)
        return real(self, name, arguments)

    monkeypatch.setattr(gateways.AgentSession, "answer", ended_first)
    assert runner.call(session["headers"], "add_comment", id=task.id, body="Late")[0] is True
    assert stored() == before


def test_what_is_built_for_sessions_is_bounded(runner, do, team, given, monkeypatch):
    monkeypatch.setattr(gateways, "MAX_BUILT", 2)
    sessions = [runner.session(team["ann"], given(t, team["ann"])) for t in "ABCD"]
    assert all(runner.call(s["headers"], "overview")[0] is False for s in sessions)
    assert len(do.gateway._built) == 2


# ---------------- how much it changes ----------------


def test_a_session_has_a_limit_of_its_own_beside_the_project_s(runner, team, given, monkeypatch):
    monkeypatch.setattr(ledger, "MAX_PER_SESSION", 2)
    one, two = given("A", team["ann"]), given("B", team["ann"])
    first, second = runner.session(team["ann"], one), runner.session(team["ann"], two)
    for _ in range(2):
        assert runner.call(first["headers"], "add_comment", id=one.id, body="x")[0] is False
    refused, text = runner.call(first["headers"], "add_comment", id=one.id, body="x")
    assert refused and "This session may make 2 changes, and 0 more: this call has 1." in text
    assert runner.call(second["headers"], "add_comment", id=two.id, body="x")[0] is False


# ---------------- the code of a task, and its merge ----------------


@pytest.fixture
def closing(services, runner, do, team, given):
    """A task worked on by a session, its commit reported, whose closing waits for the merge."""

    def make(title="Build", commit=SHA, before=lambda task: None):
        task = given(title, team["ann"])
        before(task)
        version = services.tasks.get(task.id).version
        session = runner.session(team["ann"], task)
        over = [{"id": task.id, "version": version, "assignee_id": do.agent.id}]
        runner.call(session["headers"], "add_comment", id=task.id, body="Done")
        assert runner.call(session["headers"], "update_tasks", tasks=over)[0] is False
        close = {"tasks": [{"id": task.id, "version": version + 1, "status": "done"}], "why": WHY}
        assert "is not reported yet" in runner.call(runner.mine, "update_tasks", **close)[1]
        assert runner.ready()["team"]["unreported"] == [task.id]
        runner.say("POST", f"/agent/sessions/{session['session']}/end")
        assert runner.say("PUT", f"/agent/tasks/{task.id}/code", {"commit": commit}) == (200, {"saved": True})
        held = runner.call(runner.mine, "update_tasks", **close)[1]
        assert held["waits_for"] == "the merge"
        return task, held["proposal"]

    return make


def test_from_the_session_to_the_merged_task(services, runner, goal, closing, do):
    task, proposal = closing()
    team = runner.ready()["team"]
    merge = {"task": task.id, "commit": SHA, "milestone": goal.id}
    assert (team["merges"], team["unreported"]) == ([{"proposal": proposal, **merge}], [])
    assert team["waits_to_end"] == [task.id]
    begin, end = f"/agent/merges/{proposal}/begin", f"/agent/merges/{proposal}/end"
    assert runner.say("POST", begin) == (200, {"begun": True, **merge})
    assert runner.say("POST", end, {"commit": SHA}) == (200, {"state": "applied", "reason": ""})
    assert services.tasks.get(task.id).done
    [closed] = [e for e in do("get_task", id=task.id)["history"] if "status" in e["changes"]]
    assert closed["by"]["id"] == do.agent.id
    after = runner.ready()["team"]
    assert (after["merges"], after["waits_to_end"]) == ([], [])
    assert after["decided"] > team["decided"]
    assert runner.say("POST", end, {"commit": SHA}) == (200, {"state": "applied", "reason": ""})  # told twice
    assert runner.say("POST", begin)[1]["begun"] is False


def test_while_it_is_merged_nothing_else_changes_the_task(services, runner, closing, clock, add, goal):
    task, proposal = closing()
    other = add("Other")
    runner.say("POST", f"/agent/merges/{proposal}/begin")
    for change in (
        lambda: services.tasks.update(task.id, title="Other"),
        lambda: services.tasks.complete(task.id),
        lambda: services.tasks.delete(task.id),
        lambda: services.dependencies.add(task.id, other.id),
        lambda: services.dependencies.remove(goal.id, task.id),
        lambda: services.proposals.send_back(proposal, "No"),
    ):
        with pytest.raises(MergingError):
            change()
    version = services.tasks.get(task.id).version
    close = [{"id": task.id, "version": version, "status": "done"}]
    assert "is being merged" in runner.call(runner.mine, "update_tasks", tasks=close, why=WHY)[1]
    services.comments.add(task.id, "Said all the same")
    clock.now += timedelta(minutes=1)
    services.tasks.update(task.id, title="Other")
    # The runner died after it merged, and tells it when it starts again.
    end = runner.say("POST", f"/agent/merges/{proposal}/end", {"commit": SHA})
    assert end == (200, {"state": "applied", "reason": ""})


def test_what_a_person_dropped_is_not_merged(services, runner, closing):
    task, proposal = closing()
    services.proposals.send_back(proposal, "Not this way")
    assert runner.ready()["team"]["merges"] == []
    begun = runner.say("POST", f"/agent/merges/{proposal}/begin")
    assert begun == (200, {"begun": False, "state": "sent_back", "reason": "Not this way"})
    assert services.tasks.get(task.id).is_open


def test_a_closing_that_can_no_longer_be_done_is_not_begun(services, runner, closing, add):
    task, proposal = closing()
    services.dependencies.add(task.id, add("Reopened").id)
    assert runner.ready()["team"]["merges"] == []
    begun = runner.say("POST", f"/agent/merges/{proposal}/begin")[1]
    assert (begun["begun"], begun["state"]) == (False, "void") and begun["reason"]


def test_a_runner_that_stopped_in_a_merge_begins_it_again(runner, closing):
    _, proposal = closing()
    for _ in range(2):
        assert runner.say("POST", f"/agent/merges/{proposal}/begin")[1]["begun"] is True


def test_what_a_person_finished_and_reopened_is_not_merged(services, runner, closing):
    task, proposal = closing()
    decided = runner.ready()["team"]["decided"]
    services.tasks.complete(task.id)
    services.tasks.reopen(task.id)
    team = runner.ready()["team"]
    assert (team["merges"], team["waits_to_end"]) == ([], []) and team["decided"] > decided
    begun = runner.say("POST", f"/agent/merges/{proposal}/begin")[1]
    assert begun == {"begun": False, "state": "void", "reason": f"Task {task.id} was finished"}
    assert services.tasks.get(task.id).is_open


def test_a_task_gone_for_good_leaves_the_runner_its_answer(services, runner, closing, goal):
    task, proposal = closing()
    do = {"tasks": [{"id": goal.id, "version": goal.version, "due": "2026-12-24"}], "why": WHY}
    moved = runner.call(runner.mine, "update_tasks", **do)[1]["proposal"]
    for gone in (task, goal):
        services.tasks.delete(gone.id)
        services.tasks.purge(gone.id)
    status, answer = runner.say("GET", "/agent/ready?project=WK")
    assert (status, answer["team"]["waits_to_end"]) == (200, [])
    ended = {i: services.proposals.get(i).reason for i in (proposal, moved)}
    assert ended == {i: f"Task {t.id} was moved to the trash" for i, t in ((proposal, task), (moved, goal))}


@pytest.mark.parametrize("how", ["unlinked", "a second one", "trashed"])
def test_a_closing_whose_code_has_nowhere_to_go_ends(services, runner, closing, add, goal, how):
    task, proposal = closing()
    if how == "unlinked":
        services.dependencies.remove(goal.id, task.id)
    elif how == "a second one":
        second = add("Gamma", type="milestone", due=date(2026, 12, 28))
        assert services.proposals.get(proposal).waits
        services.dependencies.add(second.id, task.id)
    else:
        services.tasks.delete(goal.id)
    found = services.proposals.get(proposal)
    assert (found.state.value, "nowhere to go" in found.reason) == ("void", True)


@pytest.mark.parametrize("how", ["restored", "reopened", "put in the project"])
def test_a_closing_ends_when_a_second_milestone_is_back(services, runner, closing, add, work, how):
    """Else it would wait for ever, and nobody be told."""
    at_home = {"project_id": None} if how == "put in the project" else {}
    second = add("Gamma", type="milestone", due=date(2026, 12, 28), **at_home)

    def before(task):
        services.dependencies.add(second.id, task.id)
        if how == "restored":
            services.tasks.delete(second.id)
        elif how == "reopened":
            services.tasks.complete(task.id)
            services.tasks.complete(second.id)
            services.tasks.reopen(task.id)

    _, proposal = closing(before=before)
    assert services.proposals.get(proposal).waits
    if how == "restored":
        services.tasks.restore(second.id)
    elif how == "reopened":
        services.tasks.reopen(second.id)
    else:
        services.tasks.update(second.id, project_id=work.id)
    found = services.proposals.get(proposal)
    assert (found.state.value, "nowhere to go" in found.reason) == ("void", True)


def test_a_milestone_of_another_project_is_no_place_for_the_code(services, runner, closing, work):
    other = services.projects.add("Other", code="OT")
    abroad = services.tasks.add("Abroad", type="milestone", due=date(2026, 12, 28), project_id=other.id)
    _, proposal = closing(before=lambda t: services.dependencies.add(abroad.id, t.id))
    assert [m.proposal for m in services.proposals.mergeable(work.id)] == [proposal]


def test_a_milestone_is_no_teammate_s_to_change(services, runner, team, goal):
    services.tasks.update(goal.id, assignee_id=team["ann"])
    assert runner.open(team["ann"], services.tasks.get(goal.id)) == NOT_FOUND


def test_a_task_that_cannot_be_closed_after_its_merge_stays_open(services, runner, closing, add):
    task, proposal = closing()
    before = services.tasks.complete(add("Before it").id)
    services.dependencies.add(task.id, before.id)
    runner.say("POST", f"/agent/merges/{proposal}/begin")
    services.tasks.reopen(before.id)
    end = runner.say("POST", f"/agent/merges/{proposal}/end", {"commit": SHA})[1]
    assert end["state"] == "void" and end["reason"]
    assert services.tasks.get(task.id).is_open


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"conflicts": ["a.py", "b.py"]}, "Its code conflicts with its milestone's branch in a.py, b.py"),
        ({"refused": ["package.json"]}, "The owner did not allow the change of package.json"),
        ({"refused": ["package.json"]}, "assign it to a teammate again, to do without that"),
        ({"unfit": ["a is a link"]}, "its code cannot be merged as it is, because a is a link"),
        ({"conflicts": [f"{n}.py" for n in range(25)]}, "and 5 more"),
    ],
)
def test_a_merge_that_fails_voids_the_closing_with_its_files(services, runner, closing, body, reason):
    task, proposal = closing()
    decided = runner.ready()["team"]["decided"]
    runner.say("POST", f"/agent/merges/{proposal}/begin")
    end = runner.say("POST", f"/agent/merges/{proposal}/end", body)[1]
    assert end["state"] == "void" and reason in end["reason"]
    assert runner.ready()["team"]["decided"] > decided
    services.tasks.update(task.id, title="Free again")


def test_a_task_a_person_closed_without_its_code_says_where_that_is(services, runner, do, team, given):
    task = given("Build", team["ann"])
    path, body = f"/agent/tasks/{task.id}/unmerged", {"commit": SHA}
    assert runner.say("POST", path, body) == NOT_FOUND  # still open: it is not left yet
    services.tasks.complete(task.id)
    assert runner.say("POST", path, {"commit": None}) == (400, {"error": "bad request"})
    assert runner.say("POST", path, body) == (200, {"saved": True})
    [said] = do("get_task", id=task.id)["comments"]
    assert f"`orylunex/task-{task.id}`, at `{SHA[:10]}`" in said["body"] and said["by"]["id"] == do.agent.id


def test_a_pause_stops_a_merge_and_its_result_waits(services, work, runner, closing):
    _, proposal = closing()
    services.projects.set_agents_paused(work.id, True)
    assert runner.say("POST", f"/agent/merges/{proposal}/begin") == PAUSED
    services.projects.set_agents_paused(work.id, False)
    runner.say("POST", f"/agent/merges/{proposal}/begin")
    services.projects.set_agents_paused(work.id, True)
    end = f"/agent/merges/{proposal}/end"
    assert runner.say("POST", end, {"commit": SHA}) == PAUSED
    services.projects.set_agents_paused(work.id, False)
    assert runner.say("POST", end, {"commit": SHA})[1]["state"] == "applied"


@pytest.mark.parametrize(
    "body",
    [{}, {"commit": "abc"}, {"commit": SHA, "conflicts": ["a"]}, {"conflicts": []}, {"refused": ["a\nb"]}, {"id": 1}],
)
def test_a_result_that_says_nothing_clear_is_400(runner, closing, body):
    _, proposal = closing()
    assert runner.say("POST", f"/agent/merges/{proposal}/end", body)[0] == 400


def test_the_result_of_another_commit_is_not_found(services, runner, closing):
    _, proposal = closing()
    assert runner.say("POST", f"/agent/merges/{proposal}/end", {"commit": OTHER_SHA}) == NOT_FOUND
    assert runner.say("POST", "/agent/merges/99/begin") == NOT_FOUND
    with pytest.raises(ConflictError):
        services.proposals.merged(proposal, OTHER_SHA)


# ---------------- one answer for the whole team ----------------


def test_ready_answers_for_the_whole_team(services, runner, do, team, given):
    first, second = given("A", team["ann"]), given("B", team["bob"])
    services.dependencies.add(second.id, first.id)
    found = runner.ready()["team"]
    ann, bob = found["teammates"]
    assert (ann["id"], ann["name"], ann["model"]) == (team["ann"], "ann.wk", "sonnet")
    assert ann["agent"] == services.actors.get(team["ann"]).public_id
    assert ([t["id"] for t in ann["tasks"]], bob["tasks"]) == ([first.id], [])  # B is blocked
    services.actors.set_disabled(ann["agent"], True)
    assert [t["id"] for t in runner.ready()["team"]["teammates"]] == [team["bob"]]


def test_a_decision_changes_the_cursor(services, runner, do, goal):
    held = do("update_tasks", tasks=[{"id": goal.id, "version": 1, "due": "2026-12-23"}], why=WHY)
    before = runner.ready()
    services.proposals.send_back(held["proposal"], "Too late")
    after = runner.ready()
    assert after["cursor"] != before["cursor"]
    assert (before["team"]["decided"], after["team"]["decided"]) == (0, 1)


def test_a_task_whose_end_waits_does_not_hold_the_pm(runner, closing):
    before = runner.ready()["pm"]["held"]
    closing()
    assert runner.ready()["pm"]["held"] == before
