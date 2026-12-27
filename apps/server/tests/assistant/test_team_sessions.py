"""What an agent run by hand asks: `has_work`, the seen marks
`my_work` moves, `my_work.comments_on_yours` and `work_cycle`. Records are made by the owner through the services, or
by other agents through their tools."""

import json
import logging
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
def team(connect):
    """A PM, a developer and a tester of WK, each its own connection (one process)."""
    pm = connect("pm", name="pm-bot")
    dev = connect("developer", name="dev-bot", gateway=pm.gateway)
    tester = connect("tester", name="test-bot", gateway=pm.gateway)
    return pm, dev, tester


def caught_up(*calls):
    """Each agent read its work: its marks are where the history is now."""
    for call in calls:
        call("my_work")


def new(call):
    return call("has_work").get("new", [])


# ---------------- reasons ----------------


def test_a_new_member_is_told_it_joined_until_its_first_my_work(team):
    pm, dev, tester = team
    assert dev("has_work") == {"work": True, "new": ["joined"], "actionable": 0}
    assert pm("has_work") == {"work": True, "new": ["joined"], "actionable": 0, "questions_waiting": 0}
    caught_up(pm, dev, tester)
    assert dev("has_work") == QUIET
    assert tester("has_work") == QUIET


def test_a_changed_role_is_joined_again(services, work, team):
    _, dev, _ = team
    caught_up(dev)
    services.actors.set_access(dev.agent.public_id, projects={work.id: "tester"})
    assert new(dev) == ["joined"]
    caught_up(dev)
    assert dev("has_work") == QUIET


def test_assigned_for_a_task_created_assigned_and_for_one_moved_into_the_project(services, add, team):
    pm, dev, tester = team
    caught_up(pm, dev, tester)
    add("Build", assignee_id=dev.agent.id)
    assert dev("has_work") == {"work": True, "new": ["assigned"], "actionable": 1}
    assert "assigned" not in new(tester)
    caught_up(dev)
    assert dev("has_work") == {"work": True, "new": [], "actionable": 1}  # old work still counts
    home = services.tasks.add("Elsewhere", assignee_id=dev.agent.id)
    caught_up(dev)
    services.tasks.update(home.id, project_id=add("x").project_id)
    assert "assigned" in new(dev)


def test_a_task_assigned_later_by_someone_else_is_assigned(add, team):
    pm, dev, _ = team
    task = add("Build")
    caught_up(pm, dev)
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, "assignee_id": dev.agent.id}])
    assert new(dev) == ["assigned"]


def test_the_agent_s_own_changes_never_count(add, team):
    _, dev, _ = team
    caught_up(dev)
    dev("create_tasks", project="WK", tasks=[{"title": "Mine", "assignee_id": dev.agent.id}])
    task = add("Other")
    caught_up(dev)
    dev("add_comment", id=task.id, body=f"Note to @{dev.agent.id}")
    assert new(dev) == []


def test_answered_when_the_pm_answers(add, team, last_question):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    dev("ask_human", id=task.id, question="Which colour?")
    caught_up(pm, dev)
    pm("answer_question", question_id=last_question(), answer="Blue")
    assert "answered" in new(dev)
    assert dev("my_work")["answered"][0]["answer"] == "Blue"
    assert "answered" not in new(dev)


def test_commented_on_a_task_of_its_own_and_shown_in_my_work(services, add, team):
    pm, dev, _ = team
    mine = add("Build", assignee_id=dev.agent.id)
    caught_up(dev)
    services.comments.add(mine.id, "Please hurry")
    assert new(dev) == ["commented"]
    found = dev("my_work")["comments_on_yours"]
    assert [(c["task"]["id"], c["comment"]) for c in found] == [(mine.id, "Please hurry")]
    assert found[0]["by"] == {"id": 1, "name": "Me", "kind": "person"}
    assert new(dev) == []
    pm("add_comment", id=mine.id, body="Me too")
    assert [(c["comment"], c["by"]["name"]) for c in dev("my_work")["comments_on_yours"]] == [("Me too", "pm-bot")]


