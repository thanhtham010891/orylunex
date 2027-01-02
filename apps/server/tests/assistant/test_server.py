"""The protocol: what an assistant is told, over the SDK's own client and over a real process."""

import ast
import json
import os
import sqlite3
import sys
from datetime import date
from pathlib import Path

import anyio
import anyio.to_thread
import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

import orylunex.assistant
from orylunex.assistant import server
from orylunex.cli import main
from orylunex.core.db import Database, DatabaseNotReadyError
from orylunex.core.migrations import SCHEMA_VERSION
from orylunex.services import build_services

ANY_TOKEN = "oryl_x"  # where the token is not what is tested
READING = [
    "overview",
    "get_brief",
    "find_tasks",
    "get_task",
    "get_plan",
    "project_health",
    "my_work",
    "team_status",
    "recent_activity",
    "has_work",
    "get_proposal",
    "read_wiki",
    "read_attachment",
]
WRITING = [
    "write_page",
    "trash_page",
    "create_plan",
    "create_tasks",
    "update_tasks",
    "link_tasks",
    "shift_followers",
    "trash_tasks",
    "set_team",
    "set_brief",
    "claim_task",
    "ask_human",
    "answer_question",
    "post_report",
    "add_comment",
    "attach_text",
]
PM_ONLY = (  # what a teammate is not offered in its session
    "my_work",
    "has_work",
    "write_page",
    "trash_page",
    "create_tasks",
    "link_tasks",
    "claim_task",
    "create_plan",
    "shift_followers",
    "trash_tasks",
    "set_team",
    "set_brief",
    "answer_question",
    "team_status",
    "project_health",
    "get_proposal",
    "post_report",
)


async def instructions_and_tools(client):
    return client.instructions, (await client.list_tools()).tools


def test_an_agent_in_no_project_is_offered_only_reading_tools(connect, over_mcp):
    instructions, tools = over_mcp(connect(projects=[]), instructions_and_tools)
    assert {t.name for t in tools} == set(READING) - {"get_proposal", "team_status", "project_health"}
    assert all(t.annotations.read_only_hint for t in tools)
    assert all(t.input_schema["additionalProperties"] is False for t in tools)
    assert "You are in no project" in instructions


def test_a_teammate_is_offered_what_its_task_needs(add, agent, over_mcp):
    agent.credentials = agent.credentials_on(add("Build").id)
    instructions, tools = over_mcp(agent, instructions_and_tools)
    assert [t.name for t in tools] == [name for name in READING + WRITING if name not in PM_ONLY]
    assert "As a `teammate`" in instructions
    assert "As a `pm`" not in instructions


@pytest.mark.parametrize("projects", [[], None], ids=["in no project", "a PM"])
def test_the_texts_speak_of_the_agent_s_projects_only(connect, over_mcp, projects):
    """Nothing of Home, a role in the organization, --project or a restart."""
    call = connect(projects=projects)

    async def talk(client):
        prompts = (await client.list_prompts()).prompts
        values = {"goal": "Site", "project": "WK"}
        texts = [client.instructions]
        texts += [p.description for p in prompts]
        texts += [
            (await client.get_prompt(p.name, {a.name: values.get(a.name, "x") for a in p.arguments or []}))
            .messages[0]
            .content.text
            for p in prompts
        ]
        tools = (await client.list_tools()).tools
        return texts + [t.description for t in tools] + [json.dumps(t.input_schema) for t in tools]

    for text in over_mcp(call, talk):
        for gone in (
            "Home",
            "Inbox",
            "--project",
            "restart",
            "organization role",
            "role in the organization",
            "project_id",
            "new_project",
        ):
            assert gone not in text, (gone, text[:200])


def test_a_project_manager_says_what_each_tool_can_do(do, over_mcp):
    instructions, tools = over_mcp(do, instructions_and_tools)
    assert [t.name for t in tools] == READING + WRITING
    # Else Claude Code saves a long Brief or comment to a file, which a session of the orbit may not read.
    assert {t.meta["anthropic/maxResultSizeChars"] for t in tools} == {200_000}
    marks = {t.name: (t.annotations.read_only_hint, t.annotations.destructive_hint) for t in tools}
    assert {name: marks[name] for name in WRITING} == {
        "write_page": (False, True),
        "trash_page": (False, True),
        "create_plan": (False, False),
        "create_tasks": (False, False),
        "update_tasks": (False, True),
        "link_tasks": (False, True),
        "shift_followers": (False, True),
        "trash_tasks": (False, True),
        "claim_task": (False, False),
        "ask_human": (False, False),
        "set_team": (False, True),
        "set_brief": (False, True),
        "answer_question": (False, False),
        "post_report": (False, False),
        "add_comment": (False, False),
        "attach_text": (False, False),
    }
    assert all(t.input_schema["additionalProperties"] is False for t in tools)
    assert "You are in no project" not in instructions


