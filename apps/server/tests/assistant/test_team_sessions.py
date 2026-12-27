"""What a PM run by hand asks: `has_work`, the seen marks
`my_work` moves, `my_work.comments_on_yours` and `work_cycle`. Records are made by the owner through the services, or
by other agents through their tools."""

import json
import logging
import re
import sqlite3
import time
from datetime import date, timedelta

import pytest
from assistant_support import SameDatabase, features_of

from orylunex.actors.models import actor_ref
from orylunex.assistant import prompts, repository
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.core.db import BUSY_TIMEOUT_MS, Database
from orylunex.services import build_services
from orylunex.tasks.models import TaskType

QUIET = {"work": False}


@pytest.fixture
def team(connect, join):
    """The PM of WK and two teammates, dev-bot and test-bot (one process)."""
    pm = connect(name="pm-bot")
    dev = join(pm, "dev-bot")
    tester = join(pm, "test-bot")
    return pm, dev, tester


def caught_up(pm):
    """The PM read its work: its marks are where the history is now."""
    pm("my_work")


def new(call):
    return call("has_work").get("new", [])


# ---------------- reasons ----------------


def test_a_new_member_is_told_it_joined_until_its_first_my_work(team):
    pm, _, _ = team
    assert pm("has_work") == {"work": True, "new": ["joined"], "actionable": 0, "questions_waiting": 0}
    caught_up(pm)
    assert pm("has_work") == QUIET


def test_a_teammate_made_the_pm_is_joined(db, team):
    """Its mark of before, as a teammate's, does not count."""
    pm, _, _ = team
    caught_up(pm)
    db.query("UPDATE agent_seen SET role = 'teammate'")
    assert new(pm) == ["joined"]
    caught_up(pm)
    assert pm("has_work") == QUIET


def test_assigned_for_a_task_created_assigned_and_for_one_moved_into_the_project(services, add, team):
    pm, _, tester = team
    caught_up(pm)
    add("Theirs", assignee_id=tester.agent.id)
    assert new(pm) == ["project"]
    add("Accept", assignee_id=pm.agent.id)
    assert pm("has_work") == {
        "work": True,
        "new": ["assigned", "project"],
        "actionable": 1,
        "questions_waiting": 0,
    }
    caught_up(pm)
    old = pm("has_work")
    assert (old["work"], old["new"], old["actionable"]) == (True, [], 1)  # old work still counts
    home = services.tasks.add("Elsewhere", assignee_id=pm.agent.id)
    caught_up(pm)
    services.tasks.update(home.id, project_id=add("x").project_id)
    assert "assigned" in new(pm)


def test_a_task_handed_on_by_a_teammate_is_assigned(add, team):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    session = dev.gateway.session(dev.credentials_on(task.id))
    session.call("add_comment", {"id": task.id, "body": "Built"})
    caught_up(pm)
    hand = {"id": task.id, "version": task.version, "assignee_id": pm.agent.id}
    session.call("update_tasks", {"tasks": [hand]})
    assert new(pm) == ["assigned", "project"]


def test_the_agent_s_own_changes_never_count(add, team):
    pm, _, _ = team
    caught_up(pm)
    pm("create_tasks", project="WK", tasks=[{"title": "Mine", "assignee_id": pm.agent.id}])
    task = add("Other")
    caught_up(pm)
    pm("add_comment", id=task.id, body=f"Note to @{pm.agent.id}")
    assert new(pm) == []


def test_answered_when_a_person_answers(services, add, team, last_question):
    pm, _, _ = team
    task = add("Plan", assignee_id=pm.agent.id)
    pm("ask_human", id=task.id, question="Which colour?")
    caught_up(pm)
    services.questions.answer(last_question(), "Blue")
    assert "answered" in new(pm)
    assert pm("my_work")["answered"][0]["answer"] == "Blue"
    assert "answered" not in new(pm)


