"""The tools that write. The clock is Thursday 2026-12-10."""

from datetime import date, time

import pytest

from orylunex.assistant.toolbox import ToolError
from orylunex.assistant.writes import find_loop
from orylunex.tasks.models import Page, TaskSearch, TaskType

PLAN = [
    {"ref": "design", "title": "Design", "start_date": "2026-12-14", "due": "2026-12-16", "description": "- [ ] One"},
    {"ref": "build", "title": "Build", "start_date": "2026-12-17", "due": "2026-12-18", "blocked_by": ["design"]},
    {"ref": "live", "title": "Live", "due": "2026-12-21", "blocked_by": ["build"]},
    {"ref": "later", "title": "Later"},
]


def board(services, project_id):
    return [t.title for t in services.task_queries.query(TaskSearch(project=project_id), Page(sort="manual"))]


# ---------------- create_plan ----------------


def test_create_plan_in_a_project_of_the_agent(services, work, do):
    answer = do("create_plan", project="wk", tasks=PLAN)
    assert answer["saved"] is True
    assert answer["project"] == {"code": "WK", "name": "Work"}
    project = work
    ids = {t["ref"]: t["id"] for t in answer["tasks"]}
    assert list(ids) == ["design", "build", "live", "later"]
    assert [t["version"] for t in answer["tasks"]] == [1, 1, 1, 1]
    assert answer["critical_path"] == {"working_days": 6, "tasks": ["design", "build", "live"]}
    assert answer["last_due_date"] == "2026-12-21"
    assert answer["without_due_date"] == ["later"]
    assert "conflicts" not in answer
    assert [t.title for t in services.dependencies.list(ids["live"])[0]] == ["Build"]
    assert services.task_queries.get(ids["design"]).description == "- [ ] One"
    assert board(services, project.id) == ["Design", "Build", "Live", "Later"]


def test_a_plan_next_to_the_tasks_of_the_project(services, work, add, do):
    project = work
    old = add("Old", due=date(2026, 12, 15))
    tasks = [{"ref": "new", "title": "New", "start_date": "2026-12-15", "due": "2026-12-15", "blocked_by": [old.id]}]
    answer = do("create_plan", project="WK", tasks=tasks)
    assert answer["critical_path"]["tasks"] == [old.id, "new"]
    assert answer["conflicts"] == [
        {"task": "new", "starts": "2026-12-15", "blocker": old.id, "blocker_due": "2026-12-15"}
    ]
    assert board(services, project.id) == ["New", "Old"]  # the plan goes above what was there


def test_a_dry_run_saves_nothing_and_returns_no_ids(stored, do):
    before = stored()
    trial = do("create_plan", project="WK", tasks=PLAN, dry_run=True)
    assert stored() == before
    assert trial["saved"] is False
    assert not {"project", "tasks"} & set(trial)
    real = do("create_plan", project="WK", tasks=PLAN)
    outcome = ("critical_path", "last_due_date", "without_due_date")
    assert [trial[key] for key in outcome] == [real[key] for key in outcome]


@pytest.mark.parametrize(
    ("tasks", "wrong"),
    [
        ([{"ref": "a", "title": "A", "blocked_by": ["b"]}], "task 'a': no task of this call has the ref 'b'"),
        ([{"ref": "a", "title": "A", "blocked_by": ["a"]}], "wait for each other: a → a"),
        (
            [
                {"ref": "a", "title": "A", "blocked_by": ["b"]},
                {"ref": "b", "title": "B", "blocked_by": ["c"]},
                {"ref": "c", "title": "C", "blocked_by": ["a"]},
            ],
            "wait for each other: a → b → c → a",
        ),
        ([{"ref": "a", "title": "A"}, {"ref": "a", "title": "B"}], "used more than once: a"),
        (
            [{"ref": "a", "title": "A"}, {"ref": "b", "title": "B", "blocked_by": ["a", "a"]}],
            "task 'b': blocked_by names 'a' more than once",
        ),
        ([{"ref": "a", "title": "A"}, {"ref": "b", "title": " "}], "task 'b': Title"),
        ([{"ref": "a", "title": "A", "type": "milestone"}], "task 'a': A milestone needs a due date"),
        ([{"ref": "a", "title": "A", "start_date": "2026-12-12", "due": "2026-12-11"}], "task 'a': start_date"),
        # Refused by the input guard, before the plan is read: as is a task of another project.
        ([{"ref": "a", "title": "A", "blocked_by": [99]}], "Nothing was changed. Task 99 not found"),
        ([{"ref": "a", "title": "A", "due": "tomorrow"}], "tasks.0.due: "),
        ([], "tasks: "),
        ([{"ref": f"t{i}", "title": "T"} for i in range(101)], "tasks: "),
        (
            [{"ref": f"t{i}", "title": "T", "blocked_by": list(range(1, 5))} for i in range(76)],
            "at most 300 dependencies",
        ),
        (
            [{"ref": f"t{i}", "title": "T"} for i in range(21)]
            + [{"ref": "last", "title": "L", "blocked_by": [f"t{i}" for i in range(21)]}],
            "task 'last': A task can be blocked by at most 20 tasks",
        ),
    ],
)
def test_a_wrong_plan_is_refused_and_leaves_nothing(stored, do, tasks, wrong):
    before = stored()
    with pytest.raises(ToolError) as refused:
        do("create_plan", project="WK", tasks=tasks)
    assert wrong in str(refused.value)
    assert str(refused.value).startswith("Nothing was ")
    assert stored() == before