def test_the_instructions_are_for_an_agent_that_works_on_its_own(do, over_mcp):
    """In this order, the workspace, whom to trust, working without asking, what its role may do, then the rules: what
    the server is, not how to work. The texts written for a person in the conversation are gone."""
    instructions, _ = over_mcp(do, instructions_and_tools)
    order = [
        "Orylunex is the workspace of a project team",
        "the Brief of a project (`get_brief`), which is the people's will",
        "Work on your own: do not ask before acting",
        "As a `pm` you may",
        "The agents of a project may make 200 changes a day in all",
    ]
    places = [instructions.index(text) for text in order]
    assert places == sorted(places)
    for gone in (
        "Plan approval",
        "wait for the user's agreement",
        "change only what the user asked for",
        "Say what you are about",
    ):
        assert gone not in instructions


def test_answers_and_refusals(add, ask, over_mcp):
    add("Hello")

    async def talk(client):
        return await client.call_tool("find_tasks", {}), await client.call_tool("get_task", {"id": "x"})

    found, refused = over_mcp(ask, talk)
    assert not found.is_error
    assert json.loads(found.content[0].text)["tasks"][0]["title"] == "Hello"
    assert refused.is_error
    assert "Wrong input" in refused.content[0].text


@pytest.fixture
def org(tmp_path):
    """A database file with project PR and a task in it."""
    path = tmp_path / "org.db"
    db = Database(path)
    base = build_services(db, tmp_path / "files", via="assistant")
    base.tasks.add("On disk", project_id=base.projects.add("Project", code="PR").id)
    yield path, db
    db.close()


def agent(org, leads=True):
    """An agent added by the person, the PM of project PR or in no project: its id and its token."""
    path, db = org
    base = build_services(db, path.parent / "files")
    added = base.actors.add_agent("bot", {base.projects.by_code("PR").id: "pm"} if leads else {})
    return added.actor.public_id, added.token


def connect(path, public_id, token, *options):
    """The real command in a process of its own, as the agent of this id and this token."""
    # Only what the process needs to start; nothing of the environment of the tests.
    args = ["-m", "orylunex.cli", "--db", str(path), "mcp", "--as", public_id, *options]
    env = {"PATH": os.defpath, "ORYLUNEX_TOKEN": token}
    return Client(stdio_client(StdioServerParameters(command=sys.executable, args=args, env=env)))


@pytest.fixture
def as_agent(org, monkeypatch):
    """`orylunex mcp` run in this process as an agent: its arguments, the token in the environment."""
    public_id, token = agent(org)
    monkeypatch.setenv("ORYLUNEX_TOKEN", token)
    return ["--as", public_id]


def test_the_command_serves_a_file_another_process_has_open(org):
    path, db = org
    lead = agent(org)

    async def run():
        async with connect(path, *lead) as client:
            first = await client.call_tool("find_tasks", {})
            base = build_services(db, path.parent / "files")
            base.tasks.add(
                "Written meanwhile", project_id=base.projects.by_code("PR").id, type="milestone", due=date(2026, 12, 18)
            )
            second = await client.call_tool("find_tasks", {})
            base.actors.set_access(lead[0], projects={})
            create = {"project": "PR", "tasks": [{"title": "T"}]}
            return first, second, await client.call_tool("create_tasks", create)

    first, second, refused = anyio.run(run)
    assert json.loads(first.content[0].text)["total"] == 1
    assert json.loads(second.content[0].text)["total"] == 2
    assert (refused.is_error, refused.content[0].text) == (True, "There is no tool named create_tasks")


def test_the_command_notes_a_tool_call_though_the_connection_closes_at_once(org):
    path, db = org
    lead = agent(org)

    async def run():
        async with connect(path, *lead) as client:
            await client.call_tool("my_work", {})

    anyio.run(run)
    (row,) = db.query("SELECT called_at, tool_at, asked_at FROM agent_presence")
    assert row["tool_at"] == row["called_at"] and row["asked_at"] is None


