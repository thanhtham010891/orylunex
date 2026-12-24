"""The tools that read. The clock is Thursday 2026-12-10."""

import json
from datetime import date

import pytest

from orylunex.assistant import plans
from orylunex.assistant.toolbox import ToolError
from orylunex.assistant.views import MAX_HISTORY_VALUE


def titles(answer):
    return [t["title"] for t in answer["tasks"]]


def test_overview(services, work, add, ask):
    services.projects.update(work.id, description="New site")
    add("Late", due=date(2026, 12, 1))
    services.tasks.complete(add("Over").id)
    services.tasks.add("Loose")  # Home: outside
    services.tasks.add("Elsewhere", project_id=services.projects.add("Other").id, due=date(2026, 12, 1))
    services.settings.update(timezone="Asia/Ho_Chi_Minh", working_days=[0, 1, 2, 3, 4])
    services.settings.set_holidays([{"date": "2027-01-01", "name": "New Year", "yearly": True}])
    answer = ask("overview")
    assert (answer["today"], answer["weekday"], answer["timezone"]) == ("2026-12-10", "Thursday", "Asia/Ho_Chi_Minh")
    assert answer["working_days"] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    assert answer["holidays"] == [{"date": "2027-01-01", "name": "New Year"}]
    [shown] = answer["projects"]
    assert (shown["code"], shown["name"], shown["description"], shown["role"]) == ("WK", "Work", "New site", "viewer")
    assert (shown["tasks"], shown["unfinished"]) == (2, 1)
    assert "id" not in shown
    assert [s["category"] for s in shown["statuses"]] == ["open", "in_progress", "pending", "done"]
    assert "home" not in answer
    assert answer["you"] == {"id": ask.agent.id, "name": "viewer-bot", "kind": "agent"}
    assert answer["overdue"] == 1
    assert titles({"tasks": answer["most_overdue"]}) == ["Late"]


def test_an_agent_in_no_project_sees_an_empty_organization(services, connect):
    services.tasks.add("Loose")
    services.tasks.add("Elsewhere", project_id=services.projects.add("Other").id)
    alone = connect(projects={})
    answer = alone("overview")
    assert ("projects" not in answer, answer["overdue"]) == (True, 0)
    assert alone("find_tasks") == {"total": 0, "tasks": []}


def test_find_tasks_finds_unfinished_ones_unless_asked(services, add, ask):
    add("Open")
    services.tasks.update(add("Waiting").id, status="pending")
    services.tasks.complete(add("Over").id)
    services.tasks.add("Loose")  # Home: outside
    assert titles(ask("find_tasks")) == ["Open", "Waiting"]
    assert titles(ask("find_tasks", status="all")) == ["Open", "Waiting", "Over"]
    assert titles(ask("find_tasks", status="done")) == ["Over"]
    assert titles(ask("find_tasks", text="WAIT")) == ["Waiting"]
    assert ask("find_tasks", text="Loose") == {"total": 0, "tasks": []}


def test_find_tasks_in_some_projects_by_code(services, work, add, connect):
    other = services.projects.add("Frontend", code="FE")
    outside = services.projects.add("Secret", code="SEC")
    add("Back")
    services.tasks.add("Front", project_id=other.id)
    services.tasks.add("Hidden", project_id=outside.id)
    agent = connect(projects={work.id: "viewer", other.id: "developer"})
    assert titles(agent("find_tasks")) == ["Back", "Front"]
    assert titles(agent("find_tasks", projects=["fe"])) == ["Front"]
    assert titles(agent("find_tasks", projects=["WK", "FE"])) == ["Back", "Front"]
    for code in ("SEC", "HOME", "NOPE"):
        with pytest.raises(ToolError, match=f"^Project {code} not found$"):
            agent("find_tasks", projects=[code.lower()])
    with pytest.raises(ToolError, match="more than once"):
        agent("find_tasks", projects=["FE", "fe"])
    for wrong in (1, [], ["FE"] * 21):
        with pytest.raises(ToolError, match="projects"):
            agent("find_tasks", projects=wrong)
    assert agent("find_tasks", projects=None) == agent("find_tasks")  # null is left out, as for every filter


