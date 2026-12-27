"""The PM's control of a project run by agents:
the Done gate, giving a task back, the team's status and the project's health."""

from datetime import timedelta

import pytest
from teammates import add_teammate

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.core.acting import acting

STATUSES = [
    {"name": "To do", "color": "slate", "category": "open"},
    {"name": "Backlog", "color": "slate", "category": "open"},
    {"name": "Doing", "color": "blue", "category": "in_progress"},
    {"name": "Ready for acceptance", "color": "violet", "category": "in_progress"},
    {"name": "Blocked", "color": "amber", "category": "pending"},
    {"name": "Done", "color": "green", "category": "done"},
    {"name": "Won't do", "color": "slate", "category": "done"},
]


@pytest.fixture
def team(services, work, connect, join):
    """WK with the statuses of a team, its PM and a teammate (one process)."""
    services.projects.set_statuses(work.id, None, STATUSES)
    pm = connect(name="pm-bot")
    dev = join(pm, "dev-bot")
    return pm, dev


@pytest.fixture
def status(services, work):
    return lambda name: next(s.id for s in services.projects.statuses(work.id) if s.name == name)


def only_pm(task_id):
    return f"Nothing was changed. A teammate finishes no task: assign task {task_id} to the PM, who does."


# ---------------- the Done gate ----------------


@pytest.mark.parametrize("change", [{"status": "done"}, {"status_name": "Done"}, {"status_name": "Won't do"}])
def test_only_the_pm_finishes_a_task(services, add, team, status, stored, change):
    pm, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    move = {"status_id": status(change["status_name"])} if "status_name" in change else change
    before = stored()
    with pytest.raises(ToolError) as refused:
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])
    assert str(refused.value) == only_pm(task.id)
    assert stored() == before
    assert pm("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])["tasks"][0]["status"] == "done"


def test_skipped_finishes_a_task_too(add, team, stored):
    """`skipped` is a finished state like `done`: the gate refuses it to a teammate."""
    _, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    before = stored()
    with pytest.raises(ToolError) as refused:
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, "status": "skipped"}])
    assert str(refused.value) == only_pm(task.id)
    assert stored() == before


def test_a_teammate_moves_a_task_to_acceptance(services, add, team, status):
    _, dev = team
    task = add("Build")
    move = {"id": task.id, "version": task.version, "status_id": status("Ready for acceptance")}
    assert dev("update_tasks", tasks=[move])["tasks"][0]["status"] == "in_progress"


def test_a_task_cannot_be_created_finished(services, team, stored):
    """create_tasks takes no status: a new task starts open."""
    pm, _ = team
    before = stored()
    with pytest.raises(ToolError) as refused:
        pm("create_tasks", project="WK", tasks=[{"title": "Done already", "status": "done"}])
    assert "status" in str(refused.value)
    assert stored() == before
    made = pm("create_tasks", project="WK", tasks=[{"title": "New"}])
    assert services.tasks.get(made["tasks"][0]["id"]).status.value == "open"


@pytest.mark.parametrize("to", ["open", "Doing", "Won't do"])
def test_only_the_pm_reopens_a_task_or_moves_it_between_done_statuses(services, add, team, status, to):
    pm, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    task = services.tasks.update(task.id, status_id=status("Done"))
    move = {"status": to} if to == "open" else {"status_id": status(to)}
    with pytest.raises(ToolError) as refused:
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])
    assert str(refused.value) == f"Nothing was changed. Task {task.id} is finished: only the PM changes it."
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])


def test_the_owner_is_not_bound_by_the_gate(services, add, team, status):
    task = add("Build")
    assert services.tasks.update(task.id, status_id=status("Done")).status.value == "done"
    assert services.tasks.update(task.id, status_id=status("To do")).status.value == "open"


def test_a_refused_task_refuses_the_whole_call(services, add, team, stored):
    pm, _ = team
    first, second = add("One"), add("Two")
    before = stored()
    with pytest.raises(ToolError, match="changed"):
        pm(
            "update_tasks",
            tasks=[
                {"id": first.id, "version": first.version, "title": "Renamed"},
                {"id": second.id, "version": second.version + 1, "status": "done"},
            ],
        )
    assert stored() == before


# ---------------- release_task ----------------


def test_release_task_gives_a_task_back_with_its_reason(services, add, team, status):
    pm, _ = team
    task = add("Build", assignee_id=pm.agent.id)
    task = services.tasks.update(task.id, status_id=status("Doing"))
    answer = pm("release_task", id=task.id, version=task.version, reason="Needs **access** to the server")
    assert "assignee" not in answer["task"]
    # Back to the project's first Open status: To do, not Backlog.
    assert (answer["task"]["status"], answer["task"]["status_name"]) == ("open", "To do")
    history = pm("get_task", id=task.id)
    assert history["comments"][0]["body"] == "Needs **access** to the server"
    assert history["comments"][0]["by"]["name"] == "pm-bot"
    assert "tasks" not in pm("my_work")


