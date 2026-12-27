"""The PM's control of a project run by agents:
the Done gate, giving a task back, the team's status and the project's health."""

from datetime import timedelta

import pytest

from orylunex.assistant.errors import ToolError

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
def team(services, work, connect):
    """WK with the statuses of a team, its PM and a developer (one process)."""
    services.projects.set_statuses(work.id, None, STATUSES)
    pm = connect("pm", name="pm-bot")
    dev = connect("developer", name="dev-bot", gateway=pm.gateway)
    return pm, dev


@pytest.fixture
def status(services, work):
    return lambda name: next(s.id for s in services.projects.statuses(work.id) if s.name == name)


def only_pm(task_id):
    return f"Nothing was changed. Only the PM of WK may finish or reopen task {task_id}: hand it to the PM."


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
    """`skipped` is a finished state like `done`: the gate refuses it to a developer."""
    _, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    before = stored()
    with pytest.raises(ToolError) as refused:
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, "status": "skipped"}])
    assert str(refused.value) == only_pm(task.id)
    assert stored() == before


def test_a_tester_does_not_finish_a_task_either(services, add, team, connect, status, stored):
    """The tester checks the work and hands it back to the PM: it moves a task to acceptance, never to Done."""
    pm, _ = team
    tester = connect("tester", name="qa-bot", gateway=pm.gateway)
    task = add("Build")
    before = stored()
    with pytest.raises(ToolError) as refused:
        tester("update_tasks", tasks=[{"id": task.id, "version": task.version, "status_id": status("Done")}])
    assert str(refused.value) == only_pm(task.id)
    assert stored() == before
    moved = tester(
        "update_tasks", tasks=[{"id": task.id, "version": task.version, "status_id": status("Ready for acceptance")}]
    )
    assert moved["tasks"][0]["status"] == "in_progress"


def test_a_task_cannot_be_created_finished(services, team, stored):
    """create_tasks takes no status: a new task starts open, so the gate cannot be gone around by creating one."""
    _, dev = team
    before = stored()
    with pytest.raises(ToolError) as refused:
        dev("create_tasks", project="WK", tasks=[{"title": "Done already", "status": "done"}])
    assert "status" in str(refused.value)
    assert stored() == before
    made = dev("create_tasks", project="WK", tasks=[{"title": "New"}])
    assert services.tasks.get(made["tasks"][0]["id"]).status.value == "open"


@pytest.mark.parametrize("to", ["open", "Doing", "Won't do"])
def test_only_the_pm_reopens_a_task_or_moves_it_between_done_statuses(services, add, team, status, to):
    pm, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    task = services.tasks.update(task.id, status_id=status("Done"))
    move = {"status": to} if to == "open" else {"status_id": status(to)}
    with pytest.raises(ToolError) as refused:
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])
    assert str(refused.value) == only_pm(task.id)
    pm("update_tasks", tasks=[{"id": task.id, "version": task.version, **move}])


def test_the_gate_lets_other_changes_through(services, add, team, status):
    """Other edits of a finished task, and status changes that neither finish nor reopen, are not gated."""
    _, dev = team
    done = services.tasks.update(add("Shipped", assignee_id=dev.agent.id).id, status_id=status("Done"))
    task = add("Build")
    answer = dev(
        "update_tasks",
        tasks=[
            {"id": done.id, "version": done.version, "title": "Shipped v1", "tags": ["release"]},
            {"id": task.id, "version": task.version, "status_id": status("Ready for acceptance")},
        ],
    )
    assert [t["status"] for t in answer["tasks"]] == ["done", "in_progress"]
    claimed = dev("claim_task", id=task.id, version=answer["tasks"][1]["version"])
    assert claimed["task"]["assignee"]["name"] == "dev-bot"


@pytest.mark.parametrize("change", ["none", "disabled"])
def test_without_an_active_pm_anyone_who_writes_finishes(services, work, add, connect, change):
    pm = connect("pm", name="pm-bot") if change == "disabled" else None
    dev = connect("developer", name="dev-bot")
    if pm is not None:
        services.actors.set_disabled(pm.agent.public_id, True)
    task = add("Build")
    assert dev("update_tasks", tasks=[{"id": task.id, "version": task.version, "status": "done"}])["tasks"]


def test_the_owner_is_not_bound_by_the_gate(services, add, team, status):
    task = add("Build")
    assert services.tasks.update(task.id, status_id=status("Done")).status.value == "done"
    assert services.tasks.update(task.id, status_id=status("To do")).status.value == "open"


def test_a_refused_task_refuses_the_whole_call(services, add, team, stored):
    _, dev = team
    first, second = add("One"), add("Two")
    before = stored()
    with pytest.raises(ToolError) as refused:
        dev(
            "update_tasks",
            tasks=[
                {"id": first.id, "version": first.version, "title": "Renamed"},
                {"id": second.id, "version": second.version, "status": "done"},
            ],
        )
    assert str(refused.value) == only_pm(second.id)
    assert stored() == before


# ---------------- release_task ----------------


def test_release_task_gives_a_task_back_with_its_reason(services, add, team, status):
    pm, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    task = services.tasks.update(task.id, status_id=status("Doing"))
    answer = dev("release_task", id=task.id, version=task.version, reason="Needs **access** to the server")
    assert "assignee" not in answer["task"]
    # Back to the project's first Open status: To do, not Backlog.
    assert (answer["task"]["status"], answer["task"]["status_name"]) == ("open", "To do")
    history = pm("get_task", id=task.id)
    assert history["comments"][0]["body"] == "Needs **access** to the server"
    assert history["comments"][0]["by"]["name"] == "dev-bot"
    assert "tasks" not in dev("my_work")