def test_two_processes_write_the_same_file(org):
    """The command and the web server take turns: nothing is lost, and the web server sees what was written."""
    path, db = org
    mine = build_services(db, path.parent / "files")
    lead = agent(org)
    project = mine.projects.by_code("PR").id
    errors = []

    def write_here():
        for i in range(30):
            mine.tasks.add(f"Here {i}", project_id=project)

    async def run():
        async with connect(path, *lead) as client, anyio.create_task_group() as group:
            group.start_soon(anyio.to_thread.run_sync, write_here)
            for i in range(30):
                create = {"project": "pr", "tasks": [{"title": f"There {i}"}]}
                answer = await client.call_tool("create_tasks", create)
                errors.extend(answer.content if answer.is_error else [])

    anyio.run(run)
    assert errors == []
    tasks = mine.task_queries.query()
    assert len(tasks) == 61
    via = {t.title.split()[0]: mine.task_queries.history(t.id)[0][0].via for t in tasks}
    assert via == {"On": "assistant", "Here": None, "There": "assistant"}


def test_the_command_ends_when_the_assistant_closes_the_connection(org, as_agent, monkeypatch, capfd):
    """In this process, unlike the test above."""
    with open(os.devnull) as nothing:
        monkeypatch.setattr(sys, "stdin", nothing)
        assert main(["--db", str(org[0]), "mcp", *as_agent]) == 0
    assert capfd.readouterr().out == ""


def test_an_interrupted_command_ends_quietly(org, as_agent, monkeypatch):
    def interrupted(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(server, "serve_stdio", interrupted)
    assert main(["--db", str(org[0]), "mcp", *as_agent]) == 0


def test_without_write_the_database_refuses_every_change(org):
    path, _ = org
    db = Database.open_existing(path, write=False)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            build_services(db, path.parent / "files").tasks.add("No")
    finally:
        db.close()


def test_a_missing_file_is_never_created(tmp_path, monkeypatch, capsys):
    path = tmp_path / "nowhere" / "org.db"
    monkeypatch.setenv("ORYLUNEX_TOKEN", ANY_TOKEN)
    assert main(["--db", str(path), "mcp", "--as", "act_00000000"]) == 1
    shown = capsys.readouterr()
    assert (shown.out, "There is no database" in shown.err) == ("", True)
    assert not path.parent.exists()


def test_an_older_file_is_never_upgraded(org):
    path, db = org
    with db.transaction() as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    with pytest.raises(DatabaseNotReadyError, match="has not been upgraded"):
        Database.open_existing(path, write=True)
    assert db.version == SCHEMA_VERSION - 1


def test_a_file_of_another_version_is_refused_by_the_command(org, as_agent, capsys):
    path, db = org
    with db.transaction() as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    assert main(["--db", str(path), "mcp", *as_agent]) == 1
    assert "Start the web app once" in capsys.readouterr().err
    with db.transaction() as conn:
        conn.execute("PRAGMA user_version = 999")
    assert main(["--db", str(path), "mcp", *as_agent]) == 1
    assert "Error: " in capsys.readouterr().err


def test_the_command_says_how_to_install_its_package(org, as_agent, monkeypatch, capsys):
    monkeypatch.delitem(sys.modules, "orylunex.assistant.server")
    monkeypatch.delattr(orylunex.assistant, "server")
    monkeypatch.setitem(sys.modules, "mcp.server.lowlevel", None)
    monkeypatch.setitem(sys.modules, "mcp", None)
    assert main(["--db", str(org[0]), "mcp", *as_agent]) == 1
    err = capsys.readouterr().err
    assert "install.sh" in err
    assert "uv sync --extra mcp" in err


def test_only_the_transports_need_the_package():
    """A normal install has no `mcp`: nothing else may import it, and the command imports that module when it runs."""
    source = Path(orylunex.__file__).parent
    users = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        for name in imported(node)
        if name.split(".")[0] in ("mcp", "mcp_types")
    }
    assert users == {"assistant/server.py", "assistant/http.py"}
    top = ast.parse((source / "cli.py").read_text()).body
    assert not any(name.startswith("orylunex.assistant") for node in top for name in imported(node))


def imported(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