def test_release_task_keeps_a_status_that_is_not_in_progress(services, add, team, status):
    pm, _ = team
    task = services.tasks.update(add("Build", assignee_id=pm.agent.id).id, status_id=status("Blocked"))
    answer = pm("release_task", id=task.id, version=task.version, reason="Waits for the vendor")
    assert (answer["task"]["status_name"], "assignee" in answer["task"]) == ("Blocked", False)


def test_release_task_is_for_the_assignee_of_an_unfinished_task(services, add, team, status, stored):
    pm, dev = team
    theirs = add("Theirs", assignee_id=dev.agent.id)
    nobody = add("Nobody's")
    done = services.tasks.update(add("Done", assignee_id=pm.agent.id).id, status_id=status("Done"))
    mine = add("Mine", assignee_id=pm.agent.id)
    before = stored()
    cases = [
        (theirs, f"Task {theirs.id} is not assigned to you: only its assignee gives it back"),
        (nobody, f"Task {nobody.id} is not assigned to you: only its assignee gives it back"),
        (done, f"Task {done.id} is finished: there is nothing to give back"),
    ]
    for task, text in cases:
        with pytest.raises(ToolError) as refused:
            pm("release_task", id=task.id, version=task.version, reason="No")
        assert str(refused.value) == f"Nothing was changed. {text}"
    with pytest.raises(ToolError, match=r"read it again|changed"):
        pm("release_task", id=mine.id, version=mine.version + 1, reason="No")
    assert stored() == before


def test_release_task_counts_one_change(services, work, add, connect):
    pm = connect(max_changes=1)
    first, second = add("One"), add("Two")
    for task in (first, second):
        services.tasks.update(task.id, assignee_id=pm.agent.id)
    pm("release_task", id=first.id, version=first.version + 1, reason="Stuck")
    with pytest.raises(ToolError, match="WK may make 1 changes a day, and 0 more today: this call has 1"):
        pm("release_task", id=second.id, version=second.version + 1, reason="Stuck")


def test_release_task_on_a_paused_project_is_refused(services, work, add, team):
    pm, _ = team
    task = add("Build", assignee_id=pm.agent.id)
    services.projects.set_agents_paused(work.id, True)
    with pytest.raises(ToolError) as refused:
        pm("release_task", id=task.id, version=task.version, reason="Stuck")
    assert (
        str(refused.value) == "Nothing was changed. A person paused the agents of WK: read only until they are resumed."
    )


# ---------------- team_status ----------------


def test_team_status_counts_the_team_s_work_in_that_project_only(db, services, work, add, team, connect, join):
    pm, dev = team
    other = services.projects.add("Other", code="OT")
    other_pm = connect(name="far-bot", projects=[other.id], gateway=pm.gateway)
    for n in range(4):
        task = add(f"Work {n}", assignee_id=dev.agent.id)
        services.tasks.update(task.id, status="in_progress")
    done = add("Shipped", assignee_id=dev.agent.id)
    services.tasks.update(done.id, status="done")
    elsewhere = services.tasks.add("Elsewhere", project_id=other.id, assignee_id=dev.agent.id)
    services.tasks.update(elsewhere.id, status="in_progress")
    asked = add("Asked")
    dev("ask_human", id=asked.id, question="To the PM?")
    services.questions.ask(asked.id, "To the owner?")  # the person's: not the teammate's
    other_pm("add_comment", id=elsewhere.id, body="Hi")
    # A member of both whose only activity is in OT.
    both = add_teammate(db, services, "both-bot", work.id, other.id)
    with acting(actor_ref(both)):
        services.comments.add(elsewhere.id, "Tested there")
    with acting(actor_ref(dev.agent)):
        services.comments.add(elsewhere.id, "Later, elsewhere")

    members = {m["name"]: m for m in pm("team_status", project="WK")["members"]}
    assert "far-bot" not in members
    mine = members["dev-bot"]
    assert mine["role"] == "teammate"
    assert (mine["in_progress"], mine["unfinished"], mine["done_today"]) == (4, 4, 1)
    assert len(mine["working_on"]) == 3
    assert mine["questions_waiting"] == 1
    # Its last activity there: the question, not the comment in OT.
    assert (mine["last_activity"]["type"], mine["last_activity"]["task"]["id"]) == ("asked", asked.id)
    assert "role" not in next(m for m in members.values() if m["kind"] == "human")
    assert "last_activity" not in members["both-bot"]


