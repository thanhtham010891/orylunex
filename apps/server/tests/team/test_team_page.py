"""The Activity page and the activity feed."""

import itertools
from datetime import timedelta

import pytest
from teammates import add_teammate

from orylunex.actors.models import actor_ref
from orylunex.core.db import Database
from orylunex.core.errors import NotFoundError
from orylunex.history.models import CONVERSATION
from orylunex.history.repository import FEED_KINDS
from orylunex.services import build_services
from orylunex.team.sessions import SessionNote, SessionRepository


@pytest.fixture
def agent_of(db, tmp_path, clock, services):
    """The services of an agent, as `orylunex mcp --as ID` builds them."""

    def make(name):
        actor = services.actors.add_agent(name).actor
        return actor, build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(actor))

    return make


def by_name(members):
    return {m.actor.name: m for m in members}


def test_each_actor_shows_its_work(services, agent_of, clock):
    dev, as_dev = agent_of("dev-bot")
    tester, _ = agent_of("qa-bot")
    working = [services.tasks.add(f"Work {i}", assignee_id=dev.id) for i in range(4)]
    for task in working:
        as_dev.tasks.update(task.stored_id, status="in_progress")
    services.tasks.add("Later", assignee_id=dev.id)
    done = services.tasks.add("Done today", assignee_id=dev.id)
    as_dev.tasks.update(done.stored_id, status="done")
    clock.now -= timedelta(days=1)
    old = services.tasks.add("Done yesterday", assignee_id=dev.id)
    services.tasks.update(old.stored_id, status="done")
    clock.now += timedelta(days=1)
    gone = services.tasks.add("Trashed", assignee_id=dev.id)
    services.tasks.delete(gone.stored_id)
    as_dev.questions.ask(working[0].stored_id, "Which one?")

    members = services.team.members()
    assert [m.actor.name for m in members] == ["Me", "dev-bot", "qa-bot"]
    mine = by_name(members)["dev-bot"]
    assert [t.title for t in mine.working_on] == ["Work 3", "Work 2", "Work 1"]
    assert (mine.in_progress, mine.unfinished, mine.done_today, mine.waiting_questions) == (4, 5, 1, 1)
    event, title = mine.last_activity
    assert (event.type, title, event.actor["name"]) == ("asked", "Work 0", "dev-bot")
    assert by_name(members)["qa-bot"].last_activity is None
    assert by_name(members)["qa-bot"].actor.id == tester.id
    me = by_name(members)["Me"]
    assert (me.last_activity[0].type, me.last_activity[1]) == ("trashed", "Trashed")


def test_a_finished_task_counts_for_the_teammate_that_did_it(db, services, clock):
    web = services.projects.add("Web")
    pm = services.actors.add_agent("pm-bot", {web.id: "pm"}).actor
    ann = add_teammate(db, services, "ann", web.id)
    built, planned, taken_over = (services.tasks.add(t, project_id=web.id) for t in ("Built", "Planned", "Taken over"))
    with db.transaction() as conn:
        for n, task in enumerate((built, taken_over)):
            note = SessionNote(f"s{n}", ann.id, web.id, task.id, "work", "ended")
            SessionRepository.note(conn, note, clock.now)
    for task, who in ((built, pm.id), (planned, pm.id), (taken_over, 1)):  # given to the PM, which finishes it
        services.tasks.update(task.stored_id, assignee_id=who, status="done")
    for members in (services.team.members(), services.team.members(web.id)):
        done = {name: m.done_today for name, m in by_name(members).items()}
        assert done == {"Me": 1, "pm-bot": 1, "ann": 1}
    clock.now += timedelta(days=1)
    assert {m.done_today for m in services.team.members()} == {0}


def test_the_person_is_first_then_the_latest_active_agent(services, agent_of):
    _, as_a = agent_of("a-bot")
    _, as_b = agent_of("b-bot")
    agent_of("c-bot")
    task = services.tasks.add("T")
    as_b.comments.add(task.stored_id, "first")
    as_a.comments.add(task.stored_id, "then")
    assert [m.actor.name for m in services.team.members()] == ["Me", "a-bot", "b-bot", "c-bot"]