def test_a_plan_goes_into_a_project_of_the_agent_and_never_makes_one(services, stored, do):
    services.projects.add("Secret", code="SEC")
    task = [{"ref": "a", "title": "A"}]
    before = stored()
    with pytest.raises(ToolError, match="project: Field required"):
        do("create_plan", tasks=task)
    with pytest.raises(ToolError, match="new_project: Extra inputs"):
        do("create_plan", project="WK", new_project={"name": "New"}, tasks=task)
    with pytest.raises(ToolError, match="project_id: Extra inputs"):
        do("create_plan", project="WK", project_id=1, tasks=task)
    for code in ("ZZ", "SEC", "HOME"):
        with pytest.raises(ToolError, match=f"Project {code} not found"):
            do("create_plan", project=code, tasks=task)
    assert stored() == before


def test_a_plan_waits_only_for_tasks_of_its_project(services, work, add, connect):
    elsewhere = services.tasks.add("Elsewhere", project_id=services.projects.add("Secret").id)
    other = services.projects.add("Frontend", code="FE")
    member = add("Front", project_id=other.id)
    agent = connect(projects=[work.id, other.id])
    with pytest.raises(ToolError, match=f"Task {elsewhere.id} not found"):
        agent("create_plan", project="WK", tasks=[{"ref": "a", "title": "A", "blocked_by": [elsewhere.id]}])
    with pytest.raises(
        ToolError, match=f"Task {member.id} is in project FE: link tasks of two projects with link_tasks"
    ):
        agent("create_plan", project="WK", tasks=[{"ref": "a", "title": "A", "blocked_by": [member.id]}])


def test_the_largest_plan(services, work, connect):
    """100 tasks, each blocked by the three before it: 394 changes, within a busy PM's daily limit."""
    do = connect(name="pm-bot", max_changes=5000)
    refs = [f"t{i}" for i in range(100)]
    tasks = [
        {"ref": ref, "title": ref.upper(), "due": "2026-12-14", "blocked_by": refs[max(0, i - 3) : i]}
        for i, ref in enumerate(refs)
    ]
    answer = do("create_plan", project="WK", tasks=tasks)
    assert answer["critical_path"]["working_days"] == 100
    assert (len(answer["conflicts"]), answer["conflicts_left_out"]) == (20, 274)
    assert board(services, work.id) == [f"T{i}" for i in range(100)]


