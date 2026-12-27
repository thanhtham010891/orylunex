"""Whom a question waits for (core/waiting.py): the person, or the PM of its task's
project, for 4 hours at most."""

from datetime import datetime, timedelta, timezone

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from teammates import add_teammate

from orylunex.actors.models import actor_ref
from orylunex.core.db import Database
from orylunex.core.waiting import cutoff, owner_condition, pm_condition
from orylunex.services import build_services


def test_the_team_cards_count_only_what_waits_for_the_person(services, db, tmp_path, clock):
    """A question that waits for the PM is not the person's yet."""
    project = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {project.id: "pm"}).actor
    dev = add_teammate(db, services, "dev-bot", project.id)
    as_dev = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(dev))
    task = services.tasks.add("Build", project_id=project.id)
    as_dev.questions.ask(task.id, "To the PM?", recipient_id=pm.id)
    as_dev.questions.ask(task.id, "To the person?")
    cards = {m.actor.name: m.waiting_questions for m in services.team.members()}
    assert cards["dev-bot"] == 1
    clock.now += timedelta(hours=5)
    assert {m.actor.name: m.waiting_questions for m in services.team.members()}["dev-bot"] == 2


def test_the_task_s_page_lists_every_question_that_waits(client, tmp_path, clock):
    """The person may answer a question that still waits for the PM, from the task's page."""
    db = Database(tmp_path / "orylunex.db")
    try:
        base = build_services(db, tmp_path / "files", clock=clock)
        project = base.projects.add("Web", code="WEB")
        pm = base.actors.add_agent("pm-bot", {project.id: "pm"}).actor
        task = base.tasks.add("Build", project_id=project.id)
        to_pm = base.questions.ask(task.id, "To the PM?", recipient_id=pm.id).id
        to_me = base.questions.ask(task.id, "To the person?").id
    finally:
        db.close()
    assert [q["id"] for q in client.get("/api/questions").json()] == [to_me]
    listed = client.get(f"/api/questions?task={task.id}")
    assert [(q["id"], q["asked_first"] and q["asked_first"]["name"]) for q in listed.json()] == [
        (to_pm, "pm-bot"),
        (to_me, None),
    ]
    assert listed.headers["X-Total-Count"] == "2"
    assert client.post(f"/api/questions/{to_pm}/answer", json={"answer": "Mine"}).status_code == 200
    assert client.get("/api/questions?task=999").status_code == 404


def test_one_question_says_who_answered_it_and_is_not_found_with_its_task_in_the_trash(client, tmp_path):
    db = Database(tmp_path / "orylunex.db")
    try:
        services = build_services(db, tmp_path / "files")
        task = services.tasks.add("Build")
        path = f"/api/questions/{services.questions.ask(task.id, 'SQL?').id}"
        assert client.get(path).json()["answer"] is None
        assert client.post(f"{path}/answer", json={"answer": "Yes"}).status_code == 200
        found = client.get(path).json()
        assert (found["answer"], found["answered_by"]["kind"]) == ("Yes", "human")
        services.tasks.delete(task.id)
        assert client.get(path).status_code == 404
        assert client.get("/api/questions/999").status_code == 404
    finally:
        db.close()


def test_the_counts_say_in_which_project_a_question_waits_for_the_people(client, tmp_path, clock):
    """Passed on, or 4 hours old, a question comes to the people with no event in the history: only the counts, read
    again, tell it."""
    db = Database(tmp_path / "orylunex.db")
    try:
        base = build_services(db, tmp_path / "files", clock=clock)
        web, app = base.projects.add("Web", code="WEB"), base.projects.add("App", code="APP")
        pm = base.actors.add_agent("pm-bot", {web.id: "pm", app.id: "pm"}).actor
        in_web, in_app = (base.tasks.add("Build", project_id=p.id) for p in (web, app))
        at_home, trashed = base.tasks.add("Call"), base.tasks.add("Gone")
        base.questions.ask(at_home.id, "To the people?")
        base.questions.ask(trashed.id, "Of a task in the trash?")
        base.tasks.delete(trashed.id)
        base.questions.ask(in_app.id, "Left to the PM?", recipient_id=pm.id)
        passed = base.questions.ask(in_web.id, "Passed on?", recipient_id=pm.id)

        def counts() -> dict[int | None, int]:
            return {c["project"]: c["waiting"] for c in client.get("/api/questions/counts").json()}

        events = client.get("/api/activity/latest").json()
        assert counts() == {None: 1}
        base.questions.pass_on(passed.id)
        assert counts() == {None: 1, web.id: 1}
        clock.now += timedelta(hours=4, minutes=1)
        assert counts() == {None: 1, web.id: 1, app.id: 1}
        assert client.get("/api/activity/latest").json() == events
    finally:
        db.close()
    assert client.get("/api/questions/counts?project=1").status_code == 422