def test_the_activity_is_filtered_by_actor_and_project(db, tmp_path, services, agent_of):
    dev, as_dev = agent_of("dev-bot")
    project = services.projects.add("P")
    inside = services.tasks.add("Inside", project_id=project.id)
    outside = as_dev.tasks.add("Outside")
    as_dev.comments.add(inside.stored_id, "note")
    unnamed = build_services(db, tmp_path / "files", via="assistant")  # an assistant without a name
    unnamed.comments.add(outside.stored_id, "anonymous")

    def seen(**filters):
        return [(e.type, title) for e, title in services.team.activity(50, **filters)]

    assert seen() == [("commented", "Outside"), ("commented", "Inside"), ("created", "Outside"), ("created", "Inside")]
    assert seen(actor_id=dev.id) == [("commented", "Inside"), ("created", "Outside")]
    assert seen(actor_id=1) == [("created", "Inside")]  # the person: neither an agent nor an assistant
    assert seen(project_id=project.id) == [("commented", "Inside"), ("created", "Inside")]
    assert seen(actor_id=dev.id, project_id=project.id) == [("commented", "Inside")]
    newest = services.team.activity(1)[0][0]
    assert [e.id for e, _ in services.team.activity(2, before=newest.id)] == [newest.id - 1, newest.id - 2]
    with pytest.raises(NotFoundError):
        services.team.activity(50, actor_id=99)


def test_the_activity_of_one_kind(services, agent_of):
    """The Activity page's quick filters: the conversation, the changes of status (of a project status too, within one
    category), the changes of assignee."""
    dev, as_dev = agent_of("dev-bot")
    project = services.projects.add("P")
    project = services.projects.set_statuses(
        project.id,
        project.version,
        [
            {"name": "To do", "color": "slate", "category": "open"},
            {"name": "Doing", "color": "blue", "category": "in_progress"},
            {"name": "Review", "color": "violet", "category": "in_progress"},
            {"name": "On hold", "color": "amber", "category": "pending"},
            {"name": "Done", "color": "green", "category": "done"},
        ],
    )
    review = next(s for s in services.projects.statuses(project.id) if s.name == "Review")
    task = services.tasks.add("T", project_id=project.id)
    services.comments.add(task.stored_id, "note")
    services.tasks.update(task.stored_id, status="in_progress")
    services.tasks.update(task.stored_id, status_id=review.id)
    services.tasks.update(task.stored_id, assignee_id=dev.id)
    services.tasks.update(task.stored_id, title="Renamed")
    question = as_dev.questions.ask(task.stored_id, "Which one?")
    services.questions.answer(question.id, "This one")
    # Filed from Home into a project, which gives it its default status: a move, which the activity reads as no change
    # of status, so it is not one here either.
    moved = services.tasks.add("Moved")
    services.tasks.update(moved.stored_id, project_id=project.id)

    def seen(kind):
        return [(e.type, sorted(e.changes)) for e, _ in services.team.activity(50, kind=kind)]

    assert seen("comments") == [
        ("answered", ["answer", "question", "question_id"]),
        ("asked", ["question", "question_id"]),
        ("commented", ["body"]),
    ]
    assert seen("status") == [("updated", ["status_name"]), ("updated", ["status", "status_name"])]
    assert seen("assigned") == [("updated", ["assignee"])]
    assert [e.type for e, _ in services.team.activity(50, actor_id=dev.id, kind="comments")] == ["asked"]


def test_the_conversation_kind_is_the_conversation():
    """The conditions of the feed's kinds are written out for their partial indexes: they must not drift."""
    assert FEED_KINDS["comments"] == f"e.type IN ({', '.join(repr(t) for t in CONVERSATION)})"


def test_the_latest_event_changes_with_every_change(services):
    assert services.team.latest() == 0
    task = services.tasks.add("T")
    first = services.team.latest()
    services.comments.add(task.stored_id, "note")
    assert services.team.latest() > first > 0