def test_find_loop():
    assert find_loop({}) is None
    assert find_loop({"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []}) is None  # two ways to d are no loop
    assert find_loop({"a": ["b"], "b": ["c"], "c": ["b"]}) == ["b", "c", "b"]
    assert find_loop({str(i): [str(i + 1)] for i in range(5000)} | {"5000": []}) is None


# ---------------- create_tasks ----------------


def test_create_tasks_in_a_project_of_the_agent(services, work, do):
    project = work
    full = {
        "title": "Full",
        "description": "Text",
        "priority": "high",
        "start_date": "2026-12-14",
        "start_time": "09:00",
        "due": "2026-12-14",
        "due_time": "10:30",
        "tags": ["Web"],
    }
    answer = do("create_tasks", project="wk", tasks=[full, {"title": "Second"}])
    assert [t["title"] for t in answer["tasks"]] == ["Full", "Second"]
    made = services.task_queries.get(answer["tasks"][0]["id"])
    assert (made.description, made.priority.value, made.tags) == ("Text", "high", ["web"])
    assert (made.start_time, made.due_time) == (time(9), time(10, 30))
    assert board(services, project.id) == ["Full", "Second"]
    for elsewhere in ("home", "inbox", 1, None):
        with pytest.raises(ToolError, match=r"not found|project"):
            do("create_tasks", project=elsewhere, tasks=[{"title": "Loose"}])
    assert board(services, None) == []


def test_a_new_task_has_what_waits_for_it_from_the_start(services, work, add, do):
    goal = add("Goal", type=TaskType.MILESTONE, due=date(2026, 12, 21))
    [made] = do("create_tasks", project="WK", tasks=[{"title": "Build", "blocks": [goal.id]}])["tasks"]
    assert [t.id for t in services.dependencies.list(goal.id)[0]] == [made["id"]]
    tasks = [
        {"ref": "a", "title": "A", "due": "2026-12-15", "blocks": [goal.id]},
        {"ref": "b", "title": "B", "start_date": "2026-12-16", "due": "2026-12-16", "blocked_by": ["a", made["id"]]},
    ]
    planned = do("create_plan", project="WK", tasks=tasks)
    assert planned["critical_path"]["tasks"][0] == "a"
    ids = {t["ref"]: t["id"] for t in planned["tasks"]}
    assert {t.id for t in services.dependencies.list(goal.id)[0]} == {made["id"], ids["a"]}


def test_what_a_new_task_cannot_block_undoes_the_whole_call(stored, services, work, add, connect):
    elsewhere = services.projects.add("Other", code="OT")
    goal, other = add("Goal"), add("Elsewhere", project_id=elsewhere.id)
    do = connect(projects=[work.id, elsewhere.id])
    before = stored()
    for blocks, refusal in (
        ([goal.id, goal.id], rf"tasks\.0 \('New'\): blocks names {goal.id} more than once"),
        ([goal.id, other.id], rf"tasks\.0 \('New'\): .*{other.id} is in project OT"),
        ([goal.id, 999], "Task 999 not found"),
    ):
        with pytest.raises(ToolError, match=refusal):
            do("create_tasks", project="WK", tasks=[{"title": "New", "blocks": blocks}])
    loop = {"ref": "r", "title": "R", "blocks": [goal.id], "blocked_by": [goal.id]}
    with pytest.raises(ToolError, match=r"Nothing was changed\. task 'r': "):
        do("create_plan", project="WK", tasks=[loop])
    many = [{"title": f"T{n}", "blocks": [goal.id, 999]} for n in range(26)]
    with pytest.raises(ToolError, match="at most 50 dependencies"):
        do("create_tasks", project="WK", tasks=many)
    assert stored() == before


def test_one_refused_task_undoes_the_whole_call(stored, do):
    before = stored()
    with pytest.raises(ToolError, match=r"Nothing was changed\. tasks\.1 \('Bad'\): A milestone needs a due date"):
        do("create_tasks", project="WK", tasks=[{"title": "Good"}, {"title": "Bad", "type": "milestone"}])
    with pytest.raises(ToolError, match="Project P7 not found"):
        do("create_tasks", project="p7", tasks=[{"title": "Good"}])
    with pytest.raises(ToolError, match="tasks: "):
        do("create_tasks", project="WK", tasks=[{"title": "T"}] * 51)
    assert stored() == before


# ---------------- update_tasks ----------------


def test_update_tasks_changes_only_what_is_sent(services, work, add, do):
    project = work
    a = add("A", due=date(2026, 12, 14), tags=["x"], description="Kept")
    b = add("B", due=date(2026, 12, 14), due_time=time(9))
    answer = do(
        "update_tasks",
        tasks=[
            {"id": a.id, "version": 1, "due": "2026-12-15"},
            {"id": b.id, "version": 1, "due": None, "status": "pending", "resume_on": "2026-12-20"},
        ],
    )
    assert [(t["id"], t["version"]) for t in answer["tasks"]] == [(a.id, 2), (b.id, 2)]
    a, b = services.task_queries.get(a.id), services.task_queries.get(b.id)
    assert (a.due, a.description, a.tags, a.project_id) == (date(2026, 12, 15), "Kept", ["x"], project.id)
    assert (b.due, b.due_time, b.status.value, b.resume_on) == (None, None, "pending", date(2026, 12, 20))


def test_update_tasks_sets_a_status_of_the_project(services, work, add, do):
    project = work
    task = add("T")
    doing = next(s for s in services.projects.statuses(project.id) if s.category == "in_progress")
    [row] = do("update_tasks", tasks=[{"id": task.id, "version": 1, "status_id": doing.id}])["tasks"]
    assert (row["status"], row["status_name"]) == ("in_progress", doing.name)


def test_updates_are_applied_in_order(services, add, stored, do):
    first, second = add("First"), add("Second")
    services.dependencies.add(second.id, first.id)
    done = [{"id": t.id, "version": 1, "status": "done"} for t in (first, second)]
    before = stored()
    with pytest.raises(ToolError, match=rf"task {second.id}: .*blocked by unfinished"):
        do("update_tasks", tasks=done[::-1])
    assert stored() == before
    assert [t["status"] for t in do("update_tasks", tasks=done)["tasks"]] == ["done", "done"]


def test_a_task_changed_meanwhile_undoes_the_whole_call(services, add, stored, do):
    a, b = add("A"), add("B")
    services.tasks.update(b.id, title="B2")
    before = stored()
    with pytest.raises(ToolError, match=rf"task {b.id}: .*Its version is now 2"):
        do("update_tasks", tasks=[{"id": t.id, "version": 1, "priority": "high"} for t in (a, b)])
    assert stored() == before


@pytest.mark.parametrize(
    ("change", "wrong"),
    [
        ({}, "At least one field"),
        ({"title": None}, "title must not be null"),
        ({"project_id": 1}, "project_id: Extra inputs"),  # agents never move a task to another project
        ({"checklist": []}, "checklist: "),  # not a field
        ({"due_time": "09:00:00"}, "due_time: "),
        ({"status": "missed"}, "status: "),
    ],
)
def test_a_wrong_change_is_refused(add, do, change, wrong):
    task = add("T")
    with pytest.raises(ToolError) as refused:
        do("update_tasks", tasks=[{"id": task.id, "version": 1, **change}])
    assert wrong in str(refused.value)


def test_a_task_is_given_once(add, do):
    task = add("T")
    for tool, extra in (("update_tasks", {"title": "X"}), ("trash_tasks", {})):
        with pytest.raises(ToolError, match=f"given more than once: {task.id}"):
            do(tool, tasks=[{"id": task.id, "version": 1, **extra}] * 2)


# ---------------- link_tasks ----------------


def test_link_tasks_turns_a_dependency_around(services, add, do):
    a, b = add("A"), add("B")
    assert do("link_tasks", add=[{"task": b.id, "blocked_by": a.id}]) == {"added": 1, "removed": 0}
    around = {"add": [{"task": a.id, "blocked_by": b.id}], "remove": [{"task": b.id, "blocked_by": a.id}]}
    assert do("link_tasks", **around) == {"added": 1, "removed": 1}
    assert [t.title for t in services.dependencies.list(a.id)[0]] == ["B"]


def test_refused_links_leave_nothing(add, stored, do):
    a, b = add("A"), add("B")
    link, back = {"task": a.id, "blocked_by": b.id}, {"task": b.id, "blocked_by": a.id}
    before = stored()
    for arguments, wrong in (
        ({"add": [link, back]}, f"add {b.id} blocked by {a.id}: .*cycle"),
        ({"remove": [link]}, f"remove {a.id} blocked by {b.id}: .*not blocked"),
        ({"add": [link, link]}, "given more than once"),
        ({}, "Give 1 to 50 dependencies"),
        ({"add": [{"task": a.id, "blocked_by": b.id}] * 51}, "Give 1 to 50 dependencies"),
    ):
        with pytest.raises(ToolError, match=wrong):
            do("link_tasks", **arguments)
    assert stored() == before


# ---------------- trash_tasks ----------------


def test_trash_tasks(services, add, do):
    a, b = add("A"), add("B")
    services.settings.update(trash_retention_days=10)
    answer = do("trash_tasks", tasks=[{"id": a.id, "version": 1}, {"id": b.id, "version": 1}])
    assert answer == {"trashed": 2, "can_be_restored_for_days": 10}
    assert services.tasks.restore(a.id).title == "A"


def test_trash_refuses_a_changed_task_and_a_run(services, work, add, stored, do):
    a, b = add("A"), add("B")
    services.tasks.update(b.id, title="B2")
    schedule = services.schedules.add(
        "S",
        {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"},
        project_id=work.id,
    )
    (run,) = services.schedule_queries.runs(schedule.id)
    run = services.tasks.update(run.id, assignee_id=do.agent.id)
    before = stored()
    with pytest.raises(ToolError, match="Its version is now 2"):
        do("trash_tasks", tasks=[{"id": a.id, "version": 1}, {"id": b.id, "version": 1}])
    with pytest.raises(ToolError, match="skip it, or delete the schedule"):
        do("trash_tasks", tasks=[{"id": a.id, "version": 1}, {"id": run.id, "version": run.version}])
    assert stored() == before


# ---------------- the history ----------------


def test_every_change_says_it_was_made_by_an_assistant(wrote, do):
    mine = wrote("Mine", assignee_id=do.agent.id)
    [made] = do("create_tasks", project="WK", tasks=[{"title": "Theirs"}])["tasks"]
    do("link_tasks", add=[{"task": mine.id, "blocked_by": made["id"]}])
    do("update_tasks", tasks=[{"id": mine.id, "version": 1, "title": "Renamed"}])
    history = do("get_task", id=mine.id)["history"]
    assert [(e["type"], e.get("via")) for e in history] == [
        ("updated", "assistant"),
        ("dependency_added", "assistant"),
        ("created", None),
    ]


# ---------------- shift_followers ----------------


def test_shift_followers_after_a_due_date_moved(services, add, stored, do):
    services.settings.update(working_days=[0, 1, 2, 3, 4])
    first = add("First", due=date(2026, 12, 18))  # a Friday
    after = add("After", start_date=date(2026, 12, 21), due=date(2026, 12, 22))
    services.dependencies.add(after.id, first.id)
    do("update_tasks", tasks=[{"id": first.id, "version": 1, "due": "2026-12-21"}])
    moved = {"task": first.id, "old_date": "2026-12-18", "new_date": "2026-12-21"}

    before = stored()
    trial = do("shift_followers", **moved, dry_run=True)
    assert stored() == before
    assert (trial["saved"], trial["days"], [t["title"] for t in trial["tasks"]]) == (False, 1, ["After"])
    with pytest.raises(ToolError, match="tasks, plan: send the tasks of the dry run"):
        do("shift_followers", **moved)
    agreed = [{"id": t["id"], "version": t["version"]} for t in trial["tasks"]]
    with pytest.raises(ToolError, match="tasks, plan"):
        do("shift_followers", **moved, tasks=agreed)
    answer = do("shift_followers", **moved, tasks=agreed, plan=trial["plan"])
    assert answer == {**trial, "saved": True}
    with pytest.raises(ToolError, match="changed since the preview"):
        do("shift_followers", **moved, tasks=agreed, plan=trial["plan"])
    shifted = services.task_queries.get(after.id)
    assert (shifted.start_date, shifted.due, shifted.version) == (date(2026, 12, 22), date(2026, 12, 23), 2)
    assert services.task_queries.history(after.id)[0][0].via == "assistant"


def test_shift_followers_refuses_as_the_page_does(do):
    with pytest.raises(ToolError, match="Task 9 not found"):
        do("shift_followers", task=9, old_date="2026-12-18", new_date="2026-12-21", tasks=[], plan="p")
    with pytest.raises(ToolError, match="new_date: "):
        do("shift_followers", task=9, old_date="2026-12-18", new_date="next week")


def test_shift_followers_moves_nothing_when_a_follower_is_outside(services, add, stored, do):
    first = add("First", due=date(2026, 12, 18))
    inside = add("Inside", start_date=date(2026, 12, 21), due=date(2026, 12, 22))
    outside = add(
        "Outside", project_id=services.projects.add("Secret").id, start_date=date(2026, 12, 21), due=date(2026, 12, 22)
    )
    services.dependencies.add(inside.id, first.id)
    services.dependencies.add(outside.id, first.id)
    services.tasks.update(first.id, due=date(2026, 12, 21))
    before = stored()
    with pytest.raises(ToolError, match="1 tasks that wait for it are in other projects: they cannot be moved"):
        do("shift_followers", task=first.id, old_date="2026-12-18", new_date="2026-12-21", dry_run=True)
    assert stored() == before


def test_shift_followers_stops_at_a_follower_in_a_project_the_agent_does_not_lead(services, work, add, connect):
    other = services.projects.add("Frontend", code="FE")
    first = add("First", due=date(2026, 12, 18))
    after = add("After", project_id=other.id, start_date=date(2026, 12, 21), due=date(2026, 12, 22))
    services.dependencies.add(after.id, first.id)
    services.tasks.update(first.id, due=date(2026, 12, 21))
    agent = connect()
    with pytest.raises(ToolError, match="1 tasks that wait for it are in other projects"):
        agent("shift_followers", task=first.id, old_date="2026-12-18", new_date="2026-12-21", dry_run=True)
