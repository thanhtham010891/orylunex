"""Who made a change, once people sign in: the signed-in person, an agent, the
scheduler, or nobody, for what was recorded before."""

from datetime import timedelta

import pytest

from orylunex.actors.models import actor_ref
from orylunex.core.acting import acting, current
from orylunex.core.scheduler import Scheduler
from orylunex.services import build_services, register_jobs

DAILY = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "timezone": "UTC"}


@pytest.fixture
def behind(app, admin, clock, tmp_path):
    """The services over the app's database, as the scheduler and the command line have them."""
    return build_services(app.state.db, tmp_path / "files", clock=clock)


def names(events):
    return [(e["type"], e["actor"] and e["actor"]["name"], e["via"]) for e in events]


def history(client, task_id):
    return client.get(f"/api/tasks/{task_id}/history").json()


def test_a_change_names_who_made_it(admin, member, behind):
    """In the web UI, as the author of a comment, and as who answered."""
    task = member.post("/api/tasks", json={"title": "Build"}).json()
    member.post(f"/api/tasks/{task['id']}/comments", json={"body": "Mine"})
    question = behind.questions.ask(task["id"], "Which?")
    answered = member.post(f"/api/questions/{question.id}/answer", json={"answer": "This"})
    assert answered.status_code == 200, answered.text
    assert answered.json()["answered_by"]["name"] == "bob"
    admin.patch(f"/api/tasks/{task['id']}", json={"version": task["version"], "title": "Build it"})
    assert names(history(admin, task["id"])) == [
        ("updated", "Me", None),
        ("answered", "bob", None),
        ("asked", "Me", None),  # made here by nobody, as before people signed in
        ("commented", "bob", None),
        ("created", "bob", None),
    ]


def test_a_pause_of_the_agents_names_the_member_who_made_it(admin, member):
    project = admin.post("/api/projects", json={"name": "Shop"}).json()
    paused = member.post(f"/api/projects/{project['id']}/pause", json={"version": project["version"]})
    assert paused.status_code == 200, paused.text
    history = admin.get(f"/api/projects/{project['id']}/history").json()
    assert names(history) == [("agents_paused", "bob", None)]


def test_the_scheduler_says_that_it_did_it(admin, behind, clock):
    """A task that came back on its resume date, and a schedule that ended, were nobody's doing."""
    task = admin.post("/api/tasks", json={"title": "Later"}).json()
    paused = {"version": task["version"], "status": "pending", "resume_on": "2026-12-11"}
    assert admin.patch(f"/api/tasks/{task['id']}", json=paused).status_code == 200
    rule = {**DAILY, "time": "08:00", "max_runs": 1}
    made = admin.post("/api/schedules", json={"title": "Report", "rule": rule}).json()
    scheduler = Scheduler(0)
    register_jobs(scheduler, behind)
    clock.now += timedelta(days=1)
    scheduler.run_pass()
    assert names(history(admin, task["id"])) == [
        ("updated", None, "scheduler"),
        ("updated", "Me", None),
        ("created", "Me", None),
    ]
    ended, *before = names(admin.get(f"/api/schedules/{made['id']}/history").json())
    assert ended == ("ended", None, "scheduler")
    assert {by for _, by, _ in before} == {"Me"}


def test_a_run_the_scheduler_marks_missed_is_nobody_s_doing(admin, behind, clock):
    """Missing a run records no event, its status says it, so it never names a
    person; the schedule's own history names only who made it."""
    made = admin.post("/api/schedules", json={"title": "Stand-up", "rule": {**DAILY, "time": "08:00"}}).json()
    scheduler = Scheduler(0)
    register_jobs(scheduler, behind)
    for _ in range(2):
        clock.now += timedelta(days=1)
        scheduler.run_pass()
    runs = admin.get(f"/api/schedules/{made['id']}/runs").json()
    assert [(r["run_no"], r["status"]) for r in runs] == [(2, "open"), (1, "missed")]
    assert history(admin, runs[1]["id"]) == []
    assert names(admin.get(f"/api/schedules/{made['id']}/history").json()) == [("created", "Me", None)]