def test_release_task_keeps_a_status_that_is_not_in_progress(services, add, team, status):
    _, dev = team
    task = services.tasks.update(add("Build", assignee_id=dev.agent.id).id, status_id=status("Blocked"))
    answer = dev("release_task", id=task.id, version=task.version, reason="Waits for the vendor")
    assert (answer["task"]["status_name"], "assignee" in answer["task"]) == ("Blocked", False)


def test_release_task_is_for_the_assignee_of_an_unfinished_task(services, add, team, status, stored):
    pm, dev = team
    theirs = add("Theirs", assignee_id=pm.agent.id)
    nobody = add("Nobody's")
    done = services.tasks.update(add("Done", assignee_id=dev.agent.id).id, status_id=status("Done"))
    mine = add("Mine", assignee_id=dev.agent.id)
    before = stored()
    cases = [
        (theirs, f"Task {theirs.id} is not assigned to you: only its assignee gives it back"),
        (nobody, f"Task {nobody.id} is not assigned to you: only its assignee gives it back"),
        (done, f"Task {done.id} is finished: there is nothing to give back"),
    ]
    for task, text in cases:
        with pytest.raises(ToolError) as refused:
            dev("release_task", id=task.id, version=task.version, reason="No")
        assert str(refused.value) == f"Nothing was changed. {text}"
    with pytest.raises(ToolError, match=r"read it again|changed"):
        dev("release_task", id=mine.id, version=mine.version + 1, reason="No")
    assert stored() == before


def test_release_task_counts_one_change(services, work, add, connect):
    dev = connect("developer", name="dev-bot", max_changes=1)
    first, second = add("One"), add("Two")
    for task in (first, second):
        services.tasks.update(task.id, assignee_id=dev.agent.id)
    dev("release_task", id=first.id, version=first.version + 1, reason="Stuck")
    with pytest.raises(ToolError, match="WK may make 1 changes a day, and 0 more today: this call has 1"):
        dev("release_task", id=second.id, version=second.version + 1, reason="Stuck")


def test_release_task_on_a_paused_project_is_refused(services, work, add, team):
    _, dev = team
    task = add("Build", assignee_id=dev.agent.id)
    services.projects.set_agents_paused(work.id, True)
    with pytest.raises(ToolError) as refused:
        dev("release_task", id=task.id, version=task.version, reason="Stuck")
    assert (
        str(refused.value) == "Nothing was changed. A person paused the agents of WK: read only until they are resumed."
    )


# ---------------- team_status ----------------


def test_team_status_counts_the_team_s_work_in_that_project_only(services, work, add, team, connect, clock):
    pm, dev = team
    other = services.projects.add("Other", code="OT")
    services.actors.set_access(dev.agent.public_id, projects={work.id: "developer", other.id: "developer"})
    stranger = connect("developer", name="far-bot", projects={other.id: "developer"})
    for n in range(4):
        task = add(f"Work {n}", assignee_id=dev.agent.id)
        services.tasks.update(task.id, status="in_progress")
    done = add("Shipped", assignee_id=dev.agent.id)
    services.tasks.update(done.id, status="done")
    elsewhere = services.tasks.add("Elsewhere", project_id=other.id, assignee_id=dev.agent.id)
    services.tasks.update(elsewhere.id, status="in_progress")
    asked = add("Asked")
    dev("ask_human", id=asked.id, question="To the PM?")
    services.questions.ask(asked.id, "To the owner?")  # the person's: not the developer's
    stranger("add_comment", id=elsewhere.id, body="Hi")
    # A member of both whose only activity is in OT.
    both = connect("tester", name="both-bot", projects={work.id: "tester", other.id: "tester"})
    both("add_comment", id=elsewhere.id, body="Tested there")
    dev("add_comment", id=elsewhere.id, body="Later, elsewhere")

    members = {m["name"]: m for m in pm("team_status", project="WK")["members"]}
    assert "far-bot" not in members
    mine = members["dev-bot"]
    assert mine["role"] == "developer"
    assert (mine["in_progress"], mine["unfinished"], mine["done_today"]) == (4, 4, 1)
    assert len(mine["working_on"]) == 3
    assert mine["questions_waiting"] == 1
    # Its last activity there: the question, not the comment in OT.
    assert (mine["last_activity"]["type"], mine["last_activity"]["task"]["id"]) == ("asked", asked.id)
    assert "role" not in next(m for m in members.values() if m["kind"] == "human")
    assert members["both-bot"]["role"] == "tester"
    assert "last_activity" not in members["both-bot"]


def test_team_status_is_the_pm_s_of_that_project_only(services, work, connect):
    other = services.projects.add("Other", code="OT")
    mixed = connect("pm", name="mixed-bot", projects={work.id: "developer", other.id: "pm"})
    assert mixed("team_status", project="OT")["project"] == "OT"
    for tool in ("team_status", "project_health"):
        with pytest.raises(ToolError, match=f"^You are a developer in project WK: {tool} is not allowed there$"):
            mixed(tool, project="WK")
        with pytest.raises(ToolError, match=r"^Project ZZ not found$"):
            mixed(tool, project="ZZ")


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


def test_project_health_warns_of_bouncing_work_counted_in_the_project(services, work, add, team, connect, clock):
    pm, dev = team
    tester = connect("tester", name="test-bot", gateway=pm.gateway)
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


def test_only_the_changes_of_assignee_of_the_last_week_count(services, add, team, connect, clock):
    pm, dev = team
    tester = connect("tester", name="test-bot", gateway=pm.gateway)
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