def test_comments_on_yours_leaves_out_its_own_finished_and_others_tasks(services, add, team):
    _, dev, tester = team
    mine, done = add("Build", assignee_id=dev.agent.id), add("Old", assignee_id=dev.agent.id)
    theirs = add("Check", assignee_id=tester.agent.id)
    services.tasks.update(done.id, status="done")
    caught_up(dev)
    dev("add_comment", id=mine.id, body="My own note")
    services.comments.add(done.id, "On a finished one")
    services.comments.add(theirs.id, "On the tester's")
    assert dev("my_work").get("comments_on_yours") is None


def test_comments_on_yours_without_a_mark_are_those_of_the_last_week(services, add, team, clock):
    _, dev, _ = team
    mine = add("Build", assignee_id=dev.agent.id)
    services.comments.add(mine.id, "Old")
    clock.now += timedelta(days=8)
    services.comments.add(mine.id, "New")
    assert [c["comment"] for c in dev("my_work")["comments_on_yours"]] == ["New"]


def test_mentioned_when_a_comment_calls_it(services, add, team):
    _, dev, _ = team
    task = add("Somebody's")
    caught_up(dev)
    services.comments.add(task.id, f"@{dev.agent.id} look")
    assert new(dev) == ["mentioned"]


def test_unassigned_for_developers_after_a_release_and_a_task_created_unassigned(add, team, connect):
    pm, dev, tester = team
    other = connect("developer", name="dev-two", gateway=pm.gateway)
    task = add("Build", assignee_id=other.agent.id)
    caught_up(pm, dev, tester, other)
    other("release_task", id=task.id, version=task.version, reason="Stuck")
    assert new(dev) == ["unassigned"]
    assert "unassigned" not in new(tester)
    caught_up(dev)
    add("Fresh")
    assert new(dev) == ["unassigned"]
    caught_up(dev)
    add("Gate", type=TaskType.MILESTONE, due=date(2026, 12, 20))
    assert new(dev) == []


def test_the_agent_s_own_release_is_not_unassigned_for_it(add, team, connect):
    pm, dev, _ = team
    other = connect("developer", name="dev-two", gateway=pm.gateway)
    task = add("Build")
    caught_up(pm, dev, other)
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, "assignee_id": dev.agent.id}])
    assert new(dev) == ["assigned"]
    dev("release_task", id=task.id, version=task.version + 1, reason="Stuck")
    assert dev("has_work") == QUIET
    assert new(other) == ["unassigned"]


def test_a_pm_s_own_changes_never_count(add, team):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    caught_up(pm, dev)
    pm("add_comment", id=task.id, body="Go")
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, "priority": "high"}])
    assert pm("has_work") == QUIET


def test_what_woke_a_loop_that_was_off_for_longer_than_a_week_is_shown(services, add, team, clock, last_question):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    dev("ask_human", id=task.id, question="Which?")
    caught_up(pm, dev)
    clock.now += timedelta(minutes=1)
    services.comments.add(task.id, f"@{dev.agent.id} look")
    pm("answer_question", question_id=last_question(), answer="This one")
    clock.now += timedelta(days=8)
    assert {"answered", "mentioned"} <= set(new(dev))
    found = dev("my_work")
    assert [m["comment"] for m in found["mentioned_you"]] == [f"@{dev.agent.id} look"]
    assert len(found["answered"]) == 1
    found = dev("my_work")  # read now: what is older than a week goes
    assert "mentioned_you" not in found and "answered" not in found


def test_question_and_questions_waiting_for_the_pm_only(add, team):
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    caught_up(pm, dev)
    dev("ask_human", id=task.id, question="Which?")
    assert pm("has_work") == {"work": True, "new": ["question", "project"], "actionable": 0, "questions_waiting": 1}
    caught_up(pm)
    assert pm("has_work") == {"work": True, "new": [], "actionable": 0, "questions_waiting": 1}
    assert "questions_waiting" not in dev("has_work")


def test_brief_when_the_brief_changes(services, work, team):
    pm, dev, _ = team
    caught_up(pm, dev)
    services.projects.update(work.id, description="# New brief")
    assert new(pm) == ["brief"]
    assert new(dev) == []


