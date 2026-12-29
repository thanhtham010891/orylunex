"""What a runner asks over plain HTTP, behind the checks of /mcp, with only a refused agent answered 401; and the
presence it notes."""

import json

import pytest
from starlette.testclient import TestClient

from orylunex.assistant import agent_routes
from orylunex.assistant.errors import GENERIC, UPGRADED, FinalError, RefusedError, ToolError, UpgradedError
from orylunex.assistant.gateway import AgentSession
from orylunex.assistant.http import build_app
from orylunex.core.limits import MAX_FAILURES

UNAVAILABLE = (503, {"error": "unavailable"})


@pytest.fixture
def served(services, work, gateway_of, clock):
    gateway = gateway_of()
    app = build_app(gateway, frozenset({"localhost"}), clock=clock)

    def agent(name="pm-bot"):
        made = services.actors.add_agent(name, {work.id: "pm"})
        return {"x-orylunex-agent": made.actor.public_id, "authorization": f"Bearer {made.token}"}

    with TestClient(app, base_url="http://localhost") as client:
        yield client, agent, gateway


def answer(response):
    return response.status_code, response.json()


def ready(client, agent):
    return client.get("/agent/ready?project=WK", headers=agent)


@pytest.mark.parametrize("query", ["", "project=WK&project=WK", "project=WK&x=1", "project=", "project=" + "9" * 5000])
def test_a_wrong_query_is_400(served, query):
    client, agent, _ = served
    assert answer(client.get(f"/agent/ready?{query}", headers=agent("dev-bot"))) == (400, {"error": "bad request"})


def test_a_runner_is_told_where_the_backups_are(served, services, work, gateway_of, clock):
    client, agent, gateway = served
    pm = agent()
    assert "private_folders" not in ready(client, pm).json()
    gateway.private_folders = lambda: ["/Volumes/Disk"]
    for address, told in (("127.0.0.1", ["/Volumes/Disk"]), ("192.0.2.7", None)):  # only on this machine
        app = build_app(gateway, frozenset({"localhost"}), clock=clock)
        with TestClient(app, base_url="http://localhost", client=(address, 5000)) as asking:
            assert ready(asking, pm).json().get("private_folders") == told


def test_what_the_loops_asked_is_gone(served):
    client, agent, _ = served
    dev = agent("dev-bot")
    assert [client.get(f"/agent/{name}", headers=dev).status_code for name in ("has-work", "cycle")] == [404, 404]


def test_a_refused_agent_is_401_then_429_as_on_mcp(served):
    client, agent, _ = served
    wrong = {**agent("dev-bot"), "authorization": "Bearer oryl_wrong"}
    codes = [ready(client, wrong).status_code for _ in range(MAX_FAILURES + 1)]
    assert codes == [401] * MAX_FAILURES + [429]
    assert ready(client, {}).status_code == 429


def test_an_agent_disabled_during_the_call_is_401(served, services, monkeypatch):
    client, agent, _ = served
    dev = agent("dev-bot")
    real = AgentSession.ask

    def disabled_first(self, name, arguments):
        services.actors.set_disabled(dev["x-orylunex-agent"], True)
        return real(self, name, arguments)

    monkeypatch.setattr(AgentSession, "ask", disabled_first)
    assert answer(ready(client, dev)) == (401, {"error": "unauthorized"})


@pytest.mark.parametrize(
    "raised",
    [
        ToolError("Orylunex is busy and nothing was done. Try again in a moment."),
        UpgradedError(UPGRADED),
        FinalError(GENERIC),
        RuntimeError("secret detail"),
    ],
    ids=["busy", "upgraded", "egress", "unknown"],
)
def test_orylunex_busy_upgraded_or_failing_is_503_never_401(served, monkeypatch, raised):
    client, agent, _ = served
    dev = agent("dev-bot")

    def failing(self, name, arguments):
        raise raised

    monkeypatch.setattr(AgentSession, "ask", failing)
    response = ready(client, dev)
    assert answer(response) == UNAVAILABLE
    assert response.headers["retry-after"] == "5"
    assert "secret" not in response.text