@pytest.mark.parametrize("tool", ["team_status", "project_health"])
def test_the_views_of_a_project_are_its_pm_s_only(services, team, connect, tool):
    """The PM of another project does not learn that this one is there."""
    other = services.projects.add("Other", code="OT")
    other_pm = connect(name="other-pm", projects=[other.id])
    assert other_pm(tool, project="OT")["project"] == "OT"
    for code in ("WK", "ZZ"):
        with pytest.raises(ToolError, match=f"^Project {code} not found$"):
            other_pm(tool, project=code)


# ---------------- project_health ----------------


def test_project_health_counts_and_dates(services, work, add, team, connect):
    pm, _ = team
    other = services.projects.add("Other", code="OT")
    today = services.settings.today()
    late = add("Late", due=today - timedelta(days=3))
    blocker = add("First", due=today + timedelta(days=5))
    blocked = add("Second", due=today + timedelta(days=12))
    services.dependencies.add(blocked.id, blocker.id)
    outside = services.tasks.add("Outside", project_id=other.id)
    waits_outside = add("Third")
    services.dependencies.add(waits_outside.id, outside.id)
    add("Launch", type="milestone", due=today + timedelta(days=10))
    services.tasks.update(add("Done").id, status="done")
    health = pm("project_health", project="WK")
    assert health["project"] == "WK"
    assert (health["total"], health["done"], health["overdue"]) == (6, 1, 1)
    assert (health["blocked"], health["blocked_by_outside"]) == (2, 1)
    assert health["critical_path_end"] == (today + timedelta(days=12)).isoformat()
    assert health["latest_milestone_due"] == (today + timedelta(days=10)).isoformat()
    assert str(outside.id) not in str(health)
    del late


def test_project_health_warns_of_stale_work(services, add, team, clock):
    pm, dev = team
    stale = add("Stale", assignee_id=dev.agent.id, priority="low")
    urgent = add("Urgent", assignee_id=dev.agent.id, priority="high")
    for task in (stale, urgent):
        services.tasks.update(task.id, status="in_progress")
    mine = add("The person's", assignee_id=1)
    services.tasks.update(mine.id, status="in_progress")
    clock.now += timedelta(hours=24, seconds=1)
    fresh = add("Fresh", assignee_id=dev.agent.id)
    services.tasks.update(fresh.id, status="in_progress")
    health = pm("project_health", project="WK")
    # The most urgent first; a task of the person, or one with recent history, is not stale.
    assert [t["title"] for t in health["stale"]] == ["Urgent", "Stale"]
    assert "bouncing" not in health


def test_project_health_warns_of_bouncing_work_counted_in_the_project(services, work, add, team, join, clock):
    pm, dev = team
    tester = join(pm, "test-bot")
    bounced = add("Bounced")
    came_in = services.tasks.add("Came in")  # in Home: its history there does not count
    for n in range(4):
        who = dev.agent.id if n % 2 == 0 else tester.agent.id
        services.tasks.update(bounced.id, assignee_id=who)
        services.tasks.update(came_in.id, assignee_id=who)
    services.tasks.update(came_in.id, project_id=work.id)
    health = pm("project_health", project="WK")
    assert [t["title"] for t in health["bouncing"]] == ["Bounced"]
    clock.now += timedelta(days=7, seconds=1)
    assert "bouncing" not in pm("project_health", project="WK")


def test_only_the_changes_of_assignee_of_the_last_week_count(services, add, team, join, clock):
    pm, dev = team
    tester = join(pm, "test-bot")
    task = add("Bounced")
    people = [dev.agent.id, tester.agent.id]

    def pass_on() -> None:
        services.tasks.update(task.id, assignee_id=people[0])
        people.reverse()

    for _ in range(3):
        pass_on()
    clock.now += timedelta(days=5)
    pass_on()
    assert [t["title"] for t in pm("project_health", project="WK")["bouncing"]] == ["Bounced"]
    clock.now += timedelta(days=2, seconds=1)
    for _ in range(2):
        pass_on()
    assert "bouncing" not in pm("project_health", project="WK")  # three, with the one of two days ago
    pass_on()
    assert [t["title"] for t in pm("project_health", project="WK")["bouncing"]] == ["Bounced"]


def test_project_health_lists_20_tasks_and_counts_the_rest(services, add, team, clock):
    pm, dev = team
    for n in range(22):
        services.tasks.update(add(f"Task {n}", assignee_id=dev.agent.id).id, status="in_progress")
    clock.now += timedelta(days=2)
    health = pm("project_health", project="WK")
    assert (len(health["stale"]), health["stale_left_out"]) == (20, 2)
