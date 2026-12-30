"""`orylunex mcp --transport http`: MCP over Streamable HTTP, in this process (no port is opened)."""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp_types.version import LATEST_MODERN_VERSION
from starlette.testclient import TestClient

from orylunex.assistant import http
from orylunex.assistant.http import build_app
from orylunex.core.limits import MAX_FAILURES, FailureLimit

ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.fixture
def served(services, work, gateway_of):
    """The app of the HTTP transport over the test database, for agents that are each the PM of a project: the first,
    of WK."""
    gateway = gateway_of()

    def agent(name, leads=True):
        led = {} if not leads else {work.id: "pm"}
        if leads and services.actors.project_states([work.id])[work.id][0] is not None:
            led = {services.projects.add(f"Of {name}").id: "pm"}
        made = services.actors.add_agent(name, led)
        return {"x-orylunex-agent": made.actor.public_id, "authorization": f"Bearer {made.token}"}

    with TestClient(build_app(gateway, frozenset({"localhost", "testserver"})), base_url="http://localhost") as client:
        yield client, agent


def rpc(client, headers, method, params=None, *, raw=None):
    body = raw if raw is not None else {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", headers={**ACCEPT, **headers}, content=json.dumps(body))


def result(response):
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_an_agent_calls_its_tools(served, add):
    client, agent = served
    dev = agent("dev-bot")
    add("Hello")
    initialized = result(
        rpc(
            client,
            dev,
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
        )
    )
    assert "Work on your own" in initialized["instructions"]
    tools = [t["name"] for t in result(rpc(client, dev, "tools/list"))["tools"]]
    assert "create_tasks" in tools
    found = result(rpc(client, dev, "tools/call", {"name": "find_tasks", "arguments": {}}))
    assert json.loads(found["content"][0]["text"])["tasks"][0]["title"] == "Hello"


def test_each_agent_gets_its_own_instructions_and_tools(served):
    client, agent = served
    idle, pm = agent("idle", leads=False), agent("boss")
    init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    assert "You are in no project" in result(rpc(client, idle, "initialize", init))["instructions"]
    assert "You are in no project" not in result(rpc(client, pm, "initialize", init))["instructions"]
    assert "create_plan" not in [t["name"] for t in result(rpc(client, idle, "tools/list"))["tools"]]
    assert "create_plan" in [t["name"] for t in result(rpc(client, pm, "tools/list"))["tools"]]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"x-orylunex-agent": "act_00000000", "authorization": "Bearer oryl_x"},
        {"authorization": "Bearer oryl_x"},
        "wrong token",
        "no bearer",
        "disabled",
        "a name",
    ],
)
def test_every_failed_authentication_answers_the_same_401(served, services, headers):
    client, agent = served
    if isinstance(headers, str):
        good = agent("dev-bot")
        if headers == "wrong token":
            headers = {**good, "authorization": good["authorization"] + "x"}
        elif headers == "no bearer":
            headers = {**good, "authorization": good["authorization"].removeprefix("Bearer ")}
        elif headers == "disabled":
            services.actors.set_disabled(good["x-orylunex-agent"], True)
            headers = good
        else:
            headers = {**good, "x-orylunex-agent": "dev-bot"}
    refused = rpc(client, headers, "tools/list")
    assert (refused.status_code, refused.json()) == (401, {"error": "unauthorized"})


def test_failures_from_one_address_are_limited_but_a_valid_agent_is_served(served):
    client, agent = served
    good = agent("dev-bot")
    wrong = {**good, "authorization": "Bearer oryl_wrong"}
    codes = [rpc(client, wrong, "tools/list").status_code for _ in range(MAX_FAILURES + 2)]
    assert codes == [401] * MAX_FAILURES + [429, 429]
    assert rpc(client, good, "tools/list").status_code == 200


def test_an_agent_disabled_after_its_token_was_checked_is_refused(served, services, monkeypatch):
    """The check lets nobody in: the session authenticates again."""
    from orylunex.assistant.gateway import AgentGateway

    client, agent = served
    dev = agent("dev-bot")
    real = AgentGateway.check

    def disabled_after(self, credentials):
        real(self, credentials)
        services.actors.set_disabled(dev["x-orylunex-agent"], True)

    monkeypatch.setattr(AgentGateway, "check", disabled_after)
    refused = rpc(client, dev, "tools/list")
    assert (refused.status_code, refused.json()) == (401, {"error": "unauthorized"})