def test_a_held_lock_inside_the_tool_is_503(served, monkeypatch):
    """The toolbox turns a lock held past its wait into "busy": a ToolError, so 503."""
    import sqlite3

    from orylunex.assistant.toolbox import Toolbox

    client, agent, _ = served
    dev = agent("dev-bot")

    def locked(self, tool, data):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Toolbox, "_run", locked)
    assert answer(ready(client, dev)) == UNAVAILABLE


def test_an_egress_refusal_is_503(served, monkeypatch):
    from orylunex.assistant.access import egress

    client, agent, _ = served
    dev = agent("dev-bot")
    egress._classify.cache_clear()
    monkeypatch.setitem(egress.TABLE, "actor", ("reference", "task"))
    try:
        assert answer(ready(client, dev)) == UNAVAILABLE
    finally:
        egress._classify.cache_clear()


def test_refused_maps_to_401_only(monkeypatch):
    """The mapping itself, one row per kind of error."""
    import anyio

    limiter = anyio.CapacityLimiter(1)

    def run(exc):
        def raising():
            raise exc

        return anyio.run(agent_routes.answer, raising, limiter)

    assert run(RefusedError("no")).status_code == 401
    assert {run(e).status_code for e in (ToolError("x"), UpgradedError("x"), FinalError("x"), KeyError())} == {503}


def call_tool(client, agent, name, **arguments):
    return client.post(
        "/mcp",
        headers={**agent, "accept": "application/json, text/event-stream", "content-type": "application/json"},
        content=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
        ),
    ).json()["result"]


def test_presence_is_noted_by_the_runner_s_ask_and_the_tools(served, db, clock):
    client, agent, _ = served
    dev = agent("dev-bot")
    ready(client, dev)
    row = db.query("SELECT called_at, asked_at, tool_at FROM agent_presence")[0]
    assert tuple(row) == (clock.now.isoformat(), clock.now.isoformat(), None)
    clock.now = clock.now.replace(second=30)
    call_tool(client, dev, "my_work")  # Working, written at once
    assert db.query("SELECT tool_at FROM agent_presence")[0][0] == clock.now.isoformat()


def test_a_refused_tool_call_is_a_tool_call(served, db, clock):
    client, agent, _ = served
    assert call_tool(client, agent("dev-bot"), "get_task", id=999)["isError"] is True
    assert db.query("SELECT tool_at FROM agent_presence")[0][0] == clock.now.isoformat()


def test_presence_is_noted_once_the_answer_is_sent(served, monkeypatch):
    """A note never adds time to an answer, a tool's included."""
    from orylunex.assistant.presence import PresenceNotes

    client, agent, _ = served
    dev = agent("dev-bot")
    order = []
    send = client.app

    async def watched(scope, receive, real_send):
        async def sending(message):
            if message["type"] == "http.response.body" and not message.get("more_body"):
                order.append("sent")
            await real_send(message)

        await send(scope, receive, sending)

    monkeypatch.setattr(PresenceNotes, "safe_note", lambda *_a, **_k: order.append("noted"))
    other = TestClient(watched, base_url="http://localhost")
    for ask in (
        lambda: call_tool(other, dev, "has_work"),
        lambda: ready(other, dev),
    ):
        order.clear()
        ask()
        assert order[0] == "sent" and "noted" in order


def test_the_states_of_the_team_page_follow_the_calls(served, services, clock, add):
    """From the calls of an agent run by hand, then of its runner, to what the Activity page reads."""
    from datetime import timedelta

    client, agent, _ = served
    dev = agent("dev-bot")
    actor_id = services.actors.agent(dev["x-orylunex-agent"]).id
    add("Build", assignee_id=actor_id)

    def page():
        (found,) = services.team.presence()
        return found.state, found.seen_minutes, found.has_work

    assert page() == ("not_seen", None, True)
    call_tool(client, dev, "my_work")
    assert page() == ("working", 0, True)
    clock.now += timedelta(minutes=14)
    assert page()[:2] == ("working", 14)
    ready(client, dev)
    assert page() == ("waiting", 0, True)
    clock.now += timedelta(minutes=16)
    assert page() == ("not_seen", 16, True)
