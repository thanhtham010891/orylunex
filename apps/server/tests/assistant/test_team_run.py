"""The team runs end to end. A project with a Brief and no task; a PM and two teammates, who work in sessions the PM
opens; the owner answers through the services, as the web UI does. The same story runs over
stdio and over HTTP, and every answer is the same bytes on both."""

import json
from contextlib import ExitStack
from datetime import UTC, datetime

import anyio
import anyio.to_thread
from assistant_support import SameDatabase, executor_of, features_of
from mcp.client import Client
from starlette.testclient import TestClient

from orylunex.actors.models import actor_ref
from orylunex.assistant import server
from orylunex.assistant.errors import ToolError
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.assistant.http import build_app
from orylunex.core.db import Database
from orylunex.services import build_services

BRIEF = """# Shop

Customers can pay with a card. Statuses: To do, In progress, Done. Ann hands finished work to Bob; Bob
hands passed work to the PM, who accepts it."""
ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


class Clock:
    def __call__(self):
        return datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def stdio_caller(gateway, credentials):
    limiter = anyio.CapacityLimiter(1)

    async def resolve():
        return await anyio.to_thread.run_sync(server.later_session, gateway, credentials, limiter=limiter)

    def call(tool, arguments):
        async def main():
            server.current_session.set(gateway.session(credentials))
            async with Client(server.OrylunexServer(resolve, limiter)) as client:
                result = await client.call_tool(tool, arguments)
                return bool(result.is_error), result.content[0].text

        return anyio.run(main)

    return call