def test_a_row_is_enough_to_act_on(services, work, add, ask):
    first = add("First", due=date(2026, 12, 9), tags=["web"])
    second = add("Second", description="secret " * 20)
    services.dependencies.add(second.id, first.id)
    rows = {t["title"]: t for t in ask("find_tasks")["tasks"]}
    status = services.projects.statuses(work.id)[0]
    assert rows["First"] == {
        "id": first.id,
        "version": 1,
        "title": "First",
        "project": "WK",
        "status": "open",
        "status_id": status.id,
        "status_name": status.name,
        "priority": "medium",
        "due": "2026-12-09",
        "overdue": True,
        "tags": ["web"],
    }
    assert rows["Second"]["blocked"] is True
    assert rows["Second"]["has_description"] is True
    assert "secret" not in json.dumps(rows)


def test_find_tasks_pages(add, ask):
    for i in range(7):
        add(f"T{i}")
    first = ask("find_tasks", limit=3)
    assert (first["total"], len(first["tasks"]), first["more"]) == (7, 3, {"left": 4, "next_offset": 3})
    last = ask("find_tasks", limit=3, offset=6)
    assert (titles(last), "more" in last) == (["T6"], False)


def test_get_task(services, add, ask):
    blocker = add("Blocker")
    task = add(
        "Main",
        description="Long text",
    )
    after = add("After", description=f"Follows #{task.id}")
    services.dependencies.add(task.id, blocker.id)
    services.dependencies.add(after.id, task.id)
    answer = ask("get_task", id=task.id)
    assert answer["description"] == "Long text"
    assert [t["title"] for t in answer["blocked_by"]] == ["Blocker"]
    assert [t["title"] for t in answer["blocks"]] == ["After"]
    assert [t["title"] for t in answer["mentioned_in"]] == ["After"]
    assert "mentions" not in answer  # empty: left out
    assert "mentioned_in_left_out" not in answer
    assert [e["type"] for e in answer["history"]] == ["dependency_added", "created"]
    assert answer["history"][0]["at"] == "2026-12-10 09:00"
    services.settings.update(timezone="Asia/Ho_Chi_Minh")
    assert ask("get_task", id=task.id)["history"][0]["at"] == "2026-12-10 16:00"


def test_get_task_counts_all_the_links_it_leaves_out(services, add, ask, monkeypatch):
    monkeypatch.setattr("orylunex.assistant.access.view.MAX_LINKED", 1)
    monkeypatch.setattr("orylunex.dependencies.service.MAX_BLOCKING_LISTED", 2)
    monkeypatch.setattr("orylunex.mentions.service.MAX_MENTIONED_IN", 2)
    task = add("Main")
    for i in range(4):
        services.dependencies.add(add(f"Waits {i}").id, task.id)
        add(f"Names {i}", description=f"See #{task.id}")
    answer = ask("get_task", id=task.id)
    assert (len(answer["blocks"]), answer["blocks_left_out"]) == (1, 3)
    assert (len(answer["mentioned_in"]), answer["mentioned_in_left_out"]) == (1, 3)


def test_the_history_of_a_task_is_cut(services, add, ask):
    task = add("T", description="x" * 2000)
    for i in range(12):
        services.tasks.update(task.id, title=f"T{i}")
    services.tasks.update(task.id, description="y" * 2000)
    answer = ask("get_task", id=task.id)
    assert (len(answer["history"]), answer["history_left_out"]) == (10, 4)
    # A description's text is not in the history, only its lengths.
    assert answer["history"][0]["changes"]["description"] == {"from": 2000, "to": 2000}