def test_commented_on_a_task_of_its_own_and_shown_in_my_work(services, add, team):
    pm, dev, _ = team
    mine = add("Accept", assignee_id=pm.agent.id)
    caught_up(pm)
    services.comments.add(mine.id, "Please hurry")
    assert new(pm) == ["commented", "project"]
    found = pm("my_work")["comments_on_yours"]
    assert [(c["task"]["id"], c["comment"]) for c in found] == [(mine.id, "Please hurry")]
    assert found[0]["by"] == {"id": 1, "name": "Me", "kind": "person"}
    assert new(pm) == []
    dev("add_comment", id=mine.id, body="Me too")
    assert [(c["comment"], c["by"]["name"]) for c in pm("my_work")["comments_on_yours"]] == [("Me too", "dev-bot")]


def test_comments_on_yours_leaves_out_its_own_finished_and_others_tasks(services, add, team):
    pm, _, tester = team
    mine, done = add("Accept", assignee_id=pm.agent.id), add("Old", assignee_id=pm.agent.id)
    theirs = add("Check", assignee_id=tester.agent.id)
    services.tasks.update(done.id, status="done")
    caught_up(pm)
    pm("add_comment", id=mine.id, body="My own note")
    services.comments.add(done.id, "On a finished one")
    services.comments.add(theirs.id, "On the teammate's")
    assert pm("my_work").get("comments_on_yours") is None


def test_comments_on_yours_without_a_mark_are_those_of_the_last_week(services, add, team, clock):
    pm, _, _ = team
    mine = add("Accept", assignee_id=pm.agent.id)
    services.comments.add(mine.id, "Old")
    clock.now += timedelta(days=8)
    services.comments.add(mine.id, "New")
    assert [c["comment"] for c in pm("my_work")["comments_on_yours"]] == ["New"]


def test_mentioned_when_a_comment_calls_it(services, add, team):
    pm, _, _ = team
    task = add("Somebody's")
    caught_up(pm)
    services.comments.add(task.id, f"@{pm.agent.id} look")
    assert new(pm) == ["mentioned", "project"]


def test_a_pm_s_own_changes_never_count(add, team):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    caught_up(pm)
    pm("add_comment", id=task.id, body="Go")
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, "priority": "high"}])
    assert pm("has_work") == QUIET


def test_what_woke_a_loop_that_was_off_for_longer_than_a_week_is_shown(services, add, team, clock, last_question):
    pm, _, _ = team
    task = add("Plan", assignee_id=pm.agent.id)
    pm("ask_human", id=task.id, question="Which?")
    caught_up(pm)
    clock.now += timedelta(minutes=1)
    services.comments.add(task.id, f"@{pm.agent.id} look")
    services.questions.answer(last_question(), "This one")
    clock.now += timedelta(days=8)
    assert {"answered", "mentioned"} <= set(new(pm))
    found = pm("my_work")
    assert [m["comment"] for m in found["mentioned_you"]] == [f"@{pm.agent.id} look"]
    assert len(found["answered"]) == 1
    found = pm("my_work")  # read now: what is older than a week goes
    assert "mentioned_you" not in found and "answered" not in found


def test_question_and_questions_waiting(add, team):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    caught_up(pm)
    dev("ask_human", id=task.id, question="Which?")
    assert pm("has_work") == {"work": True, "new": ["question", "project"], "actionable": 0, "questions_waiting": 1}
    caught_up(pm)
    assert pm("has_work") == {"work": True, "new": [], "actionable": 0, "questions_waiting": 1}


def test_brief_when_the_brief_changes(services, work, team):
    pm, _, _ = team
    caught_up(pm)
    services.projects.update(work.id, description="# New brief")
    assert new(pm) == ["brief"]


def test_project_after_a_task_is_blocked_or_trashed(services, add, team):
    pm, dev, _ = team
    first, second = add("First", assignee_id=dev.agent.id), add("Second", assignee_id=dev.agent.id)
    caught_up(pm)
    services.dependencies.add(second.id, first.id)
    assert new(pm) == ["project"]
    caught_up(pm)
    services.tasks.delete(first.id)
    assert new(pm) == ["project"]


