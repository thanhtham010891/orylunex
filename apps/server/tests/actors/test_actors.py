"""Actors: the person and the agents the person adds."""

import hashlib
import sqlite3

import pytest

from orylunex.actors.models import ActorKind
from orylunex.actors.service import MAX_ACTORS, ActorNameTakenError, NotAllowedError
from orylunex.core.db import Database
from orylunex.core.errors import ConflictError, NotFoundError, VersionConflictError
from orylunex.core.migrations import MIGRATIONS
from orylunex.core.sqlfuncs import add_functions
from orylunex.services import build_services


def test_the_person_is_made_with_the_database(services):
    [me] = services.actors.list()
    assert (me.name, me.kind, me.projects, me.public_id) == ("Me", ActorKind.HUMAN, {}, None)


def test_an_agent_is_added_with_an_id_and_a_token_kept_as_its_digest_only(db, services):
    project = services.projects.add("Web")
    added = services.actors.add_agent("dev-bot", {project.id: "Developer"})
    actor = added.actor
    assert (actor.name, actor.kind, actor.projects) == ("dev-bot", ActorKind.AGENT, {project.id: "developer"})
    assert not hasattr(actor, "role")
    assert actor.public_id is not None
    assert len(actor.public_id) == 12
    assert actor.public_id.startswith("act_")
    assert added.token.startswith("oryl_")
    assert len(added.token) > 40
    [row] = db.query("SELECT token_hash FROM actors WHERE id = ?", (actor.id,))
    assert row["token_hash"] == hashlib.sha256(added.token.encode()).hexdigest()
    assert added.token not in str([tuple(r) for r in db.query("SELECT * FROM actors")])
    assert [a.name for a in services.actors.list()] == ["Me", "dev-bot"]


def test_each_agent_has_its_own_id_and_token(services):
    one = services.actors.add_agent("one")
    two = services.actors.add_agent("two")
    assert one.actor.public_id != two.actor.public_id
    assert one.token != two.token


@pytest.mark.parametrize("name", ["dev-bot", "DEV-BOT", "me", "Me"])
def test_a_name_taken_by_an_agent_or_the_person_is_refused(services, name):
    services.actors.add_agent("dev-bot")
    with pytest.raises(ActorNameTakenError):
        services.actors.add_agent(name)


@pytest.mark.parametrize("name", ["", " ", "two words", "-dash", "1bot", "None", "x" * 41, "<b>", "@bot", "a#1"])
def test_a_name_is_one_plain_word(services, name):
    with pytest.raises(ValueError, match="actor's name"):
        services.actors.add_agent(name)


@pytest.mark.parametrize("role", ["boss", "developers", "", "none"])
def test_a_role_is_one_of_the_list(services, role):
    project = services.projects.add("Web")
    with pytest.raises(ValueError, match="role is one of: pm, developer, tester, viewer"):
        services.actors.add_agent("bot", {project.id: role})


def test_an_agent_may_be_in_no_project_yet(services):
    """It then reaches nothing: there is no role in the organization."""
    alone = services.actors.add_agent("bot").actor
    assert (alone.projects, services.actors.memberships(alone.id)) == ({}, [])


def test_the_memberships_carry_the_code_of_each_project(services):
    web, api = services.projects.add("Web", code="WEB"), services.projects.add("API", code="API")
    added = services.actors.add_agent("bot", {web.id: "pm", api.id: "tester"})
    assert sorted(services.actors.memberships(added.actor.id)) == [(web.id, "pm", "WEB"), (api.id, "tester", "API")]


def test_a_role_in_a_project_that_is_not_there_is_refused(services):
    with pytest.raises(NotFoundError, match="Project 9 not found"):
        services.actors.add_agent("bot", {9: "pm"})
    assert [a.name for a in services.actors.list()] == ["Me"]


def test_deleting_a_project_takes_the_roles_in_it_away(services):
    web, api = services.projects.add("Web"), services.projects.add("API")
    added = services.actors.add_agent("bot", {web.id: "pm", api.id: "tester"})
    services.projects.delete(web.id)
    assert services.actors.get(added.actor.id).projects == {api.id: "tester"}


def test_there_is_a_limit_of_actors(services):
    for i in range(MAX_ACTORS - 1):
        services.actors.add_agent(f"bot{i}")
    with pytest.raises(ValueError, match="already"):
        services.actors.add_agent("one-more")


