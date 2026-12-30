"""The two transports are one adapter over AgentGateway: the same
conversation gives byte-identical tool results over stdio and over HTTP, and
agents calling at once over HTTP each get their own answers.

The conversation runs in the org of test_isolation.py, the agent `pm` in AA: it reads, writes, tries things of ZU and
of Home, and makes mistakes. Each transport gets a fresh copy of that org, built the same way."""

import base64
import json
import struct
import threading
from collections.abc import Callable
from typing import Any

import anyio
import anyio.to_thread
from mcp.client import Client
from starlette.testclient import TestClient
from test_isolation import NEVER, Org, build_org

from orylunex.assistant import server
from orylunex.assistant.http import build_app

ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
Arguments = dict[str, Any] | Callable[[dict[str, Any], list[tuple[bool, str]]], dict[str, Any]]
Steps = list[tuple[str, Arguments]]


def version_of(answers: list[tuple[bool, str]], step: int) -> int:
    return json.loads(answers[step][1])["version"]


def conversation(ids: dict[str, int]) -> Steps:
    """The calls, in order; a callable builds its arguments from the answers so far (a version read before)."""
    a1, a2, b1, home = ids["a1"], ids["a2"], ids["b1"], ids["home"]
    return [
        ("overview", {}),
        ("find_tasks", {"status": "all"}),
        ("get_task", {"id": a1}),  # 2
        ("get_task", {"id": b1}),
        ("get_task", {"id": home}),
        ("get_task", {"id": NEVER}),
        ("get_plan", {"project": "aa"}),
        ("get_plan", {"project": "ZU"}),
        ("my_work", {"projects": ["AA", "CC"]}),
        ("recent_activity", {"hours": 48}),
        ("create_tasks", {"project": "AA", "tasks": [{"title": "Draft", "due": "2026-12-18"}]}),
        ("update_tasks", lambda i, done: {"tasks": [{"id": a1, "version": version_of(done, 2), "priority": "high"}]}),
        ("update_tasks", {"tasks": [{"id": a1, "version": 1, "title": "Stale"}]}),  # a version conflict
        ("link_tasks", {"add": [{"task": a2, "blocked_by": a1}]}),
        ("link_tasks", {"add": [{"task": a1, "blocked_by": b1}]}),
        ("ask_human", {"id": a1, "question": "Is the draft right?"}),
        ("add_comment", {"id": a2, "body": "Looked at it"}),
        ("attach_text", {"id": a1, "filename": "notes.md", "content": "# Notes"}),
        ("attach_text", {"id": a1, "filename": "data.json", "content": "{not json"}),
        ("read_attachment", {"task": a1, "attachment": ids["att_a"]}),
        ("read_attachment", {"task": a1, "attachment": ids["att_b"]}),
        (
            "create_plan",
            {"project": "AA", "tasks": [{"ref": "r", "title": "Step", "blocked_by": [a2]}], "dry_run": True},
        ),
        ("shift_followers", {"task": a1, "old_date": "2026-12-16", "new_date": "2026-12-17", "dry_run": True}),
        ("find_tasks", {"status": "everything"}),  # a wrong value
        ("find_tasks", {"projects": ["AA"], "extra": 1}),  # an unknown argument
        ("no_such_tool", {}),
        ("get_task", {"id": a2}),
        ("trash_tasks", lambda i, done: {"tasks": [{"id": a2, "version": version_of(done, -1)}]}),
        ("my_work", {}),
    ]


def arguments_of(given: Arguments, ids: dict[str, int], done: list[tuple[bool, str]]) -> dict[str, Any]:
    return given(ids, done) if callable(given) else given


def over_stdio(org: Org, steps: Steps) -> tuple[str | None, list[tuple[bool, str]]]:
    """The conversation through the MCP server that serve_stdio runs, in memory."""
    gateway, credentials = org.call.gateway, org.call.credentials
    limiter = anyio.CapacityLimiter(1)

    async def resolve():
        return await anyio.to_thread.run_sync(server.later_session, gateway, credentials, limiter=limiter)

    async def main():
        server.current_session.set(gateway.session(credentials))
        done: list[tuple[bool, str]] = []
        async with Client(server.OrylunexServer(resolve, limiter)) as client:
            for tool, given in steps:
                result = await client.call_tool(tool, arguments_of(given, org.ids, done))
                done.append((bool(result.is_error), result.content[0].text))
            return client.instructions, done

    return anyio.run(main)