def test_due_after_an_hour_without_my_work(team, clock):
    pm, _, _ = team
    caught_up(pm)
    clock.now += timedelta(minutes=60)
    assert pm("has_work") == QUIET
    clock.now += timedelta(minutes=1)
    assert new(pm) == ["due"]
    caught_up(pm)
    assert pm("has_work") == QUIET


def test_a_paused_project_counts_nothing_until_resumed(services, work, add, team):
    pm, _, _ = team
    caught_up(pm)
    services.projects.set_agents_paused(work.id, True)
    add("Accept", assignee_id=pm.agent.id)
    assert pm("has_work") == QUIET
    caught_up(pm)  # covers nothing of a paused project: its mark stays
    services.projects.set_agents_paused(work.id, False)
    assert new(pm) == ["assigned", "project"]


def test_has_work_writes_nothing(db, add, team):
    pm, _, _ = team
    add("Accept", assignee_id=pm.agent.id)

    def state():
        return [tuple(r) for t in ("agent_seen", "project_changes", "events") for r in db.query(f"SELECT * FROM {t}")]

    before, changes = state(), db._conn.total_changes
    pm("has_work")
    assert (state(), db._conn.total_changes) == (before, changes)


# ---------------- counts ----------------


def test_actionable_leaves_out_what_the_agent_cannot_act_on(services, work, add, team):
    pm, _, tester = team
    me = {"assignee_id": pm.agent.id}
    add("Ready", **me)
    services.tasks.update(add("Done", **me).id, status="done")
    services.tasks.update(add("Paused", **me).id, status="pending")
    add("Gate", type=TaskType.MILESTONE, due=date(2026, 12, 20), **me)
    blocker, blocked = add("Blocker"), add("Blocked", **me)
    services.dependencies.add(blocked.id, blocker.id)
    outside = services.projects.add("Outside", code="OU")
    far = services.tasks.add("Far", project_id=outside.id)
    held = add("Held", **me)
    services.dependencies.add(held.id, far.id)
    asked = add("Asked", **me)
    pm("ask_human", id=asked.id, question="Which?")
    add("Theirs", assignee_id=tester.agent.id)
    assert pm("has_work")["actionable"] == 1
    services.tasks.update(far.id, status="done")
    assert pm("has_work")["actionable"] == 2


# ---------------- marks ----------------


def test_an_event_made_while_my_work_reads_is_new_again(services, add, team, monkeypatch):
    pm, _, _ = team
    mine = add("Accept", assignee_id=pm.agent.id)
    caught_up(pm)
    newest = repository.SeenMarks.newest_event_id

    def then_a_comment(self):
        top = newest(self)
        monkeypatch.setattr(repository.SeenMarks, "newest_event_id", newest)
        services.comments.add(mine.id, "Just in")
        return top

    monkeypatch.setattr(repository.SeenMarks, "newest_event_id", then_a_comment)
    pm("my_work")
    assert new(pm) == ["commented", "project"]


def test_the_mark_write_counts_no_change(db, team):
    pm, _, _ = team
    pm("my_work")
    assert db.query("SELECT COUNT(*) FROM project_changes")[0][0] == 0
    assert db.query("SELECT COUNT(*) FROM agent_seen")[0][0] == 1


def test_leaving_a_project_deletes_its_mark(services, work, db, team):
    pm, _, _ = team
    other = services.projects.add("Other", code="OT")
    services.actors.set_access(pm.agent.public_id, projects={work.id: "pm", other.id: "pm"})
    caught_up(pm)
    services.actors.set_access(pm.agent.public_id, projects={work.id: "pm"})
    assert [tuple(r) for r in db.query("SELECT project_id, role FROM agent_seen")] == [(work.id, "pm")]