def test_an_agent_connects_with_its_id_and_its_token_only(services):
    added = services.actors.add_agent("dev-bot")
    public_id = added.actor.public_id
    assert public_id is not None
    assert services.actors.authenticate(public_id, added.token).id == added.actor.id
    assert services.actors.authenticate(public_id.upper(), added.token).id == added.actor.id
    other = services.actors.add_agent("qa-bot")
    for who, token in [
        (public_id, other.token),  # another agent's token
        (public_id, added.token + "x"),
        (public_id, ""),
        ("act_00000000", added.token),  # no agent's id
        ("dev-bot", added.token),  # a name is not an id
        ("1", added.token),
    ]:
        with pytest.raises(NotAllowedError, match=r"^Unknown agent id or wrong token$"):
            services.actors.authenticate(who, token)


def test_a_new_token_replaces_the_old_one_at_once(services):
    added = services.actors.add_agent("dev-bot")
    public_id = added.actor.public_id
    assert public_id is not None
    token = services.actors.new_token(public_id)
    assert token != added.token
    with pytest.raises(NotAllowedError):
        services.actors.authenticate(public_id, added.token)
    assert services.actors.authenticate(public_id, token).name == "dev-bot"


def test_a_disabled_agent_cannot_connect_until_enabled_again(services):
    added = services.actors.add_agent("dev-bot")
    public_id = added.actor.public_id
    assert public_id is not None
    assert services.actors.set_disabled(public_id, True).disabled_at is not None
    with pytest.raises(NotAllowedError, match=r"^Unknown agent id or wrong token$"):
        services.actors.authenticate(public_id, added.token)
    assert services.actors.set_disabled(public_id, False).disabled_at is None
    assert services.actors.authenticate(public_id, added.token).name == "dev-bot"


def test_the_memberships_are_set_by_the_person(services):
    web, api = services.projects.add("Web"), services.projects.add("API")
    added = services.actors.add_agent("dev-bot", {web.id: "tester"})
    public_id = added.actor.public_id
    assert public_id is not None
    changed = services.actors.set_access(public_id, projects={api.id: "Viewer"})
    assert changed.projects == {api.id: "viewer"}
    assert services.actors.agent(public_id).projects == {api.id: "viewer"}
    changed = services.actors.set_access(public_id, projects={web.id: "developer", api.id: "pm"})
    assert changed.projects == {web.id: "developer", api.id: "pm"}
    with pytest.raises(ValueError, match="role is one of"):
        services.actors.set_access(public_id, projects={web.id: "boss"})
    with pytest.raises(NotFoundError, match="Project 9 not found"):
        services.actors.set_access(public_id, projects={9: "pm"})
    assert services.actors.agent(public_id).projects == {web.id: "developer", api.id: "pm"}
    assert services.actors.set_access(public_id, projects={}).projects == {}
    with pytest.raises(NotFoundError, match="No agent has the id act_nope"):
        services.actors.set_access("act_nope", projects={})


@pytest.mark.parametrize("specialty", ["x" * 21, "front\nend", "front\tend"])
def test_a_specialty_is_one_line_of_up_to_20_characters(services, specialty):
    web = services.projects.add("Web")
    with pytest.raises(ValueError, match="A specialty is one line of up to 20 characters"):
        services.actors.add_agent("dev-bot", {web.id: "developer"}, {web.id: specialty})
    assert [a.name for a in services.actors.list()] == ["Me"]


def test_a_specialty_is_kept_per_project_and_a_blank_one_is_none(services):
    web, api = services.projects.add("Web"), services.projects.add("API")
    added = services.actors.add_agent("dev-bot", {web.id: "developer", api.id: "tester"}, {web.id: " ui ", api.id: " "})
    assert added.actor.specialties == {web.id: "ui"}
    public_id = added.actor.public_id
    assert public_id is not None
    with pytest.raises(ValueError, match="not project"):
        services.actors.set_access(public_id, projects={web.id: "developer"}, specialties={api.id: "e2e"})
    changed = services.actors.set_access(public_id, projects={api.id: "tester"}, specialties={api.id: "e2e"})
    assert (changed.projects, changed.specialties) == ({api.id: "tester"}, {api.id: "e2e"})


