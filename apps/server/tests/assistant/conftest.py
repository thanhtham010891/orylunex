"""An agent as `orylunex mcp` serves it: AgentGateway over the test database, the agent the PM of project WK
(`work`) unless a test says otherwise. Tasks the tests make for the agent go into WK with `add`: Home and the other
projects are outside."""

import json

import pytest
from assistant_support import SameDatabase, executor_of, features_of
from teammates import add_teammate

from orylunex.actors.models import actor_ref
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.services import build_services


@pytest.fixture
def work(services):
    """The project the agents of the tests are members of."""
    return services.projects.add("Work", color="blue", code="WK")


@pytest.fixture
def add(db, services, work, tmp_path, clock):
    """Adds a task to WK, as an agent that is gone since would: the PM works on it, whoever has it."""
    gone = build_services(db, tmp_path / "files", clock=clock, via="assistant")
    return lambda title, **fields: gone.tasks.add(title, **{"project_id": work.id, **fields})


@pytest.fixture
def wrote(services, work):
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
    """A PM and its connection: `projects` those it is the PM of (ids), by default WK. The connection authenticates and
    reads the memberships at each call, as over stdio. Returns the call function; its `.agent`, `.token` and `.gateway`
    are there for the tests that need them."""

    def make(*, projects=None, name="bot", max_changes=200, max_files_bytes=None, gateway=None, token=None):
        """`gateway`: that of another connection, as in one process; with `token`, the agent of that connection."""
        if token is None:
            made = services.actors.add_agent(name, dict.fromkeys([work.id] if projects is None else projects, "pm"))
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
def do(connect):
    """Calls a tool as the PM of WK, pm-bot, and returns its answer."""
    return connect(name="pm-bot")


@pytest.fixture
def ask(do):
    """The same, in a test that only reads."""
    return do


@pytest.fixture
def join(db, services, work):
    """A teammate of WK, or of `project`, at work: each call is of a session its PM `pm` opened on the task the call
    names, or else on the one of the call before, or on its first."""

    def make(pm, name="dev-bot", project=None):
        project = project or work.id
        agent = add_teammate(db, services, name, project)

        def first_task():
            sql = "SELECT id FROM tasks WHERE project_id = ? ORDER BY assignee_id IS ? DESC, id LIMIT 1"
            return db.query(sql, (project, agent.id))[0]["id"]

        def credentials(task):
            _, token = services.callers.open(pm.agent.id, agent.id, project, "work", task)
            return Credentials(agent.public_id, token)

        def call(tool, **arguments):
            named = arguments.get("tasks") or [arguments]
            call.task = named[0].get("id") or arguments.get("task") or call.task or first_task()
            # Its PM gave it the task before the session began.
            mine = "UPDATE tasks SET assignee_id = ? WHERE id = ? AND assignee_id IS NULL"
            with db.transaction() as conn:
                conn.execute(mine, (agent.id, call.task))
            return json.loads(pm.gateway.session(credentials(call.task)).call(tool, arguments))

        call.agent, call.gateway, call.task, call.credentials_on = agent, pm.gateway, None, credentials
        return call

    return make


@pytest.fixture
def agent(do, join):
    """A teammate of WK, dev-bot, at work (see `join`)."""
    return join(do)


@pytest.fixture
def stored(db):
    """Every row a write can touch, to show that a refused call left nothing behind."""
    tables = ("tasks", "contents", "projects", "project_statuses", "task_dependencies", "events")
    reads = {table: f"SELECT * FROM {table}" for table in tables}
    reads["sqlite_sequence"] = "SELECT * FROM sqlite_sequence WHERE name <> 'session_tokens'"  # not of a call
    return lambda: {table: [tuple(row) for row in db.query(sql)] for table, sql in reads.items()}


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