@pytest.mark.parametrize("change", ["left", "deleted"])
def test_a_membership_ended_before_the_mark_is_written(services, work, db, team, monkeypatch, change):
    """Between `my_work`'s data and its mark's write: a project left gets no mark back, a deleted one gives no
    error."""
    pm, _, _ = team
    record = repository.SeenMarks.record

    def meanwhile(conn, actor_id, marks):
        if change == "left":
            services.actors.set_access(pm.agent.public_id, projects={})
        else:
            services.projects.delete(work.id)
        record(conn, actor_id, marks)

    monkeypatch.setattr(repository.SeenMarks, "record", staticmethod(meanwhile))
    pm("my_work")
    assert db.query("SELECT COUNT(*) FROM agent_seen")[0][0] == 0


@pytest.fixture
def on_file(tmp_path, clock):
    """An agent's session over a database file, as `orylunex mcp` opens it, with a second connection to hold the
    lock."""
    path = tmp_path / "org.db"
    owner_db = Database(path)
    owner = build_services(owner_db, tmp_path / "files", clock=clock)
    project = owner.projects.add("Work", code="WK")
    made = owner.actors.add_agent("pm-bot", {project.id: "pm"})
    task = owner.tasks.add("Build", project_id=project.id, assignee_id=made.actor.id)

    def gateway(write=True):
        db = Database.open_existing(path, write=write)

        def features(database, agent):
            return features_of(build_services(database, tmp_path / "files", clock=clock, actor=actor_ref(agent)))

        return AgentGateway(SameDatabase(db), 200, features), db

    yield owner, owner_db, gateway, Credentials(made.actor.public_id, made.token), task
    owner_db.close()