def test_each_change_of_an_agent_moves_its_version_on_and_a_stale_one_is_refused(services):
    """Two people changing one agent do not silently undo each other's change."""
    web = services.projects.add("Web").id
    public_id = services.actors.add_agent("dev-bot").actor.public_id
    assert public_id is not None
    assert services.actors.agent(public_id).version == 1
    assert services.actors.set_access(public_id, projects={web: "tester"}, expected_version=1).version == 2
    assert services.actors.set_access(public_id, projects={web: "tester"}, expected_version=2).version == 2
    assert services.actors.set_disabled(public_id, True, expected_version=2).version == 3
    services.actors.new_token(public_id, expected_version=3)
    assert services.actors.agent(public_id).version == 4
    for change in (
        lambda: services.actors.set_access(public_id, projects={web: "pm"}, expected_version=3),
        lambda: services.actors.set_disabled(public_id, False, expected_version=3),
        lambda: services.actors.new_token(public_id, expected_version=3),
    ):
        with pytest.raises(VersionConflictError) as refused:
            change()
        assert refused.value.current == services.actors.agent(public_id)
    agent = services.actors.agent(public_id)
    assert (agent.projects, agent.disabled_at is not None, agent.version) == ({web: "tester"}, True, 4)


def test_a_change_written_between_the_read_and_the_write_is_not_undone(services, monkeypatch):
    """The version is checked by the write itself, so a change saved after the agent was read still wins."""
    web = services.projects.add("Web").id
    public_id = services.actors.add_agent("dev-bot").actor.public_id
    assert public_id is not None
    repository = services.actors._actors
    write = repository.set_access

    def meanwhile(actor_id: int, version: int, projects: dict[int, str], specialties=None) -> bool:
        assert write(actor_id, version, {web: "viewer"})  # another writer, first
        return write(actor_id, version, projects, specialties)

    monkeypatch.setattr(repository, "set_access", meanwhile)
    with pytest.raises(VersionConflictError) as refused:
        services.actors.set_access(public_id, projects={web: "pm"})
    assert (refused.value.current.projects, refused.value.current.version) == ({web: "viewer"}, 2)


def test_only_an_agent_that_did_nothing_is_removed(services):
    idle = services.actors.add_agent("idle")
    busy = services.actors.add_agent("busy")
    services.tasks.add("T", assignee_id=busy.actor.id)
    assert idle.actor.public_id is not None
    assert busy.actor.public_id is not None
    services.actors.remove(idle.actor.public_id)
    with pytest.raises(ConflictError, match="disable it instead"):
        services.actors.remove(busy.actor.public_id)
    assert [a.name for a in services.actors.list()] == ["Me", "busy"]


def test_the_agents_made_before_get_an_id_and_a_role_of_the_list_but_no_token(tmp_path):
    """Migration 10, on a database of version 9 with agents that named themselves."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    add_functions(conn)  # the earlier migrations use the app's own SQL functions
    for script in MIGRATIONS[:9]:
        conn.executescript(script)
    conn.executescript(
        "INSERT INTO actors (name, kind, role, created_at) VALUES"
        " ('dev', 'agent', 'Developer', 't'), ('boss', 'agent', 'manager', 't'), ('anon', 'agent', '', 't'),"
        " ('eyes', 'agent', 'Viewer', 't');"
        " PRAGMA user_version = 9;"
    )
    conn.executescript(MIGRATIONS[9])  # migration 10 only: a later one drops the role
    rows = [
        dict(zip(("name", "role", "public_id", "token_hash"), row, strict=True))
        for row in conn.execute("SELECT name, role, public_id, token_hash FROM actors ORDER BY id")
    ]
    conn.close()
    assert [(r["name"], r["role"], r["token_hash"]) for r in rows] == [
        ("Me", "", None),
        ("dev", "developer", None),
        ("boss", "pm", None),
        ("anon", "pm", None),
        ("eyes", "viewer", None),
    ]
    ids = [r["public_id"] for r in rows]
    assert ids[0] is None
    assert all(i and len(i) == 12 and i.startswith("act_") for i in ids[1:])
    assert len(set(ids[1:])) == 4


def test_the_api_lists_the_actors_without_their_ids_or_tokens(client, tmp_path):
    db = Database(tmp_path / "orylunex.db")  # the app's database
    try:
        build_services(db, tmp_path / "files").actors.add_agent("dev-bot")
    finally:
        db.close()
    res = client.get("/api/actors")
    assert res.status_code == 200
    assert res.json() == [
        {"id": 1, "name": "Me", "kind": "human", "access": "admin", "disabled": False, "version": 1},
        {"id": 2, "name": "dev-bot", "kind": "agent"},
    ]