def http_caller(stack, gateway, credentials):
    headers = {**ACCEPT, "x-orylunex-agent": credentials.public_id, "authorization": f"Bearer {credentials.token}"}
    client = stack.enter_context(TestClient(build_app(gateway, frozenset({"localhost"})), base_url="http://localhost"))
    sent = [0]

    def rpc(method, params):
        sent[0] += 1
        body = {"jsonrpc": "2.0", "id": sent[0], "method": method, "params": params}
        response = client.post("/mcp", headers=headers, content=json.dumps(body))
        assert response.status_code == 200, response.text
        return response.json()["result"]

    rpc(
        "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    )

    def call(tool, arguments):
        result = rpc("tools/call", {"name": tool, "arguments": arguments})
        return bool(result.get("isError")), result["content"][0]["text"]

    return call


def run_the_team(tmp_path, transport):
    """The story, over one transport; returns every answer the agents read, in order."""
    clock = Clock()
    db = Database(":memory:")
    owner = build_services(db, tmp_path / "files", clock=clock, executor=executor_of(db, tmp_path / "files", clock))
    shop = owner.projects.add("Shop", description=BRIEF, code="SH")
    lead = owner.actors.add_agent("pm-bot", {shop.id: "pm"})
    ids = {"pm-bot": lead.actor.id}

    def features(database, actor):
        return features_of(
            build_services(database, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(actor))
        )

    gateway = AgentGateway(SameDatabase(db), 200, features, clock)
    read: list[str] = []
    with ExitStack() as stack:

        def connected(credentials):
            if transport == "stdio":
                caller = stdio_caller(gateway, credentials)
            else:
                caller = http_caller(stack, gateway, credentials)

            def call(tool, **arguments):
                refused, text = caller(tool, arguments)
                read.append(text)
                if refused:
                    raise ToolError(text)
                return json.loads(text)

            return call

        def session(name, task):
            """Of a teammate on its task, as the PM's runner opens it."""
            _, token = owner.callers.open(ids["pm-bot"], ids[name], shop.id, "work", task)
            return connected(Credentials(owner.actors.get(ids[name]).public_id, token))

        pm = connected(Credentials(lead.actor.public_id, lead.token))

        # The PM reads the Brief, drafts the plan, and asks the owner for its approval.
        assert pm("my_work") == {}
        brief = pm("get_brief", project="SH")
        assert (brief["brief"], brief["pm"]["name"]) == (BRIEF, "pm-bot")
        wanted = [
            {"name": "ann", "about": "Writes the code", "model": "sonnet"},
            {"name": "bob", "about": "Checks the work", "model": "sonnet"},
        ]
        ids |= {m["name"].split(".")[0]: m["id"] for m in pm("set_team", project="SH", team=wanted)["team"]}
        plan = [
            {"ref": "pay", "title": "Card payment", "assignee_id": ids["ann"], "due": "2026-12-18"},
            {"ref": "ship", "title": "Release", "type": "milestone", "due": "2026-12-21", "blocked_by": ["pay"]},
        ]
        draft = pm("create_plan", project="SH", tasks=plan, dry_run=True)
        assert draft["saved"] is False
        approval = pm("create_tasks", project="SH", tasks=[{"title": "Plan approval", "assignee_id": ids["pm-bot"]}])
        approval_id = approval["tasks"][0]["id"]
        pm("attach_text", id=approval_id, filename="plan.json", content=json.dumps(draft))
        pm("add_comment", id=approval_id, body=f"Plan made from the Brief {brief['hash']}")
        assert pm("ask_human", id=approval_id, question="Approve the plan in plan.json?") == {
            "asked": True,
            "to": "owner",
        }

        # The owner approves it in the web UI.
        waiting = owner.questions.waiting(10)
        assert [q.question for q in waiting] == ["Approve the plan in plan.json?"]
        owner.questions.answer(waiting[0].id, "Approved")

        # The PM finds the approval, creates the plan and staffs it.
        answered = pm("my_work")["answered"]
        assert [(a["answer"], a["by"]["kind"]) for a in answered] == [("Approved", "person")]
        held = pm("create_plan", project="SH", tasks=plan, why="The approved plan, with its milestone")
        assert held["waits_for"] == "a person"
        assert owner.proposals.approve(held["proposal"]).state == "applied"
        assert [p["state"] for p in pm("my_work")["proposals"]] == ["applied"]
        pay = pm("find_tasks", text="Card payment")["tasks"][0]["id"]

        # Ann reads her task and asks two questions: they wait for the PM, not for the owner.
        dev = session("ann", pay)
        assert dev("get_task", id=pay)["title"] == "Card payment"
        assert dev("ask_human", id=pay, question="Which card provider?")["to"] == "pm"
        assert dev("ask_human", id=pay, question="Which currency?")["to"] == "pm"
        assert owner.questions.count_waiting() == 0

        # The PM passes one on to the owner and answers the other.
        for_pm = pm("my_work")["questions_for_you"]
        assert [q["question"] for q in for_pm] == ["Which card provider?", "Which currency?"]
        pm("answer_question", question_id=for_pm[0]["question_id"], pass_to_owner=True)
        pm("answer_question", question_id=for_pm[1]["question_id"], answer="Euro, as the Brief's market")
        waiting = owner.questions.waiting(10)
        assert [(q.question, q.recipient["name"]) for q in waiting] == [("Which card provider?", "pm-bot")]
        owner.questions.answer(waiting[0].id, "Stripe")

        # Ann, in a new session, reads both answers, works, and hands over to Bob.
        dev = session("ann", pay)
        task = dev("get_task", id=pay)
        answers = {q["question"]: (q["answer"], q["answered_by"]["name"]) for q in task["questions"]}
        assert answers == {
            "Which card provider?": ("Stripe", "Me"),
            "Which currency?": ("Euro, as the Brief's market", "pm-bot"),
        }
        task = dev("update_tasks", tasks=[{"id": pay, "version": task["version"], "status": "in_progress"}])["tasks"][0]
        dev("add_comment", id=pay, body="Card payment with Stripe, in euro")
        dev("update_tasks", tasks=[{"id": pay, "version": task["version"], "assignee_id": ids["bob"]}])

        # Bob checks it and hands it to the PM.
        tester = session("bob", pay)
        task = tester("get_task", id=pay)
        tester("add_comment", id=pay, body="Paid 1 EUR with a test card: it works")
        tester("update_tasks", tasks=[{"id": pay, "version": task["version"], "assignee_id": ids["pm-bot"]}])

        # The PM accepts it.
        task = next(t for t in pm("my_work")["tasks"] if t["id"] == pay)
        done = pm("update_tasks", tasks=[{"id": pay, "version": task["version"], "status": "done"}])["tasks"][0]
        assert done["status"] == "done"
    db.close()
    return read


def test_the_team_runs_end_to_end_the_same_over_both_transports(tmp_path):
    stdio = run_the_team(tmp_path / "stdio", "stdio")
    http = run_the_team(tmp_path / "http", "http")
    assert stdio == http