def test_a_long_value_in_the_history_is_cut(services, add, ask):
    task = add("T")
    services.attachments.add(task.id, "a" * 250 + ".txt", b"x")
    (event, _created) = ask("get_task", id=task.id)["history"]
    assert len(event["changes"]["filename"]) == MAX_HISTORY_VALUE + 1  # the sign that it is cut


@pytest.fixture
def chain(services, work):
    """Project WK: A (3 days) blocks B (2 days), C alone (1 day), D without a date, E done."""
    project = work
    services.settings.update(timezone="UTC")

    def add(title, start, due):
        return services.tasks.add(title, project_id=project.id, start_date=start, due=due).id

    ids = {
        "A": add("A", date(2026, 12, 14), date(2026, 12, 16)),
        "B": add("B", date(2026, 12, 16), date(2026, 12, 17)),
        "C": add("C", date(2026, 12, 14), date(2026, 12, 14)),
        "D": add("D", None, None),
        "E": add("E", date(2026, 12, 1), date(2026, 12, 2)),
    }
    services.tasks.complete(ids["E"])
    services.dependencies.add(ids["B"], ids["A"])
    return project.id, ids


def test_get_plan(ask, chain):
    _, ids = chain
    answer = ask("get_plan", project="WK")
    assert answer["critical_path"] == {"working_days": 5, "task_ids": [ids["A"], ids["B"]]}
    assert answer["last_due_date"] == "2026-12-17"
    assert titles(answer) == ["E", "C", "A", "B", "D"]
    rows = {t["title"]: t for t in answer["tasks"]}
    assert (rows["B"]["blocked_by"], rows["B"]["blocked"], rows["B"]["critical"]) == ([ids["A"]], True, True)
    assert (rows["C"]["slack_days"], rows["C"]["version"]) == (4, 1)
    [conflict] = answer["conflicts"]  # B starts on the day A ends
    assert (conflict["task"]["title"], conflict["blocker"]["title"]) == ("B", "A")


def test_a_long_plan_is_cut_after_it_is_computed(monkeypatch, ask, chain):
    """The critical path is right and its tasks are kept, then the unfinished ones; finished ones go first."""
    monkeypatch.setattr(plans, "MAX_PLAN_TASKS", 3)
    answer = ask("get_plan", project="wk")
    assert answer["critical_path"]["working_days"] == 5
    assert (titles(answer), answer["tasks_left_out"]) == (["C", "A", "B"], 2)


def test_get_plan_of_an_unknown_or_outside_project(services, ask):
    services.projects.add("Secret", code="SEC")
    for code in ("ZZ", "SEC", "HOME"):
        with pytest.raises(ToolError, match=f"^Project {code} not found$"):
            ask("get_plan", project=code)
    with pytest.raises(ToolError, match="project"):
        ask("get_plan", project=1)


def test_get_plan_compares_with_the_baseline(services, ask, chain):
    project_id, ids = chain
    services.timeline.save_baseline(project_id)
    services.tasks.update(ids["B"], due=date(2026, 12, 18))  # one day later: every day works by default
    services.tasks.update(ids["C"], due=date(2026, 12, 15))
    late = services.tasks.add("Late", project_id=project_id, due=date(2026, 12, 21))

    answer = ask("get_plan", project="WK")

    assert answer["baseline"] == {
        "saved_at": "2026-12-10 09:00",
        "last_due_date": "2026-12-17",
        "last_due_date_now": "2026-12-21",
        "slip_working_days": 4,
    }
    rows = {t["id"]: t for t in answer["tasks"]}
    assert (rows[ids["B"]]["baseline_due"], rows[ids["B"]]["slip_days"]) == ("2026-12-17", 1)
    assert (rows[ids["A"]]["baseline_due"], rows[ids["A"]]["slip_days"]) == ("2026-12-16", 0)
    assert "baseline_due" not in rows[late.id]


def test_get_plan_without_a_baseline_says_nothing_of_it(ask, chain):
    answer = ask("get_plan", project="wk")
    assert "baseline" not in answer
    assert all("slip_days" not in t for t in answer["tasks"])