def test_a_refusal_never_waits_for_a_running_tool_call(tmp_path, monkeypatch):
    """Wrong tokens sent in a loop do not stand in the line of the tool calls: they are refused while one runs, on the
    connections of the real command. A second agent's call still waits for its turn."""
    from orylunex.assistant.gateway import AgentGateway, AgentSession
    from orylunex.assistant.policy import SharedPolicy
    from orylunex.cli import agent_features
    from orylunex.core.db import Database
    from orylunex.services import build_services

    db = Database(tmp_path / "org.db")
    services = build_services(db, tmp_path / "files")
    projects = [services.projects.add(name) for name in ("One", "Two")]
    made = [services.actors.add_agent(p.name.lower(), {p.id: "pm"}) for p in projects]
    one, two = ({"x-orylunex-agent": m.actor.public_id, "authorization": f"Bearer {m.token}"} for m in made)
    call = {"name": "find_tasks", "arguments": {}}
    started, finish, order = threading.Event(), threading.Event(), []
    real = AgentSession.answer

    def held(self, name, arguments):
        order.append(self.membership.agent.name)
        started.set()
        assert finish.wait(20)
        return real(self, name, arguments)

    monkeypatch.setattr(AgentSession, "answer", held)
    gateway = AgentGateway(SharedPolicy(tmp_path / "org.db"), 200, agent_features(tmp_path / "files"))
    try:
        with (
            TestClient(build_app(gateway, frozenset({"localhost"})), base_url="http://localhost") as client,
            ThreadPoolExecutor(3) as pool,
        ):
            try:
                first = pool.submit(rpc, client, one, "tools/call", call)
                assert started.wait(10)
                wrong = pool.submit(rpc, client, {**one, "authorization": "Bearer oryl_wrong"}, "tools/list")
                assert wrong.result(timeout=5).status_code == 401
                second = pool.submit(rpc, client, two, "tools/call", call)
                with pytest.raises(TimeoutError):
                    second.result(timeout=0.3)
                assert order == ["one"]
            finally:
                finish.set()
            assert (first.result(10).status_code, second.result(10).status_code) == (200, 200)
            assert order == ["one", "two"]
    finally:
        gateway.close()
        db.close()


def test_the_failure_limit_ends_with_its_minute_and_forgets_the_oldest_addresses(monkeypatch):
    now = [0.0]
    limit = FailureLimit(clock=lambda: now[0])
    for _ in range(MAX_FAILURES):
        limit.failed("10.0.0.1")
    assert (limit.over("10.0.0.1"), limit.over("10.0.0.2")) == (True, False)
    now[0] = 61.0
    assert limit.over("10.0.0.1") is False
    monkeypatch.setattr("orylunex.core.limits.MAX_ADDRESSES", 2)
    for address in ("a", "b", "c"):
        limit.failed(address)
    assert set(limit._failures) == {"b", "c"}


def test_a_database_that_cannot_answer_is_a_503_never_a_401_nor_a_failure(served, monkeypatch):
    """A request with valid credentials is never refused as unauthorized, and does not count against its
    address."""
    import sqlite3

    from orylunex.assistant.gateway import AgentGateway

    client, agent = served
    dev = agent("dev-bot")
    real = AgentGateway.session

    def locked(self, credentials):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(AgentGateway, "session", locked)
    answers = [rpc(client, dev, "tools/list") for _ in range(MAX_FAILURES + 1)]
    assert {(a.status_code, a.json()["error"]) for a in answers} == {(503, "unavailable")}
    monkeypatch.setattr(AgentGateway, "session", real)
    wrong = {**dev, "authorization": "Bearer oryl_wrong"}
    assert rpc(client, wrong, "tools/list").status_code == 401  # the 503s were not counted
    assert rpc(client, dev, "tools/list").status_code == 200


def test_a_file_upgraded_meanwhile_is_opened_again_and_the_agent_served(served, monkeypatch):
    from orylunex.assistant.errors import UPGRADED, UpgradedError
    from orylunex.assistant.gateway import AgentGateway

    client, agent = served
    dev = agent("dev-bot")
    real = AgentGateway.session
    calls = []

    def upgraded_once(self, credentials):
        calls.append(1)
        if len(calls) == 1:
            raise UpgradedError(UPGRADED)
        return real(self, credentials)

    monkeypatch.setattr(AgentGateway, "session", upgraded_once)
    assert rpc(client, dev, "tools/list").status_code == 200
    assert len(calls) == 2

    def upgraded_again(self, credentials):
        raise UpgradedError(UPGRADED)

    monkeypatch.setattr(AgentGateway, "session", upgraded_again)  # opened again, and still not readable
    assert rpc(client, dev, "tools/list").status_code == 503