def test_project_after_a_member_blocks_a_task_or_a_task_is_trashed(services, add, team):
    pm, dev, _ = team
    first, second = add("First", assignee_id=dev.agent.id), add("Second", assignee_id=dev.agent.id)
    caught_up(pm, dev)
    dev("link_tasks", add=[{"task": second.id, "blocked_by": first.id}])
    assert new(pm) == ["project"]
    caught_up(pm)
    services.tasks.delete(first.id)
    assert new(pm) == ["project"]


def test_due_after_an_hour_without_my_work(team, clock):
    pm, dev, _ = team
    caught_up(pm, dev)
    clock.now += timedelta(minutes=60)
    assert pm("has_work") == QUIET
    clock.now += timedelta(minutes=1)
    assert new(pm) == ["due"]
    assert dev("has_work") == QUIET
    caught_up(pm)
    assert pm("has_work") == QUIET


def test_a_paused_project_counts_nothing_until_resumed(services, work, add, team):
    pm, dev, _ = team
    caught_up(pm, dev)
    services.projects.set_agents_paused(work.id, True)
    add("Build", assignee_id=dev.agent.id)
    assert dev("has_work") == QUIET
    caught_up(dev)  # covers nothing of a paused project: its mark stays
    services.projects.set_agents_paused(work.id, False)
    assert dev("has_work") == {"work": True, "new": ["assigned"], "actionable": 1}


def test_a_viewer_is_never_told_of_work(services, add, ask):
    add("Build")
    services.comments.add(add("Talk").id, f"@{ask.agent.id} hello")
    assert ask("has_work") == QUIET
    ask("my_work")
    assert ask("has_work") == QUIET


def test_has_work_writes_nothing(db, add, team):
    pm, dev, _ = team
    add("Build", assignee_id=dev.agent.id)

    def state():
        return [tuple(r) for t in ("agent_seen", "project_changes", "events") for r in db.query(f"SELECT * FROM {t}")]

    before, changes = state(), db._conn.total_changes
    dev("has_work")
    pm("has_work")
    assert (state(), db._conn.total_changes) == (before, changes)


# ---------------- counts ----------------


def test_actionable_leaves_out_what_the_agent_cannot_act_on(services, work, add, team):
    _pm, dev, tester = team
    me = {"assignee_id": dev.agent.id}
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
    dev("ask_human", id=asked.id, question="Which?")
    add("Theirs", assignee_id=tester.agent.id)
    assert dev("has_work")["actionable"] == 1
    services.tasks.update(far.id, status="done")
    assert dev("has_work")["actionable"] == 2


# ---------------- marks ----------------


def test_an_event_made_while_my_work_reads_is_new_again(services, add, team, monkeypatch):
    _, dev, _ = team
    mine = add("Build", assignee_id=dev.agent.id)
    caught_up(dev)
    newest = repository.SeenMarks.newest_event_id

    def then_a_comment(self):
        top = newest(self)
        monkeypatch.setattr(repository.SeenMarks, "newest_event_id", newest)
        services.comments.add(mine.id, "Just in")
        return top

    monkeypatch.setattr(repository.SeenMarks, "newest_event_id", then_a_comment)
    dev("my_work")
    assert new(dev) == ["commented"]


def test_the_mark_write_counts_no_change(db, team):
    _, dev, _ = team
    dev("my_work")
    assert db.query("SELECT COUNT(*) FROM project_changes")[0][0] == 0
    assert db.query("SELECT COUNT(*) FROM agent_seen")[0][0] == 1


def test_leaving_a_project_deletes_its_mark_and_a_role_change_keeps_it(services, work, db, team):
    _, dev, _ = team
    other = services.projects.add("Other", code="OT")
    services.actors.set_access(dev.agent.public_id, projects={work.id: "developer", other.id: "tester"})
    caught_up(dev)
    services.actors.set_access(dev.agent.public_id, projects={work.id: "tester"})
    assert [tuple(r) for r in db.query("SELECT project_id, role FROM agent_seen")] == [(work.id, "developer")]