def test_what_was_recorded_before_people_signed_in_reads_as_the_first_admin_s(admin, member, behind, app):
    """In the history, in the feed of that person, and on their card; nobody else's."""
    task = behind.tasks.add("Old")  # recorded by nobody, as before
    assert app.state.db.query("SELECT actor_id FROM events")[0][0] is None
    assert names(history(admin, task.id)) == [("created", "Me", None)]
    assert [e["task"]["title"] for e in admin.get("/api/activity?actor=1").json()] == ["Old"]
    bob = member.get("/api/session").json()["person"]["id"]
    assert admin.get(f"/api/activity?actor={bob}").json() == []
    cards = {m["actor"]["name"]: m["last_activity"] for m in admin.get("/api/team").json()}
    assert (cards["Me"]["task"]["title"], cards["bob"]) == ("Old", None)
    newer = admin.post("/api/tasks", json={"title": "New"}).json()
    cards = {m["actor"]["name"]: m["last_activity"] for m in admin.get("/api/team").json()}
    assert cards["Me"]["task"]["title"] == "New"
    assert [e["task"]["id"] for e in admin.get("/api/activity?actor=1").json()] == [newer["id"], task.id]


def test_at_me_is_who_searches_whatever_their_name(admin, member):
    """Also once the admin was renamed."""
    bob = member.get("/api/session").json()["person"]["id"]
    admin.post("/api/tasks", json={"title": "The admin's", "assignee_id": 1})
    admin.post("/api/tasks", json={"title": "Bob's", "assignee_id": bob})
    assert admin.patch("/api/people/1", json={"version": 1, "name": "alice"}).status_code == 200
    for client, title in ((admin, "The admin's"), (member, "Bob's")):
        for query in ("assignee=me", "assignee=ME"):
            assert [t["title"] for t in client.get(f"/api/tasks?{query}").json()] == [title]


def test_a_question_answered_by_one_waits_for_nobody(admin, member, behind):
    task = behind.tasks.add("Build")
    question = behind.questions.ask(task.id, "Which?")
    for client in (admin, member):
        assert [q["question"] for q in client.get("/api/questions").json()] == ["Which?"]
    member.post(f"/api/questions/{question.id}/answer", json={"answer": "This"})
    for client in (admin, member):
        assert client.get("/api/questions").json() == []
    again = admin.post(f"/api/questions/{question.id}/answer", json={"answer": "That"})
    assert again.status_code == 409


def test_a_member_steers_the_agents_work(admin, member):
    """Pauses and edits a Brief, sees who is there; the Activity page has a card for each person."""
    project = admin.post("/api/projects", json={"name": "Web"}).json()
    url = f"/api/projects/{project['id']}"
    edited = member.patch(url, json={"version": project["version"], "description": "Build it."})
    assert edited.status_code == 200, edited.text
    paused = member.post(f"{url}/pause", json={"version": edited.json()["version"]})
    assert paused.status_code == 200, paused.text
    lifted = member.post(f"{url}/resume", json={"version": paused.json()["version"]})
    assert (paused.json()["agents_paused_at"] is None, lifted.json()["agents_paused_at"]) == (False, None)
    assert member.get("/api/team/presence").status_code == 200
    people = [m["actor"]["name"] for m in member.get("/api/team").json() if m["actor"]["kind"] == "human"]
    assert sorted(people) == ["Me", "bob"]


def test_a_disabled_person_is_given_no_task_but_keeps_theirs(admin, member):
    bob = member.get("/api/session").json()["person"]
    task = admin.post("/api/tasks", json={"title": "Bob's", "assignee_id": bob["id"]}).json()
    admin.patch(f"/api/people/{bob['id']}", json={"version": bob["version"], "disabled": True})
    refused = admin.post("/api/tasks", json={"title": "Another", "assignee_id": bob["id"]})
    assert refused.status_code == 422, refused.text
    url = f"/api/tasks/{task['id']}"
    kept = admin.patch(url, json={"version": task["version"], "title": "Still Bob's", "assignee_id": bob["id"]})
    assert (kept.status_code, kept.json()["assignee"]["name"]) == (200, "bob")


def test_acting_ends_with_its_block(services):
    person = services.accounts.first_admin()
    with acting(actor_ref(person)):
        assert current().actor["name"] == "Me"
        with acting(via="scheduler"):
            assert (current().actor, current().via) == (None, "scheduler")
        assert current().actor["name"] == "Me"
    assert current() is None