def test_serve_http_runs_uvicorn_with_the_server_config(gateway_of, monkeypatch):
    import uvicorn

    ran = []

    class Server:
        def __init__(self, config):
            self.config = config

        def run(self):
            ran.append(self.config)

    monkeypatch.setattr(uvicorn, "Server", Server)
    http.serve_http(gateway_of(), "127.0.0.1", 8765, frozenset())
    assert [(c.host, c.port, c.proxy_headers, c.timeout_keep_alive) for c in ran] == [("127.0.0.1", 8765, False, 75)]


def test_a_wrong_host_and_any_origin_are_refused_before_the_agent(served):
    client, agent = served
    good = agent("dev-bot")
    assert rpc(client, {**good, "host": "evil.example"}, "tools/list").status_code == 421
    assert rpc(client, {**good, "host": "LOCALHOST:8765"}, "tools/list").status_code == 200
    assert rpc(client, {**good, "origin": "http://localhost"}, "tools/list").status_code == 403
    assert rpc(client, {"host": "evil.example"}, "tools/list").status_code == 421  # before the 401


def test_a_body_over_4_mib_is_refused_first(served):
    client, _ = served
    big = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"x": "y" * (4 * 1024 * 1024)}}
    assert rpc(client, {"host": "evil.example"}, "", raw=big).status_code == 413


def test_the_token_is_never_logged(served, add, caplog):
    client, agent = served
    dev = agent("dev-bot")
    token = dev["authorization"].removeprefix("Bearer ")
    with caplog.at_level(logging.DEBUG):
        rpc(client, dev, "tools/call", {"name": "find_tasks", "arguments": {}})
        rpc(client, {**dev, "authorization": "Bearer " + token + "x"}, "tools/list")
    assert token not in caplog.text
    assert all(token not in str(record.args) for record in caplog.records)


def test_uvicorn_as_configured_counts_failures_by_the_peer_never_by_x_forwarded_for(services, work, gateway_of):
    """The app as `orylunex mcp --transport http` hands it to uvicorn, from this machine: a caller that changes
    X-Forwarded-For at each try is still limited."""
    config = http.server_config(gateway_of(), "127.0.0.1", 8765, frozenset({"localhost"}))
    config.load()
    wrong = {"x-orylunex-agent": "act_00000000", "authorization": "Bearer oryl_x"}
    with TestClient(config.loaded_app, base_url="http://localhost", client=("127.0.0.1", 5000)) as client:
        codes = [
            rpc(client, {**wrong, "x-forwarded-for": f"10.0.0.{n}"}, "tools/list").status_code
            for n in range(MAX_FAILURES + 1)
        ]
    assert codes == [401] * MAX_FAILURES + [429]


def test_uvicorn_s_access_log_as_configured_shows_neither_the_query_nor_a_header(gateway_of, capsys):
    """uvicorn writes its access line from the client's address, the request line and the status only; the query
    string is cut (core.logs)."""
    import logging.config

    config = http.server_config(gateway_of(), "127.0.0.1", 8765, frozenset())
    names = ["", *config.log_config["loggers"]]  # "": the root logger
    saved = {
        n: (logging.getLogger(n).handlers[:], logging.getLogger(n).level, logging.getLogger(n).propagate) for n in names
    }
    logging.config.dictConfig(config.log_config)
    try:
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "POST", "/mcp?token=oryl_secret", "1.1", 401
        )
    finally:
        for name, (handlers, level, propagate) in saved.items():
            logger = logging.getLogger(name)
            logger.handlers, logger.level, logger.propagate = handlers, level, propagate
    written = capsys.readouterr()
    assert '"POST /mcp HTTP/1.1" 401' in written.out + written.err
    assert "oryl_secret" not in written.out + written.err