def test_the_api(client, add_task, tmp_path, clock):
    task = add_task(client, "Build")
    db = Database(tmp_path / "orylunex.db")  # an agent works through its own connection
    try:
        base = build_services(db, tmp_path / "files", clock=clock)
        bot = base.actors.add_agent("dev-bot").actor
        as_bot = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(bot))
        as_bot.tasks.update(task["id"], status="in_progress", assignee_id=bot.id)
    finally:
        db.close()

    res = client.get("/api/team")
    assert res.status_code == 200
    me, dev = res.json()
    assert me["actor"] == {"id": 1, "name": "Me", "kind": "human"}
    assert dev["working_on"] == [{"id": task["id"], "title": "Build"}]
    assert (dev["in_progress"], dev["unfinished"], dev["done_today"], dev["waiting_questions"]) == (1, 1, 0, 0)
    assert dev["last_activity"]["task"] == {"id": task["id"], "title": "Build"}
    assert dev["last_activity"]["actor"]["name"] == "dev-bot"

    feed = client.get("/api/activity", params={"limit": 1}).json()
    assert [(e["type"], e["task"]["title"], e["via"]) for e in feed] == [("updated", "Build", "assistant")]
    older = client.get("/api/activity", params={"before": feed[0]["id"]}).json()
    assert [e["type"] for e in older] == ["created"]
    assert client.get("/api/activity", params={"actor": 1}).json()[0]["type"] == "created"
    assert client.get("/api/activity", params={"actor": 99}).status_code == 404
    assert client.get("/api/activity", params={"who": 1}).status_code == 422
    assert client.get("/api/activity", params={"kind": "comments"}).json() == []
    assert client.get("/api/activity", params={"kind": "everything"}).status_code == 422
    assert client.get("/api/activity/latest").json() == {"id": feed[0]["id"]}


def test_a_skipped_or_missed_run_is_not_unfinished(client):
    """Runs end as done, skipped or missed: only open, in progress and pending tasks are unfinished."""
    rule = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}
    schedule = client.post("/api/schedules", json={"title": "Daily", "rule": rule})
    assert schedule.status_code == 201, schedule.text
    run = schedule.json()["open_runs"][0]
    res = client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "assignee_id": 1})
    res = client.patch(f"/api/tasks/{run['id']}", json={"version": res.json()["version"], "status": "skipped"})
    assert res.status_code == 200, res.text
    me = client.get("/api/team").json()[0]
    assert (me["actor"]["name"], me["unfinished"]) == ("Me", 0)


@pytest.mark.parametrize("name", ["before", "actor", "project"])
def test_an_id_too_large_for_the_database_is_refused(client, name):
    assert client.get("/api/activity", params={name: 2**63}).status_code == 422


def test_what_came_after_an_event_is_its_newer_events(services):
    for i in range(4):
        services.tasks.add(f"T{i}")
    first = services.team.activity(50)[-1][0].id
    newer = [title for _, title in services.team.activity(2, after=first)]
    assert newer == ["T3", "T2"]
    assert [title for _, title in services.team.activity(50, after=first)] == ["T3", "T2", "T1"]


def work_in_two_places(services, as_dev, dev):
    """A task of a project the agent works on and asks about, and a task of Home it comments."""
    project = services.projects.add("Website")
    inside = services.tasks.add("Inside", project_id=project.id, assignee_id=dev.id)
    home = services.tasks.add("At home", assignee_id=dev.id)
    as_dev.tasks.update(inside.stored_id, status="in_progress")
    as_dev.questions.ask(inside.stored_id, "Which one?")
    as_dev.comments.add(home.stored_id, "Started")
    return project