def over_http(org: Org, steps: Steps) -> tuple[str | None, list[tuple[bool, str]]]:
    """The conversation through `orylunex mcp --transport http`, in this process (no port is opened)."""
    credentials = org.call.credentials
    headers = {
        **ACCEPT,
        "x-orylunex-agent": credentials.public_id,
        "authorization": f"Bearer {credentials.token}",
    }
    app = build_app(org.call.gateway, frozenset({"localhost"}))
    done: list[tuple[bool, str]] = []
    with TestClient(app, base_url="http://localhost") as client:

        def rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
            body = {"jsonrpc": "2.0", "id": len(done) + 1, "method": method, "params": params}
            response = client.post("/mcp", headers=headers, content=json.dumps(body))
            assert response.status_code == 200, response.text
            return response.json()["result"]

        init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
        instructions = rpc("initialize", init).get("instructions")
        for tool, given in steps:
            result = rpc("tools/call", {"name": tool, "arguments": arguments_of(given, org.ids, done)})
            done.append((bool(result.get("isError")), result["content"][0]["text"]))
    return instructions, done


def directly(org: Org, steps: Steps) -> tuple[None, list[tuple[bool, str]]]:
    """The conversation on AgentGateway itself, without a transport."""
    from orylunex.assistant.errors import ToolError

    done: list[tuple[bool, str]] = []
    for tool, given in steps:
        try:
            done.append((False, org.call(tool, **arguments_of(given, org.ids, done))))
        except ToolError as refused:
            done.append((True, str(refused)))
    return None, done


def test_one_conversation_gives_the_same_bytes_over_stdio_and_over_http(tmp_path):
    answers = {}
    for name, run in (("stdio", over_stdio), ("http", over_http), ("direct", directly)):
        org = build_org(tmp_path / name, "pm")
        try:
            answers[name] = run(org, conversation(org.ids))
        finally:
            org.db.close()
    (stdio_instructions, stdio), (http_instructions, http) = answers["stdio"], answers["http"]
    assert stdio_instructions == http_instructions
    assert stdio_instructions and "Work on your own" in stdio_instructions
    for n, (one, other) in enumerate(zip(stdio, http, strict=True)):
        assert one == other, (n, one, other)
    # A transport adds nothing to what the gateway answers, and the conversation went where it was meant to.
    assert stdio == answers["direct"][1]
    refused = [n for n, (error, _) in enumerate(stdio) if error]
    assert refused == [3, 4, 5, 7, 12, 14, 18, 20, 22, 23, 24, 25], [(n, stdio[n][1][:80]) for n in refused]


def test_an_image_is_sent_after_its_text_over_both_transports(services, add, do):
    image = b"GIF89a" + struct.pack("<HH", 3, 2) + b"\0\0\0\x2c" + b"\0" * 9 + b"\x02\x02\x4c\x01\0;"
    task = add("Design")
    found = services.attachments.add(task.stored_id, "mock.gif", image)
    asked = {"task": task.id, "attachment": found.id}
    limiter = anyio.CapacityLimiter(1)

    async def over_mcp():
        async def resolve():
            return do.gateway.session(do.credentials)

        server.current_session.set(await resolve())
        async with Client(server.OrylunexServer(resolve, limiter)) as client:
            return (await client.call_tool("read_attachment", asked)).model_dump(mode="json", by_alias=True)

    headers = {
        **ACCEPT,
        "x-orylunex-agent": do.credentials.public_id,
        "authorization": f"Bearer {do.credentials.token}",
    }
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "read_attachment", "arguments": asked},
    }
    with TestClient(build_app(do.gateway, frozenset({"localhost"})), base_url="http://localhost") as client:
        over_http = client.post("/mcp", headers=headers, content=json.dumps(body)).json()["result"]
    for answer in (anyio.run(over_mcp), over_http):
        text, shown = answer["content"]
        assert json.loads(text["text"])["width"] == 3
        assert (shown["type"], shown["mimeType"]) == ("image", "image/gif")
        assert base64.b64decode(shown["data"]) == image