def test_an_agent_that_only_views_a_project_keeps_no_mark_there(services, work, db, team):
    _, dev, _ = team
    caught_up(dev)
    services.actors.set_access(dev.agent.public_id, projects={work.id: "viewer"})
    assert db.query("SELECT 1 FROM agent_seen") == []
    services.actors.set_access(dev.agent.public_id, projects={work.id: "developer"})
    assert new(dev) == ["joined"]


@pytest.mark.parametrize("change", ["left", "role", "deleted"])
def test_a_membership_changed_before_the_mark_is_written(services, work, db, team, monkeypatch, change):
    """Between `my_work`'s data and its mark's write: a project left gets no mark back, a changed role keeps the old
    mark (so `joined`), a deleted project gives no error."""
    _, dev, _ = team
    record = repository.SeenMarks.record

    def meanwhile(conn, actor_id, marks):
        if change == "left":
            services.actors.set_access(dev.agent.public_id, projects={})
        elif change == "role":
            services.actors.set_access(dev.agent.public_id, projects={work.id: "tester"})
        else:
            services.projects.delete(work.id)
        record(conn, actor_id, marks)

    monkeypatch.setattr(repository.SeenMarks, "record", staticmethod(meanwhile))
    dev("my_work")
    assert db.query("SELECT COUNT(*) FROM agent_seen")[0][0] == 0
    if change == "role":
        monkeypatch.setattr(repository.SeenMarks, "record", staticmethod(record))
        assert new(dev) == ["joined"]


@pytest.fixture
def on_file(tmp_path, clock):
    """An agent's session over a database file, as `orylunex mcp` opens it, with a second connection to hold the
    lock."""
    path = tmp_path / "org.db"
    owner_db = Database(path)
    owner = build_services(owner_db, tmp_path / "files", clock=clock)
    project = owner.projects.add("Work", code="WK")
    made = owner.actors.add_agent("dev-bot", {project.id: "developer"})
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
    _, dev, _ = team
    add("Build", assignee_id=dev.agent.id)
    monkeypatch.setattr(db, "_writes", False)  # as open_existing(write=False) leaves it
    db._conn.execute("PRAGMA query_only = ON")
    try:
        assert [t["title"] for t in dev("my_work")["tasks"]] == ["Build"]
        assert new(dev) == ["joined"]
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
    _pm, dev, _ = team
    caught_up(dev)
    add("Build", assignee_id=dev.agent.id)
    session = dev.gateway.session(dev.credentials)
    text = cycle_of(session)
    assert text.startswith(prompts.CYCLE_START)
    assert "Found now: assigned. 1 task you can act on." in text
    assert "## As a developer of WK\n1. Call `my_work`." in text
    assert "As the PM" not in text and "- question:" not in text and "- unassigned:" in text
    assert text.endswith("Stop when nothing more can move forward.")
    caught_up(dev)
    assert "Found now: nothing new. 1 task you can act on." in cycle_of(dev.gateway.session(dev.credentials))


def test_the_cycle_holds_each_role_with_its_projects(services, work, connect):
    other, third = services.projects.add("Bravo", code="BR"), services.projects.add("Delta", code="DE")
    agent = connect(projects={work.id: "pm", other.id: "developer", third.id: "pm"}, name="many")
    text = cycle_of(agent.gateway.session(agent.credentials))
    assert text.index("## As the PM of DE, WK") < text.index("## As a developer of BR")
    assert "As a tester" not in text


def test_the_cycle_names_only_tools_the_agent_has(team):
    for call in team:
        session = call.gateway.session(call.credentials)
        text = cycle_of(session)
        tools = {t.name for t in session.tools()}
        every = {t.name for t in team[0].gateway.session(team[0].credentials).tools()}
        named = {name for name in every | tools if f"`{name}`" in text}
        assert named <= tools, named - tools


def test_the_cycle_stays_under_its_limit(services, connect):
    roles = ["pm", "developer", "tester"]
    projects = {services.projects.add(f"P{n}", code=f"C{n:09d}").id: roles[n % 3] for n in range(100)}
    agent = connect(projects=projects, name="busy")
    text = cycle_of(agent.gateway.session(agent.credentials))
    assert len(text) <= prompts.MAX_CYCLE_LENGTH
    assert "C000000099" in text


