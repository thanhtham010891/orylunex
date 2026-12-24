"""How each transport opens the database (assistant/policy.py)."""

import sqlite3

import pytest

from orylunex.assistant.policy import SharedPolicy, StdioPolicy
from orylunex.core.db import Database, IncompatibleDatabaseError
from orylunex.core.migrations import SCHEMA_VERSION


@pytest.fixture
def org_file(tmp_path):
    path = tmp_path / "org.db"
    db = Database(path)
    db.migrate()
    db.close()
    return path


def writes(db: Database) -> bool:
    try:
        with db.transaction() as tx:
            tx.execute("DELETE FROM deleted_files")
    except sqlite3.OperationalError:
        return False
    return True


def test_over_stdio_the_file_is_read_only_until_a_role_writes_and_never_again_after(org_file):
    policy = StdioPolicy(org_file)
    reading = policy.database(write=False)
    assert policy.database(write=False) is reading
    assert not writes(reading)
    writing = policy.database(write=True)
    assert writing is not reading and writes(writing)
    # Once open to write, it stays so: a demoted agent is stopped by the checks of its roles.
    assert policy.database(write=False) is writing
    policy.reset()
    assert policy.database(write=False) is not writing
    policy.close()
    policy.close()  # closing twice is harmless


def test_over_http_one_connection_that_writes_serves_every_agent(org_file):
    policy = SharedPolicy(org_file)
    first = policy.database(write=False)
    assert policy.database(write=True) is first and writes(first)
    policy.reset()
    again = policy.database(write=False)
    assert again is not first
    policy.close()
    policy.close()


def test_over_http_tokens_are_checked_on_a_connection_of_their_own(org_file):
    """It reads only, stays when the calls' connection is forgotten, and is opened again once the file changed its
    schema."""
    policy = SharedPolicy(org_file)
    calls, checking = policy.database(write=False), policy.checking()
    assert checking is not calls and policy.checking() is checking and not writes(checking)
    policy.reset()
    assert policy.checking() is checking and checking.up_to_date
    with sqlite3.connect(org_file) as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(IncompatibleDatabaseError):  # a newer file is never read by this version
        policy.checking()
    with sqlite3.connect(org_file) as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.close()
    assert policy.checking() is not checking
    policy.close()
    policy.close()


def test_over_stdio_one_connection_does_both(org_file):
    policy = StdioPolicy(org_file)
    assert policy.checking() is policy.database(write=False)
    policy.close()


def test_over_stdio_a_viewer_given_a_role_that_writes_writes_at_its_next_call(org_file, tmp_path):
    """The file opened read-only for a viewer is opened to write at the call after the person gives the
    agent a role that writes; the connection is not restarted."""
    from orylunex.assistant.gateway import AgentGateway, Credentials
    from orylunex.assistant.toolbox import ToolError
    from orylunex.cli import agent_features
    from orylunex.services import build_services

    person = Database(org_file)
    services = build_services(person, tmp_path / "files")
    project = services.projects.add("Work", code="WK")
    made = services.actors.add_agent("bot", {project.id: "viewer"})
    gateway = AgentGateway(StdioPolicy(org_file), 200, agent_features(tmp_path / "files"))
    credentials = Credentials(made.actor.public_id, made.token)

    def create() -> str:
        return gateway.session(credentials).call("create_tasks", {"project": "WK", "tasks": [{"title": "New"}]})

    try:
        with pytest.raises(ToolError, match=r"^There is no tool named create_tasks$"):  # a viewer has none
            create()
        services.actors.set_access(made.actor.public_id, projects={project.id: "developer"})
        assert '"title":"New"' in create()
        assert [t.title for t in services.task_queries.query()] == ["New"]
    finally:
        gateway.close()
        person.close()