def test_agents_calling_at_once_over_http_each_get_their_own_answers(tmp_path):
    org = build_org(tmp_path, "pm")
    org.services.actors.set_access(org.services.actors.get(org.ids["mate"]).public_id, projects={})  # its PM
    zulu = org.services.actors.add_agent("zulu-two", {org.ids["b"]: "pm"})
    agents = {
        "AA": org.call.credentials,
        "ZU": type(org.call.credentials)(zulu.actor.public_id, zulu.token),
    }
    seen: dict[str, set[str]] = {code: set() for code in agents}
    failures: list[str] = []
    try:
        with TestClient(build_app(org.call.gateway, frozenset({"localhost"})), base_url="http://localhost") as client:

            def talk(code: str) -> None:
                credentials = agents[code]
                headers = {
                    **ACCEPT,
                    "x-orylunex-agent": credentials.public_id,
                    "authorization": f"Bearer {credentials.token}",
                }
                for n in range(15):
                    body = {
                        "jsonrpc": "2.0",
                        "id": n,
                        "method": "tools/call",
                        "params": {"name": "find_tasks", "arguments": {"status": "all"}},
                    }
                    response = client.post("/mcp", headers=headers, content=json.dumps(body))
                    if response.status_code != 200:
                        failures.append(response.text)
                        continue
                    found = json.loads(response.json()["result"]["content"][0]["text"])
                    seen[code] |= {task["project"] for task in found["tasks"]}

            threads = [threading.Thread(target=talk, args=(code,)) for code in agents]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
    finally:
        org.db.close()
    assert failures == []
    assert seen == {"AA": {"AA", "CC"}, "ZU": {"ZU"}}


def test_the_isolation_sweep_reads_the_same_over_both_transports(tmp_path):
    """On both transports: the sweep's calls that change nothing (reads, dry runs) give over stdio and over
    HTTP exactly what test_isolation_sweep checked on the gateway, and pass the same check."""
    from test_isolation import assert_nothing_outside, sweep_arguments

    def unchanged(org: Org) -> list[tuple[str, dict[str, Any]]]:
        session = org.call.gateway.session(org.call.credentials)
        reading = {t.name for t in session.tools() if not t.writes}
        names = [t.name for t in session.tools()]
        return [(t, a) for t, a in sweep_arguments(org, names) if t in reading or a.get("dry_run")]

    answers = {}
    for name, run in (("stdio", over_stdio), ("http", over_http), ("direct", directly)):
        org = build_org(tmp_path / name, "pm")
        try:
            calls = unchanged(org)
            answers[name] = run(org, list(calls))[1]
            if name == "direct":
                for (tool, arguments), (error, text) in zip(calls, answers[name], strict=True):
                    assert_nothing_outside(org, f"ERROR {text}" if error else text, (tool, arguments))
        finally:
            org.db.close()
    assert len(answers["direct"]) > 100
    assert answers["stdio"] == answers["direct"]
    assert answers["http"] == answers["direct"]


def test_the_isolation_sweep_writes_the_same_over_both_transports(tmp_path):
    """On both transports, for the calls that change something: run one after the other on a fresh org per
    transport, they give over stdio and over HTTP the bytes they give on the gateway, which pass the sweep's check."""
    from test_isolation import assert_nothing_outside, sweep_arguments

    def changing(org: Org) -> list[tuple[str, dict[str, Any]]]:
        session = org.call.gateway.session(org.call.credentials)
        names = [t.name for t in session.tools()]
        writing = {t.name for t in session.tools() if t.writes}
        return [(t, a) for t, a in sweep_arguments(org, names) if t in writing and not a.get("dry_run")]

    answers = {}
    for name, run in (("stdio", over_stdio), ("http", over_http), ("direct", directly)):
        org = build_org(tmp_path / name, "pm")
        try:
            calls = changing(org)
            answers[name] = run(org, list(calls))[1]
            if name == "direct":
                for (tool, arguments), (error, text) in zip(calls, answers[name], strict=True):
                    assert_nothing_outside(org, f"ERROR {text}" if error else text, (tool, arguments))
        finally:
            org.db.close()
    assert len(answers["direct"]) > 100
    assert sum(not error for error, _text in answers["direct"]) > 10  # some of them change something
    assert answers["stdio"] == answers["direct"]
    assert answers["http"] == answers["direct"]