def test_every_mix_of_filters_gives_the_events_that_pass_them_all(db, tmp_path, services, agent_of):
    dev, as_dev = agent_of("dev-bot")
    places = {"P": services.projects.add("P").id, "Q": services.projects.add("Q").id, "Home": None}
    unnamed = build_services(db, tmp_path / "files", via=None, actor=None)  # as before people signed in
    for place, project_id in places.items():
        for by in (services, as_dev, unnamed):
            task = by.tasks.add(place, project_id=project_id)
            by.comments.add(task.stored_id, "note")
            by.tasks.update(task.stored_id, status="in_progress")
            by.tasks.update(task.stored_id, assignee_id=dev.id)

    everything = services.team.activity(200)
    of_place = {project_id or "none": place for place, project_id in places.items()}
    in_kind = {kind: {e.id for e, _ in services.team.activity(200, kind=kind)} for kind in FEED_KINDS}
    by_actor = {actor: {e.id for e, _ in services.team.activity(200, actor_id=actor)} for actor in (1, dev.id)}
    assert all(in_kind.values()) and all(by_actor.values())
    middle = everything[len(everything) // 2][0].id
    for project, actor, kind, cursor in itertools.product(
        (None, *of_place), (None, *by_actor), (None, *FEED_KINDS), ({}, {"before": middle}, {"after": middle})
    ):
        expected = [
            (e.id, title)
            for e, title in everything
            if (project is None or title == of_place[project])
            and (actor is None or e.id in by_actor[actor])
            and (kind is None or e.id in in_kind[kind])
            and e.id < cursor.get("before", e.id + 1)
            and e.id > cursor.get("after", 0)
        ]
        for limit in (3, 200):
            page = services.team.activity(limit, project_id=project, actor_id=actor, kind=kind, **cursor)
            assert [(e.id, title) for e, title in page] == expected[:limit], (project, actor, kind, cursor)


def test_the_team_in_one_project_or_in_home(services, agent_of):
    dev, as_dev = agent_of("dev-bot")
    project = work_in_two_places(services, as_dev, dev)

    def dev_in(project):
        mine = by_name(services.team.members(project))["dev-bot"]
        return [t.title for t in mine.working_on], mine.unfinished, mine.waiting_questions, mine.last_activity[1]

    assert dev_in(project.id) == (["Inside"], 1, 1, "Inside")
    assert dev_in(None) == ([], 1, 0, "At home")
    assert [(e.type, title) for e, title in services.team.activity(50, project_id="none")] == [
        ("commented", "At home"),
        ("created", "At home"),
    ]


def test_the_api_in_one_project_or_in_home(client, tmp_path, clock):
    db = Database(tmp_path / "orylunex.db")  # the app's database: the agent works through its own connection
    try:
        base = build_services(db, tmp_path / "files", clock=clock)
        dev = base.actors.add_agent("dev-bot").actor
        as_dev = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(dev))
        project = work_in_two_places(base, as_dev, dev)
    finally:
        db.close()

    def api(path, project):
        res = client.get(path, params={"project": project})
        assert res.status_code == 200
        return res.json()

    [_, mine] = api("/api/team", project.id)
    assert (mine["waiting_questions"], mine["last_activity"]["task"]["title"]) == (1, "Inside")
    [_, mine] = api("/api/team", "none")
    assert (mine["waiting_questions"], mine["last_activity"]["task"]["title"]) == (0, "At home")
    assert {e["task"]["title"] for e in api("/api/activity", "none")} == {"At home"}
    assert {e["task"]["title"] for e in api("/api/activity", project.id)} == {"Inside"}
    assert client.get("/api/team", params={"project": "web"}).status_code == 422


def test_the_tasks_of_a_deleted_project_are_not_home_s(services, agent_of):
    """Deleting a project trashes its tasks and clears their project: they do not become Home's work."""
    _, as_dev = agent_of("dev-bot")
    project = services.projects.add("Website")
    inside = services.tasks.add("Inside", project_id=project.id)
    as_dev.comments.add(inside.stored_id, "Started")
    services.tasks.add("At home")
    services.projects.delete(project.id)

    assert {title for _, title in services.team.activity(50, project_id="none")} == {"At home"}
    members = by_name(services.team.members(None))
    assert "dev-bot" not in members
    assert members["Me"].last_activity[1] == "At home"


def test_an_agent_of_another_project_is_not_listed(services, agent_of):
    agent_of("doors-pm")
    project = services.projects.add("Site")
    assert "doors-pm" in by_name(services.team.members())
    assert "doors-pm" not in by_name(services.team.members(project.id))
    assert "doors-pm" not in by_name(services.team.members(None))