def test_a_viewer_is_offered_no_cycle(ask):
    assert "work_cycle" not in [p.name for p in ask.gateway.session(ask.credentials).prompts()]


# ---------------- isolation ----------------


def answers_of_a_team(tmp_path, with_outside):
    """The same story in WK, with or without a busy world outside it, before the agents' marks and after each: another
    project with its own agents, tasks assigned and commented, questions, the trash, and tasks of Home.
    Returns what the developer's and the PM's loops read."""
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
    pm, dev = (owner.actors.add_agent(n, {work.id: r}) for n, r in (("pm-bot", "pm"), ("dev-bot", "developer")))

    def features(database, agent):
        return features_of(build_services(database, tmp_path / "files", clock=clock, actor=actor_ref(agent)))

    gateway = AgentGateway(SameDatabase(db), 200, features)
    sessions = {name: Credentials(m.actor.public_id, m.token) for name, m in (("pm", pm), ("dev", dev))}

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
    task = owner.tasks.add("Build", project_id=work.id, assignee_id=dev.actor.id)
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
    assert alone.count('{"work":false}') == 2  # caught up, whatever happened outside since
    assert any('"commented"' in a for a in alone) and any('"due"' in a for a in alone)


def test_has_work_runs_as_many_statements_for_1_and_for_50_projects(services, connect):
    from orylunex.core.sqlfuncs import count_queries

    def statements(n):
        roles = ["pm", "developer", "tester"]
        projects = {services.projects.add(f"S{n}-{i}", code=f"S{n}X{i}").id: roles[i % 3] for i in range(n)}
        agent = connect(projects=projects, name=f"agent-{n}")
        agent("my_work")
        agent("has_work")  # warm-up
        with count_queries() as count:
            agent("has_work")
        return count.statements

    assert statements(1) == statements(50)


# ---------------- the edges of the bookkeeping ----------------


def test_a_mark_write_that_fails_is_logged_by_its_type_and_my_work_answers(add, team, monkeypatch, caplog):
    _, dev, _ = team
    add("Build", assignee_id=dev.agent.id)
    caplog.set_level(logging.INFO, "orylunex.assistant")

    def broken(conn, actor_id, marks):
        raise sqlite3.IntegrityError("secret detail")

    monkeypatch.setattr(repository.SeenMarks, "record", staticmethod(broken))
    assert dev("my_work")["tasks"][0]["title"] == "Build"
    assert "IntegrityError" in caplog.text and "secret" not in caplog.text
    assert new(dev) == ["joined"]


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

    _, dev, _ = team

    def busy(self):
        raise ToolError("Orylunex is busy and nothing was done. Try again in a moment.")

    monkeypatch.setattr(AgentSession, "has_work", busy)

    async def talk(client):
        try:
            return await client.get_prompt("work_cycle", {})
        except MCPError as exc:
            return exc

    refused = over_mcp(dev, talk)
    assert isinstance(refused, MCPError) and refused.error.code == INTERNAL_ERROR


def test_the_work_cycle_over_mcp_is_the_prompt_s_text(team, over_mcp):
    _, dev, _ = team

    async def talk(client):
        return (await client.get_prompt("work_cycle", {})).messages[0].content.text

    assert over_mcp(dev, talk) == cycle_of(dev.gateway.session(dev.credentials))


def test_the_repositories_answer_nothing_for_nothing(db, services):
    from orylunex.team.models import Presence
    from orylunex.team.repository import PresenceRepository, TeamRepository

    assert TeamRepository(db).reasons(1, [], "2026-01-01") == []
    assert TeamRepository(db).actionable_counts([]) == {}
    assert services.comments.on_assigned(1, {}, 10) == ([], 0)
    with pytest.raises(ValueError), db.transaction() as conn:
        PresenceRepository.note(conn, Presence(1))
    assert PresenceRepository(db).of([1]) == {}