def test_a_held_lock_leaves_my_work_answered_and_the_work_new(on_file):
    _owner, owner_db, gateway, credentials, task = on_file
    agent_gateway, db = gateway()
    holder = sqlite3.connect(owner_db._path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        answer = json.loads(agent_gateway.session(credentials).call("my_work", {}))
        assert time.monotonic() - started < 1.0
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert answer["tasks"][0]["id"] == task.id
    assert db.query("SELECT COUNT(*) FROM agent_seen")[0][0] == 0
    assert json.loads(agent_gateway.session(credentials).call("has_work", {}))["new"] == ["joined"]
    assert db._conn.execute("PRAGMA busy_timeout").fetchone()[0] == BUSY_TIMEOUT_MS
    db.close()


def test_a_read_only_database_leaves_my_work_answered_and_the_work_new(db, add, team, monkeypatch):
    pm, _, _ = team
    add("Build", assignee_id=pm.agent.id)
    monkeypatch.setattr(db, "_writes", False)  # as open_existing(write=False) leaves it
    db._conn.execute("PRAGMA query_only = ON")
    try:
        assert [t["title"] for t in pm("my_work")["tasks"]] == ["Build"]
        assert new(pm) == ["joined"]
    finally:
        db._conn.execute("PRAGMA query_only = OFF")
    assert db.query("SELECT 1 FROM agent_seen") == []


def test_try_write_puts_back_the_usual_wait(tmp_path):
    db = Database(tmp_path / "x.db")
    with db.try_write() as conn:
        assert conn is not None
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 250
    assert db._conn.execute("PRAGMA busy_timeout").fetchone()[0] == BUSY_TIMEOUT_MS
    with pytest.raises(ValueError), db.try_write():
        raise ValueError
    assert db._conn.execute("PRAGMA busy_timeout").fetchone()[0] == BUSY_TIMEOUT_MS
    with db.transaction(), pytest.raises(RuntimeError), db.try_write():
        pass
    db.close()


# ---------------- work_cycle ----------------


def cycle_of(session):
    return next(p for p in session.prompts() if p.name == "work_cycle").message({})


def test_the_cycle_says_what_has_work_found_before_my_work_moves_the_marks(add, team):
    pm, _, _ = team
    caught_up(pm)
    add("Accept", assignee_id=pm.agent.id)
    session = pm.gateway.session(pm.credentials)
    text = cycle_of(session)
    assert text.startswith(prompts.CYCLE_START)
    assert "Found now: assigned, project. 1 task you can act on." in text
    assert "## As the PM of WK\nRead the Brief (`get_brief`)" in text and "- question:" in text
    assert text.endswith("Stop when nothing more can move forward.")
    caught_up(pm)
    assert "Found now: nothing new. 1 task you can act on." in cycle_of(pm.gateway.session(pm.credentials))


def test_the_cycle_names_the_projects_of_the_pm(services, work, connect):
    other = services.projects.add("Delta", code="DE")
    agent = connect(projects=[work.id, other.id], name="many")
    assert "## As the PM of DE, WK\n" in cycle_of(agent.gateway.session(agent.credentials))


def test_the_cycle_names_only_tools_the_agent_has(team):
    """What it names between backticks is a tool, or a part of the answer of `my_work`."""
    pm, _, _ = team
    session = pm.gateway.session(pm.credentials)
    named = set(re.findall(r"`([a-z_]+)`", cycle_of(session)))
    assert named and named <= {t.name for t in session.tools()}


def test_the_cycle_stays_under_its_limit(services, connect):
    projects = [services.projects.add(f"P{n}", code=f"C{n:09d}").id for n in range(100)]
    agent = connect(projects=projects, name="busy")
    text = cycle_of(agent.gateway.session(agent.credentials))
    assert len(text) <= prompts.MAX_CYCLE_LENGTH
    assert "C000000099" in text


def test_a_teammate_is_offered_no_cycle(add, team):
    _, dev, _ = team
    assert dev.gateway.session(dev.credentials_on(add("Build").id)).prompts() == []


# ---------------- isolation ----------------


def answers_of_a_team(tmp_path, with_outside):
    """The same story in WK, with or without a busy world outside it, before the agents' marks and after each: another
    project with its own agents, tasks assigned and commented, questions, the trash, and tasks of Home.
    Returns what the loops of two PMs, of WK and of one more project, read."""
    from datetime import UTC, datetime

    class Clock:
        now = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

        def __call__(self):
            return self.now

    clock = Clock()
    db = Database(":memory:")
    owner = build_services(db, tmp_path / "files", clock=clock)
    if with_outside:
        far = owner.projects.add("Zulu", code="ZU")
        zulu = owner.actors.add_agent("zulu-bot", {far.id: "pm"}).actor

    def outside():
        if not with_outside:
            return
        for n in range(5):
            task = owner.tasks.add(f"Zulu {n}", project_id=far.id, assignee_id=zulu.id)
            owner.comments.add(task.id, f"@{zulu.id} look")
            owner.questions.ask(task.id, "Why?", recipient_id=zulu.id)
        owner.tasks.add("Zulu free", project_id=far.id)
        owner.tasks.delete(task.id)
        owner.projects.update(far.id, description=f"Brief at {clock.now}")
        owner.tasks.add("Homeonly")

    outside()
    work = owner.projects.add("Work", code="WK")
    quiet = owner.projects.add("Quiet", code="QU")
    pm, other = (owner.actors.add_agent(n, {p.id: "pm"}) for n, p in (("pm-bot", work), ("quiet-bot", quiet)))

    def features(database, agent):
        return features_of(build_services(database, tmp_path / "files", clock=clock, actor=actor_ref(agent)))

    gateway = AgentGateway(SameDatabase(db), 200, features)
    sessions = {name: Credentials(m.actor.public_id, m.token) for name, m in (("pm", pm), ("other", other))}

    def read():
        found = []
        for credentials in sessions.values():
            session = gateway.session(credentials)
            found += [session.call("has_work", {}), cycle_of(session)]
        return found

    seen_answers = read()
    for credentials in sessions.values():
        gateway.session(credentials).call("my_work", {})
    outside()
    seen_answers += read()
    task = owner.tasks.add("Build", project_id=work.id, assignee_id=pm.actor.id)
    owner.comments.add(task.id, "Go")
    seen_answers += read()
    clock.now += timedelta(minutes=61)
    seen_answers += read()
    db.close()
    return seen_answers


def test_the_answers_are_the_same_bytes_whatever_exists_outside(tmp_path):
    alone = answers_of_a_team(tmp_path / "alone", with_outside=False)
    crowded = answers_of_a_team(tmp_path / "crowded", with_outside=True)
    assert crowded == alone
    assert alone.count('{"work":false}') == 3  # caught up, whatever happened outside since
    assert any('"commented"' in a for a in alone) and any('"due"' in a for a in alone)


def test_has_work_runs_as_many_statements_for_1_and_for_50_projects(services, connect):
    from orylunex.core.sqlfuncs import count_queries

    def statements(n):
        projects = [services.projects.add(f"S{n}-{i}", code=f"S{n}X{i}").id for i in range(n)]
        agent = connect(projects=projects, name=f"agent-{n}")
        agent("my_work")
        agent("has_work")  # warm-up
        with count_queries() as count:
            agent("has_work")
        return count.statements

    assert statements(1) == statements(50)


# ---------------- the edges of the bookkeeping ----------------


def test_a_mark_write_that_fails_is_logged_by_its_type_and_my_work_answers(add, team, monkeypatch, caplog):
    pm, _, _ = team
    add("Build", assignee_id=pm.agent.id)
    caplog.set_level(logging.INFO, "orylunex.assistant")

    def broken(conn, actor_id, marks):
        raise sqlite3.IntegrityError("secret detail")

    monkeypatch.setattr(repository.SeenMarks, "record", staticmethod(broken))
    assert pm("my_work")["tasks"][0]["title"] == "Build"
    assert "IntegrityError" in caplog.text and "secret" not in caplog.text
    assert new(pm) == ["joined"]


def test_work_is_left_for_later_only_inside_a_call(services):
    from orylunex.assistant.access.binding import Access

    access = Access(features_of(services))
    with pytest.raises(RuntimeError):
        access.later(lambda conn: None)
    with pytest.raises(RuntimeError):
        _ = access.seen


@pytest.mark.parametrize(
    ("found", "line"),
    [
        ({"work": False}, "Found now: nothing new."),
        ({"work": True, "new": ["brief"], "actionable": 0, "questions_waiting": 0}, "Found now: brief."),
        (
            {"work": True, "new": [], "actionable": 2, "questions_waiting": 1},
            "Found now: nothing new. 2 tasks you can act on. 1 question waits for your answer.",
        ),
        (
            {"work": True, "new": ["question"], "actionable": 1, "questions_waiting": 3},
            "Found now: question. 1 task you can act on. 3 questions wait for your answer.",
        ),
    ],
)
def test_the_found_now_line(found, line):
    assert prompts.found_now(found) == line


def test_a_cycle_that_cannot_ask_has_work_is_an_mcp_error(team, over_mcp, monkeypatch):
    from mcp.shared.exceptions import MCPError
    from mcp_types import INTERNAL_ERROR

    from orylunex.assistant.errors import ToolError
    from orylunex.assistant.gateway import AgentSession

    pm, _, _ = team

    def busy(self):
        raise ToolError("Orylunex is busy and nothing was done. Try again in a moment.")

    monkeypatch.setattr(AgentSession, "has_work", busy)

    async def talk(client):
        try:
            return await client.get_prompt("work_cycle", {})
        except MCPError as exc:
            return exc

    refused = over_mcp(pm, talk)
    assert isinstance(refused, MCPError) and refused.error.code == INTERNAL_ERROR


def test_the_work_cycle_over_mcp_is_the_prompt_s_text(team, over_mcp):
    pm, _, _ = team

    async def talk(client):
        return (await client.get_prompt("work_cycle", {})).messages[0].content.text

    assert over_mcp(pm, talk) == cycle_of(pm.gateway.session(pm.credentials))


def test_the_repositories_answer_nothing_for_nothing(db, services):
    from orylunex.team.models import Presence
    from orylunex.team.repository import PresenceRepository, TeamRepository

    assert TeamRepository(db).reasons(1, [], "2026-01-01") == []
    assert TeamRepository(db).actionable_counts([]) == {}
    assert services.comments.on_assigned(1, {}, 10) == ([], 0)
    with pytest.raises(ValueError), db.transaction() as conn:
        PresenceRepository.note(conn, Presence(1))
    assert PresenceRepository(db).of([1]) == {}