STATES = st.tuples(
    st.integers(min_value=0, max_value=8 * 60),  # minutes between asking and reading
    st.sampled_from(["owner", "pm", "other"]),  # the recipient
    st.booleans(),  # passed on
    st.sampled_from(["pm", "teammate", "gone", "disabled"]),  # what the recipient is now
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(states=st.lists(STATES, min_size=1, max_size=6))
def test_a_waiting_question_waits_for_exactly_one_recipient(tmp_path_factory, clock, states):
    """The owner and PM conditions are complements over the unanswered questions, and the service, the team cards
    and the PM's own list agree with them."""
    db = Database(":memory:")
    try:
        base = build_services(db, tmp_path_factory.mktemp("files"), clock=clock)
        start = clock.now
        made = []
        for n, (minutes, recipient, passed, now) in enumerate(states):
            clock.now = start - timedelta(minutes=minutes)  # each asked `minutes` before it is read
            project = base.projects.add(f"P{n}", code=f"P{n}")
            pm = base.actors.add_agent(f"pm-{n}", {project.id: "pm"}).actor
            task = base.tasks.add("T", project_id=project.id)
            to = {"owner": None, "pm": pm.id, "other": base.actors.add_agent(f"x-{n}").actor.id}[recipient]
            question = base.questions.ask(task.id, "Q?", recipient_id=to)
            if passed and to is not None:
                base.questions.pass_on(question.id)
            if now == "teammate":
                base.actors.set_access(pm.public_id, projects={})
                db.query(
                    "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (?, ?, 'teammate')",
                    (pm.id, project.id),
                )
            elif now == "gone":
                base.actors.set_access(pm.public_id, projects={})
            elif now == "disabled":
                base.actors.set_disabled(pm.public_id, True)
            made.append((question.id, pm.id, minutes))
        clock.now = start
        before = cutoff(clock.now)
        owner_sql, owner_params = owner_condition(before)
        pm_sql, pm_params = pm_condition(before)
        base_sql = "SELECT q.id FROM questions q JOIN tasks t ON t.id = q.task_id WHERE 1"
        owners = {r[0] for r in db.query(base_sql + owner_sql, owner_params)}
        pms = {r[0] for r in db.query(base_sql + pm_sql, pm_params)}
        everyone = {r[0] for r in db.query("SELECT id FROM questions WHERE answer IS NULL")}
        assert owners & pms == set()
        assert owners | pms == everyone
        assert {q.id for q in base.questions.waiting(100)} == owners
        for question_id, pm_id, _ in made:
            assert base.questions.waits_for_pm(question_id, pm_id) == (question_id in pms)
    finally:
        db.close()


def test_the_cutoff_is_written_in_utc_like_the_stored_instants():
    hanoi = datetime(2026, 12, 10, 16, 0, tzinfo=timezone(timedelta(hours=7)))
    assert cutoff(hanoi) == "2026-12-10T05:00:00+00:00"


def test_a_question_asked_on_a_clock_outside_utc_still_goes_to_the_person_after_4_hours(services, db, tmp_path, clock):
    """The cutoff is in UTC, so the stored `asked_at` must be too: compared as text, `10:00+07:00` is never before
    `04:00+00:00`, and the question would wait for the PM for ever."""
    clock.now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone(timedelta(hours=7)))
    project = services.projects.add("Web", code="WEB")
    pm = services.actors.add_agent("pm-bot", {project.id: "pm"}).actor
    task = services.tasks.add("Build", project_id=project.id)
    services.questions.ask(task.id, "To the PM?", recipient_id=pm.id)
    assert services.questions.waiting(10) == []
    clock.now += timedelta(hours=4, minutes=1)
    assert [q.question for q in services.questions.waiting(10)] == ["To the PM?"]
