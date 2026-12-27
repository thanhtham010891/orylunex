"""An agent as `orylunex mcp` serves it: AgentGateway over the test database, the agent a member of project WK
(`work`) unless a test says otherwise. Tasks the tests make for the agent go into WK with `add`: Home and the other
projects are outside."""

import json

import pytest
from assistant_support import SameDatabase, executor_of, features_of

from orylunex.actors.models import actor_ref
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.services import build_services


@pytest.fixture
def work(services):
    """The project the agents of the tests are members of."""
    return services.projects.add("Work", color="blue", code="WK")


@pytest.fixture
def add(services, work):
    """Adds a task to WK, as a person would."""
    return lambda title, **fields: services.tasks.add(title, **{"project_id": work.id, **fields})


@pytest.fixture
def gateway_of(db, tmp_path, clock):
    """A gateway as `orylunex mcp` builds it, over the test database."""

    def make(*, max_changes=200, max_files_bytes=None):
        def features(database, agent):
            built = build_services(
                database,
                tmp_path / "files",
                clock=clock,
                via="assistant",
                actor=actor_ref(agent),
                max_files_bytes=max_files_bytes,
                executor=executor_of(database, tmp_path / "files", clock),
            )
            return features_of(built)

        return AgentGateway(SameDatabase(db), max_changes, features, clock)

    return make


@pytest.fixture
def connect(services, work, gateway_of):
    """An agent and its connection: `projects` its memberships (project id -> role), by default `role` in WK. The
    connection authenticates and reads the memberships at each call, as over stdio. Returns the call function; its
    `.agent`, `.token` and `.gateway` are there for the tests that need them."""

    def make(role="pm", *, projects=None, name="bot", max_changes=200, max_files_bytes=None, gateway=None, token=None):
        """`gateway`: that of another connection, as in one process; with `token`, the agent of that connection."""
        if token is None:
            made = services.actors.add_agent(name, {work.id: role} if projects is None else projects)
            agent, token = made.actor, made.token
        else:
            agent = services.actors.get(gateway.last_agent)
        gateway = gateway or gateway_of(max_changes=max_changes, max_files_bytes=max_files_bytes)
        credentials = Credentials(agent.public_id, token)

        def call(tool, **arguments):
            return json.loads(gateway.session(credentials).call(tool, arguments))

        call.agent, call.token, call.gateway, call.credentials = agent, token, gateway, credentials
        gateway.last_agent = agent.id
        return call

    return make


@pytest.fixture
def ask(connect):
    """Calls a tool as a viewer of WK and returns its answer."""
    return connect("viewer", name="viewer-bot")


@pytest.fixture
def do(connect):
    """Calls a tool as a project manager of WK and returns its answer."""
    return connect("pm", name="pm-bot")


@pytest.fixture
def agent(connect):
    """A developer of WK, dev-bot."""
    return connect("developer", name="dev-bot")


@pytest.fixture
def stored(db):
    """Every row a write can touch, to show that a refused call left nothing behind."""
    tables = ("tasks", "contents", "projects", "project_statuses", "task_dependencies", "events", "sqlite_sequence")
    return lambda: {table: [tuple(row) for row in db.query(f"SELECT * FROM {table}")] for table in tables}


@pytest.fixture
def last_question(db):
    """The id of the newest question (an agent is not told the ids of its questions)."""
    return lambda: db.query("SELECT max(id) AS id FROM questions")[0]["id"]


@pytest.fixture
def over_mcp():
    """Runs `talk(client)` against the MCP server of the agent of a `connect` call, as serve_stdio builds it."""
    import anyio
    import anyio.to_thread
    from mcp.client import Client

    from orylunex.assistant import server

    def run(call, talk):
        limiter = anyio.CapacityLimiter(1)

        async def resolve():
            return await anyio.to_thread.run_sync(server.later_session, call.gateway, call.credentials, limiter=limiter)

        async def main():
            server.current_session.set(call.gateway.session(call.credentials))
            async with Client(server.OrylunexServer(resolve, limiter)) as client:
                return await talk(client)

        return anyio.run(main)

    return run