def test_memberships_changed_meanwhile_hold_at_the_next_request(served, services, work, add):
    client, agent = served
    dev = agent("dev-bot")
    task = add("Mine")
    call = {"name": "get_task", "arguments": {"id": task.id}}
    assert not result(rpc(client, dev, "tools/call", call)).get("isError")
    services.actors.set_access(dev["x-orylunex-agent"], projects={})
    refused = result(rpc(client, dev, "tools/call", call))
    assert (refused["isError"], refused["content"][0]["text"]) == (True, f"Task {task.id} not found")


# ---------------- the command ----------------


def test_the_command_serves_http_on_the_shared_connection(tmp_path, monkeypatch):
    from orylunex.cli import main
    from orylunex.core.db import Database

    path = tmp_path / "org.db"
    Database(path).close()
    seen = {}

    def serve_http(gateway, host, port, allowed_hosts, full_tracebacks):
        seen.update(host=host, port=port, allowed=allowed_hosts, limit=gateway.maximum, full=full_tracebacks)

    monkeypatch.setattr(http, "serve_http", serve_http)
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "orylunex.lan")
    argv = ["--db", str(path), "mcp", "--transport", "http", "--host", "10.8.0.1", "--port", "9000"]
    assert main([*argv, "--max-changes", "5"]) == 0
    assert (seen["host"], seen["port"], seen["limit"], seen["full"]) == ("10.8.0.1", 9000, 5, False)
    assert {"10.8.0.1", "orylunex.lan", "localhost"} <= seen["allowed"]


@pytest.mark.parametrize(("host", "warned"), [("127.0.0.1", False), ("localhost", False), ("10.8.0.1", True)])
def test_the_command_warns_when_tokens_would_cross_the_network(tmp_path, capsys, monkeypatch, host, warned):
    from orylunex.cli import main
    from orylunex.core.db import Database

    path = tmp_path / "org.db"
    Database(path).close()
    monkeypatch.setattr(http, "serve_http", lambda *_args: None)
    assert main(["--db", str(path), "mcp", "--transport", "http", "--host", host]) == 0
    warning = (
        f"Warning: the server of the agents listens on {host}. Serve it only on a private network or behind HTTPS: the"
        " agents' tokens cross the network as sent.\n"
    )
    assert capsys.readouterr().err == (warning if warned else "")


def test_the_command_refuses_as_over_http_and_needs_it_over_stdio(tmp_path, capsys):
    from orylunex.cli import main

    with pytest.raises(SystemExit):
        main(["--db", str(tmp_path / "x.db"), "mcp", "--transport", "http", "--as", "act_00000000"])
    assert "--as is for stdio" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--db", str(tmp_path / "x.db"), "mcp"])
    assert "--as" in capsys.readouterr().err


def test_the_command_over_http_refuses_a_missing_file(tmp_path, capsys):
    from orylunex.cli import main

    assert main(["--db", str(tmp_path / "none.db"), "mcp", "--transport", "http"]) == 1
    assert "There is no database" in capsys.readouterr().err
    assert not (tmp_path / "none.db").exists()


def test_the_command_over_http_refuses_a_file_of_a_newer_version_and_stops_on_ctrl_c(tmp_path, capsys, monkeypatch):
    import sqlite3

    from orylunex.cli import main
    from orylunex.core.db import Database

    newer = tmp_path / "newer.db"
    conn = sqlite3.connect(newer)
    conn.execute("PRAGMA user_version = 9999")
    conn.close()
    assert main(["--db", str(newer), "mcp", "--transport", "http"]) == 1
    assert "Error:" in capsys.readouterr().err
    path = tmp_path / "org.db"
    Database(path).close()

    def interrupted(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(http, "serve_http", interrupted)
    assert main(["--db", str(path), "mcp", "--transport", "http"]) == 0


def test_server_discover_gives_each_agent_its_own_instructions(served):
    """Newer clients send `server/discover` instead of `initialize`: the SDK would answer with the instructions of
    the last `initialize`, maybe another agent's."""
    client, agent = served
    idle, pm = agent("idle", leads=False), agent("boss")
    init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    result(rpc(client, idle, "initialize", init))
    modern = {"mcp-protocol-version": LATEST_MODERN_VERSION, "mcp-method": "server/discover"}
    envelope = {
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": LATEST_MODERN_VERSION,
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
        }
    }
    assert "You are in no project" not in result(rpc(client, pm | modern, "server/discover", envelope))["instructions"]
    assert "You are in no project" in result(rpc(client, idle | modern, "server/discover", envelope))["instructions"]
