"""Decisions that wait: which calls of a PM are kept as proposals, whatever tool they come by, and what happens when a
person agrees. The clock is Thursday 2026-12-10."""

import json
from datetime import date, timedelta

import pytest
from assistant_support import executor_of

from orylunex.actors.models import actor_ref
from orylunex.assistant.access import gate
from orylunex.assistant.errors import ToolError
from orylunex.core.acting import acting
from orylunex.proposals.models import State
from orylunex.proposals.service import MAX_WAITING_PER_PROJECT, AgentsPausedError, AlreadyDecidedError, MergingError
from orylunex.services import build_services

GOAL = {"title": "Beta", "type": "milestone", "due": "2026-12-21"}
WHY = "The Brief asks for a beta"


@pytest.fixture
def stored(stored):
    """All that a call may change but the proposal itself, whose own id is counted too."""

    def rows():
        found = stored()
        found["sqlite_sequence"] = [row for row in found["sqlite_sequence"] if row[0] != "proposals"]
        return found

    return rows


@pytest.fixture
def people(db, tmp_path, clock):
    """The services of the web process: they run what is agreed."""
    files = tmp_path / "files"
    return build_services(db, files, clock=clock, executor=executor_of(db, files, clock))


@pytest.fixture
def approve(people):
    def run(proposal_id, note=""):
        with acting(actor_ref(people.actors.get(1))):
            return people.proposals.approve(proposal_id, note)

    return run


@pytest.fixture
def goal(add):
    return add("Beta", type="milestone", due=date(2026, 12, 21))


@pytest.fixture
def mate(do):
    [made] = do("set_team", project="WK", team=[{"name": "ann", "about": "Codes", "model": "sonnet"}])["team"]
    return made["id"]


def move(task, due="2026-12-23", **more):
    return {"tasks": [{"id": task.id, "version": task.version, "due": due}], "why": WHY, **more}


def close(task):
    return {"tasks": [{"id": task.id, "version": task.version, "status": "done"}], "why": WHY}


def finish(goal, not_tried=""):
    return close(goal) | {"not_tried": not_tried}


# ---------------- which calls wait ----------------


def milestone_calls(goal, plain, done):
    one = {"id": goal.id, "version": goal.version}
    return {
        "a plan": ("create_plan", {"project": "WK", "tasks": [{"ref": "a", "title": "A"}, {"ref": "m", **GOAL}]}),
        "new tasks": ("create_tasks", {"project": "WK", "tasks": [{"title": "Plain"}, GOAL]}),
        "a date": ("update_tasks", {"tasks": [{**one, "due": "2026-12-22"}]}),
        "a time": ("update_tasks", {"tasks": [{**one, "due_time": "12:00"}]}),
        "a title": ("update_tasks", {"tasks": [{**one, "title": "Gamma"}]}),
        "a text": ("update_tasks", {"tasks": [{**one, "description": "More"}]}),
        "finishing": ("update_tasks", {"tasks": [{**one, "status": "done"}], "not_tried": "The page"}),
        "mixed": ("update_tasks", {"tasks": [{"id": plain.id, "version": 1, "title": "X"}, {**one, "title": "Y"}]}),
        "reopening": ("update_tasks", {"tasks": [{"id": done.id, "version": done.version, "status": "open"}]}),
        "the trash": ("trash_tasks", {"tasks": [one]}),
    }


CASES = ["a plan", "new tasks", "a date", "a time", "a title", "a text", "finishing", "mixed", "reopening", "the trash"]


@pytest.mark.parametrize("case", CASES)
def test_what_a_person_decides_waits_then_happens(case, services, add, goal, stored, do, approve):
    plain, old = add("Plain"), add("Alpha", type="milestone", due=date(2026, 12, 11))
    tool, arguments = milestone_calls(goal, plain, services.tasks.complete(old.id))[case]
    before = stored()
    with pytest.raises(ToolError, match=r"^Nothing was changed\. This waits for a person's agreement: send it again"):
        do(tool, **arguments)
    answer = do(tool, **arguments, why=WHY)
    assert stored() == before
    assert answer == {"saved": False, "proposal": 1, "waits_for": "a person"}

    shown = do("get_proposal", id=1)
    assert (shown["why"], shown["state"], "problem" in shown) == (WHY, "waits_person", False)
    assert shown["changes"] and stored() == before

    decided = approve(1)
    assert (decided.state, decided.reason, decided.decided_by["name"]) == (State.APPLIED, "", "Me")
    assert stored() != before


def test_the_table_of_who_agrees():
    """Both columns, though no project has a second PM yet: what needs only that one takes effect at once."""
    assert gate.SECOND_PM is False
    e = gate.Effect
    due = {"due": ("2026-12-18", "2026-12-21")}
    text = {"description": ("a", "b")}
    other = [
        e("team", 1),
        e("make", 1),
        e("trash", 1, 5),
        e("link", 1, 5, blocker=6),
        e("unlink", 1, 5, blocker=6),
        e("change", 1, 5, fields=due, shifted=True),
        e("change", 1, 5, closes=True),
        e("change", 1, 5, reopens=True, finished=True),
        e("change", 1, 5, fields=text, finished=True),
        e("change", 1, 5, fields=text, persons_text=True),
        e("attach", 1, 5, finished=True),
    ]
    assert [gate.needs(x) for x in other] == [gate.OTHER_PM] * len(other)
    free = [
        e("change", 1, 5, fields=due),
        e("change", 1, 5, fields=text),
        e(
            "change",
            1,
            5,
            fields={"status": (1, 2), "assignee_id": (1, 2), "priority": ("low", "high"), "tags": ([], [])},
        ),
        e("change", 1, 5, milestone=True, fields={"assignee_id": (None, 1)}),
        e("attach", 1, 5),
        e("say", 1),
    ]
    assert [gate.needs(x) for x in free] == [gate.NOBODY] * len(free)
    milestone = [
        e("make", 1, milestone=True),
        e("trash", 1, 5, milestone=True),
        e("change", 1, 5, milestone=True, fields=due),
        e("change", 1, 5, milestone=True, fields=due, shifted=True),
        e("change", 1, 5, milestone=True, closes=True),
    ]
    assert [gate.needs(x) for x in milestone] == [gate.BOTH] * len(milestone)


def test_a_pm_s_other_changes_take_effect_at_once(add, goal, do):
    task = add("Plain")
    assert do("update_tasks", tasks=[{"id": task.id, "version": 1, "due": "2026-12-18"}])["tasks"]
    assert do("link_tasks", add=[{"task": goal.id, "blocked_by": task.id}])["added"] == 1
    assert do("update_tasks", tasks=[{"id": goal.id, "version": 1, "priority": "high"}])["tasks"]
    assert do("update_tasks", tasks=[{"id": task.id, "version": 2, "status": "done"}])["tasks"]
    assert "proposals" not in do("my_work")


def test_a_milestone_moved_by_its_followers_waits(services, add, goal, do, approve):
    first = add("First", due=date(2026, 12, 16))
    services.dependencies.add(goal.id, first.id)
    moved = {"task": first.id, "old_date": "2026-12-16", "new_date": "2026-12-17"}
    trial = do("shift_followers", **moved, dry_run=True)
    seen = [{"id": t["id"], "version": t["version"]} for t in trial["tasks"]]
    held = do("shift_followers", **moved, tasks=seen, plan=trial["plan"], why=WHY)
    assert held["waits_for"] == "a person"
    services.tasks.update(goal.id, priority="high")  # its version is another one now, and its date the same
    assert approve(held["proposal"]).state == State.APPLIED
    assert services.tasks.get(goal.id).due == date(2026, 12, 22)


def test_a_dry_run_and_a_refused_call_are_no_proposal(do, people):
    assert do("create_plan", project="WK", tasks=[{"ref": "m", **GOAL}], dry_run=True)["saved"] is False
    with pytest.raises(ToolError, match="A milestone needs a due date"):
        do("create_tasks", project="WK", tasks=[{"title": "M", "type": "milestone"}], why=WHY)
    assert people.proposals.waiting() == []


def test_what_waits_names_one_project(services, work, add, connect, goal):
    other = services.projects.add("Other", code="OT")
    pm = connect(projects=[work.id, other.id])
    elsewhere = add("There", project_id=other.id)
    both = [{"id": goal.id, "version": 1, "title": "X"}, {"id": elsewhere.id, "version": 1, "title": "Y"}]
    with pytest.raises(ToolError, match="names one project only"):
        pm("update_tasks", tasks=both, why=WHY)


def test_a_proposal_counts_as_one_change(connect):
    pm = connect(max_changes=2)
    tasks = [{"title": f"T{n}"} for n in range(5)]
    assert pm("create_tasks", project="WK", tasks=[*tasks, GOAL], why=WHY)["proposal"]
    assert pm("create_tasks", project="WK", tasks=[{"title": "One"}])["tasks"]
    with pytest.raises(ToolError, match="changes a day"):
        pm("create_tasks", project="WK", tasks=[{"title": "Two"}])


# ---------------- when it runs ----------------


def test_the_events_name_the_proposer(services, goal, do, approve):
    approve(do("update_tasks", **move(goal))["proposal"])
    [event] = [e for e in do("get_task", id=goal.id)["history"] if "due" in e["changes"]]
    assert (event["by"]["id"], event["via"]) == (do.agent.id, "assistant")


def test_a_plan_is_approved_though_other_tasks_changed(services, add, do, approve):
    old = add("Old", due=date(2026, 12, 15))
    plan = [{"ref": "a", "title": "A", "due": "2026-12-18", "blocked_by": [old.id]}, {"ref": "m", **GOAL}]
    held = do("create_plan", project="WK", tasks=plan, why=WHY)
    services.tasks.update(old.id, title="Older", due=date(2026, 12, 16))
    add("Another")
    shown = do("get_proposal", id=held["proposal"])
    assert "problem" not in shown
    assert shown["plan_outcome"]["last_due_date"] == "2026-12-21"
    assert [(c["act"], c.get("new"), c.get("blocked_by")) for c in shown["changes"]] == [
        ("make", 1, None),
        ("make", 2, None),
        ("link", 1, old.id),
    ]
    assert approve(held["proposal"]).state == State.APPLIED
    assert {t.title for t in services.task_queries.query()} == {"Older", "Another", "A", "Beta"}


def test_a_field_changed_in_between_voids_it_and_a_new_assignee_does_not(services, goal, mate, do, approve, stored):
    held = do("update_tasks", **move(goal))
    services.tasks.update(goal.id, assignee_id=mate)
    assert "problem" not in do("get_proposal", id=held["proposal"])
    services.tasks.update(goal.id, due=date(2026, 12, 22))
    before = stored()
    reason = f"The due of task {goal.id} is no longer as it was when this was proposed"
    assert do("get_proposal", id=held["proposal"])["problem"] == reason
    decided = approve(held["proposal"])
    assert (decided.state, decided.reason) == (State.VOID, reason)
    assert stored() == before
    [mine] = do("my_work")["proposals"]
    assert (mine["state"], mine["reason"], mine["decided_by"]["kind"]) == ("void", reason, "person")


def test_a_note_stays_readable_beside_what_voided_the_proposal(services, goal, do, approve):
    held = do("update_tasks", **move(goal))
    services.tasks.update(goal.id, due=date(2026, 12, 22))
    decided = approve(held["proposal"], "Tell the shop")
    fault = f"The due of task {goal.id} is no longer as it was when this was proposed"
    assert (decided.state, decided.reason) == (State.VOID, f"{fault}\n\nApproved with the note: Tell the shop")
    assert do("my_work")["proposals"][0]["reason"] == decided.reason


def test_a_text_changed_in_between_voids_the_end_of_a_milestone(services, goal, do, approve):
    held = do("update_tasks", **finish(goal))
    services.tasks.update(goal.id, description="And one more thing")
    decided = approve(held["proposal"])
    assert (decided.state, "description of task" in decided.reason) == (State.VOID, True)
    assert services.tasks.get(goal.id).is_open


def test_a_rule_that_refuses_it_now_voids_it(services, goal, do, approve):
    held = do("create_tasks", project="WK", tasks=[{"title": "For ann", "assignee_id": do.agent.id}, GOAL], why=WHY)
    services.actors.set_disabled(do.agent.public_id, True)
    assert approve(held["proposal"]).state == State.VOID
    services.actors.set_disabled(do.agent.public_id, False)
    services.tasks.delete(goal.id)
    again = do("create_tasks", project="WK", tasks=[GOAL], why=WHY)
    assert approve(again["proposal"]).state == State.APPLIED


def test_more_work_in_a_milestone_ends_the_proposal_to_finish_it(services, add, goal, do, people):
    """The Brief changed after the PM proposed the end, and the PM gave the milestone another task."""
    done = add("First")
    services.dependencies.add(goal.id, done.id)
    services.tasks.complete(done.id)
    first, other = do("update_tasks", **finish(goal))["proposal"], add("Other", type="milestone", due=goal.due)
    kept = do("update_tasks", **finish(other))["proposal"]
    decided = people.proposals.last_decided(goal.project_id, do.agent.id)

    late = add("Late")
    do("link_tasks", add=[{"task": goal.id, "blocked_by": late.id}])
    ended = people.proposals.get(first)
    assert (ended.state, f"task {late.id}" in ended.reason) == (State.VOID, True)
    assert people.proposals.get(kept).state == State.WAITS_PERSON
    # It did so itself: it is not started again to be told.
    assert people.proposals.last_decided(goal.project_id, do.agent.id) == decided

    services.tasks.complete(late.id)
    again = do("update_tasks", **finish(services.tasks.get(goal.id)))["proposal"]
    services.tasks.update(done.id, status="open")  # a person reopens a task: the PM learns of it
    assert people.proposals.get(again).state == State.VOID
    assert people.proposals.last_decided(goal.project_id, do.agent.id) > decided


def test_milestones_that_end_together_do_not_hold_each_other_open(services, add, goal, do, people, approve):
    after = add("After", type="milestone", due=goal.due)
    services.dependencies.add(after.id, goal.id)
    both = {"tasks": [*close(goal)["tasks"], *close(after)["tasks"]], "why": WHY, "not_tried": ""}
    held = do("update_tasks", **both)["proposal"]
    a, b = add("A"), add("B")
    do("link_tasks", add=[{"task": a.id, "blocked_by": b.id}])
    assert people.proposals.get(held).state == State.WAITS_PERSON
    assert approve(held).state == State.APPLIED


def test_a_milestone_that_only_changes_its_status_may_have_open_tasks(services, work, add, goal, do, people):
    services.dependencies.add(goal.id, add("First").id)
    items = [
        {"id": s.id, "name": s.name, "color": s.color, "category": s.category}
        for s in services.projects.statuses(work.id)
    ]
    services.projects.set_statuses(work.id, None, [*items, {"name": "Backlog", "color": "slate", "category": "open"}])
    backlog = next(s.id for s in services.projects.statuses(work.id) if s.name == "Backlog")
    change = {"id": goal.id, "version": goal.version, "status_id": backlog, "due": "2026-12-23"}
    held = do("update_tasks", tasks=[change], why=WHY)["proposal"]
    a, b = add("A"), add("B")
    do("link_tasks", add=[{"task": a.id, "blocked_by": b.id}])
    assert people.proposals.get(held).state == State.WAITS_PERSON


def test_more_work_from_another_project_ends_it_too_and_is_not_named(services, add, goal, do, connect, people):
    other = services.projects.add("Other", code="OT").id
    elsewhere, theirs = add("Hidden", project_id=other), connect(projects=[other], name="secret-bot")
    held = do("update_tasks", **finish(goal))["proposal"]
    services.dependencies.add(goal.id, elsewhere.id)
    ended = people.proposals.get(held)
    assert ended.state == State.VOID
    assert "more work since: a task in another project." in ended.reason

    services.tasks.complete(elsewhere.id)
    again = do("update_tasks", **finish(services.tasks.get(goal.id)))["proposal"]
    version = services.tasks.get(elsewhere.id).version
    theirs("update_tasks", tasks=[{"id": elsewhere.id, "version": version, "status": "open"}])
    assert people.proposals.get(again).state == State.VOID
    assert "secret-bot" not in json.dumps([do("get_proposal", id=again), do("my_work")])


def test_the_end_of_a_milestone_says_what_nobody_tried(goal, do, people):
    with pytest.raises(ToolError, match=f"Say with `not_tried` what of milestone {goal.id}"):
        do("update_tasks", **finish(goal, "  "))
    with pytest.raises(ToolError, match=f"Say with `not_tried` what of milestone {goal.id}"):
        do("update_tasks", **close(goal))
    assert people.proposals.waiting() == []
    held = do("update_tasks", **finish(goal, "The page was never opened: open index.html"))["proposal"]
    assert do("get_proposal", id=held)["not_tried"] == "The page was never opened: open index.html"
    tried = do("update_tasks", **finish(goal))["proposal"]
    assert "not_tried" not in do("get_proposal", id=tried)
    assert {p.id: p.basis.milestones for p in people.proposals.waiting()}[tried] == {goal.id}


def test_another_brief_waits_for_a_person(services, work, do, approve, stored):
    services.projects.update(work.id, description="No libraries")
    before = stored()
    with pytest.raises(ToolError, match="This waits for a person's agreement"):
        do("set_brief", project="WK", brief="Tailwind only")
    first = do("set_brief", project="WK", brief="Any library", why="You said so")["proposal"]
    held = do("set_brief", project="WK", brief="Tailwind only", why="You said so")
    assert (held["waits_for"], held["replaces"]) == ("a person", [first])
    [change] = do("get_proposal", id=held["proposal"])["changes"]
    assert change["act"] == "brief"
    assert change["fields"] == [{"name": "description", "before": "No libraries", "after": "Tailwind only"}]
    assert stored() == before

    assert approve(held["proposal"]).state == State.APPLIED
    assert services.projects.get(work.id).description == "Tailwind only"
    # The PM made the change, a person stands for it.
    person = services.actors.get(1)
    last = services.projects.last_brief_change(work.id)
    assert (last.actor["id"], last.changes["agreed_by"]) == (do.agent.id, actor_ref(person))
    assert do("get_brief", project="WK")["updated_by"] == {"id": 1, "name": person.name, "kind": "person"}
    with acting(actor_ref(person)):
        services.projects.update(work.id, description="Mine")
    assert "agreed_by" not in services.projects.last_brief_change(work.id).changes
    services.projects.update(work.id, description="Tailwind only")
    with pytest.raises(ToolError, match="only people empty it"):
        do("set_brief", project="WK", brief=" \n", why="Again")
    with pytest.raises(ToolError, match="That is the Brief of now"):
        do("set_brief", project="WK", brief="Tailwind only", why="Again")


def test_a_brief_a_person_changed_meanwhile_is_not_written_over(services, work, do, approve):
    held = do("set_brief", project="WK", brief="By the PM", why="You said so")["proposal"]
    services.projects.update(work.id, description="By a person")
    decided = approve(held)
    assert (decided.state, "description of the project is no longer" in decided.reason) == (State.VOID, True)
    assert services.projects.get(work.id).description == "By a person"


def test_a_plan_that_waits_names_the_dates_that_overlap(add, do):
    old = add("Old", start_date=date(2026, 12, 10), due=date(2026, 12, 14))
    tasks = [
        {"ref": "a", "title": "A", "start_date": "2026-12-14", "due": "2026-12-15", "blocked_by": [old.id]},
        {"ref": "b", "title": "B", "start_date": "2026-12-16", "due": "2026-12-17", "blocked_by": ["a"]},
        {"ref": "m", **GOAL, "due": "2026-12-17", "blocked_by": ["b"]},
    ]
    held = do("create_plan", project="WK", tasks=tasks, why=WHY)
    assert held["conflicts"] == [
        {"task": "a", "starts": "2026-12-14", "blocker": old.id, "blocker_due": "2026-12-14"},
        {"task": "m", "starts": "2026-12-17", "blocker": "b", "blocker_due": "2026-12-17"},
    ]
    assert do("get_proposal", id=held["proposal"])["plan_outcome"]["conflicts"] == [
        {"of": {"new": 1}, "starts": "2026-12-14", "waits_for": {"task": old.id}, "blocker_due": "2026-12-14"},
        {"of": {"new": 3}, "starts": "2026-12-17", "waits_for": {"new": 2}, "blocker_due": "2026-12-17"},
    ]
    tasks[0]["start_date"], tasks[2]["due"] = "2026-12-15", "2026-12-18"
    better = do("create_plan", project="WK", tasks=tasks, why=WHY)
    assert ("conflicts" in better, better["replaces"]) == (False, [held["proposal"]])


def test_a_plan_that_waits_says_how_many_dates_that_overlap_are_left_out(do):
    follow = [
        {"ref": f"t{n}", "title": f"T{n}", "start_date": "2026-12-14", "due": "2026-12-15", "blocked_by": ["a"]}
        for n in range(22)
    ]
    tasks = [{"ref": "a", "title": "A", "due": "2026-12-14"}, *follow, {"ref": "m", **GOAL}]
    held = do("create_plan", project="WK", tasks=tasks, why=WHY)
    assert (len(held["conflicts"]), held["conflicts_left_out"]) == (20, 2)


def test_a_trashed_milestone_is_made_again(services, goal, do, approve):
    trash = do("trash_tasks", tasks=[{"id": goal.id, "version": 1}], why="To make it anew")
    assert approve(trash["proposal"]).state == State.APPLIED
    assert do("create_tasks", project="WK", tasks=[GOAL], why=WHY)["waits_for"] == "a person"


def test_a_proposer_that_is_no_longer_the_pm_voids_it(services, goal, do, approve):
    held = do("update_tasks", **move(goal))
    services.actors.set_disabled(do.agent.public_id, True)
    decided = approve(held["proposal"])
    assert (decided.state, decided.reason) == (State.VOID, "pm-bot is no longer the PM of this project")


def test_a_pause_keeps_it_waiting(services, work, goal, do, approve, people):
    held = do("update_tasks", **move(goal))
    services.projects.set_agents_paused(work.id, True)
    assert do("get_proposal", id=held["proposal"])["changes"]  # still read
    with pytest.raises(AgentsPausedError):
        approve(held["proposal"])
    assert people.proposals.get(held["proposal"]).state == State.WAITS_PERSON
    services.projects.set_agents_paused(work.id, False)
    assert approve(held["proposal"]).state == State.APPLIED


def test_an_unexpected_error_keeps_it_waiting(goal, do, approve, people, monkeypatch, stored):
    held = do("update_tasks", **move(goal))
    before = stored()
    monkeypatch.setattr("orylunex.assistant.executor.first_difference", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        approve(held["proposal"])
    assert (stored(), people.proposals.get(held["proposal"]).state) == (before, State.WAITS_PERSON)


def test_it_is_decided_once(goal, do, approve, people):
    held = do("update_tasks", **move(goal))
    approve(held["proposal"])
    with pytest.raises(AlreadyDecidedError):
        approve(held["proposal"])
    with pytest.raises(AlreadyDecidedError):
        people.proposals.send_back(held["proposal"], "No")


def test_sent_back_changes_nothing_and_the_next_one_continues_the_chain(goal, do, people, stored, approve):
    before = stored()
    first = do("update_tasks", **move(goal))["proposal"]
    people.proposals.send_back(first, "Too late: Monday at most")
    assert stored() == before
    [mine] = do("my_work")["proposals"]
    assert (mine["state"], mine["reason"]) == ("sent_back", "Too late: Monday at most")
    second = do("update_tasks", **move(goal, "2026-12-22"))["proposal"]
    assert [(p["proposal"], p["reason"]) for p in do("get_proposal", id=second)["earlier"]] == [
        (first, "Too late: Monday at most")
    ]
    approve(second)
    task = people.tasks.get(goal.id)
    third = do("update_tasks", **move(task, "2026-12-24"))["proposal"]
    assert "earlier" not in do("get_proposal", id=third)  # the chain ended when one was applied


# ---------------- several that wait ----------------


def test_the_same_act_again_takes_its_place_and_another_one_lives_beside_it(add, goal, do, people):
    other = add("Gamma", type="milestone", due=date(2026, 12, 28))
    first = do("update_tasks", **move(goal))["proposal"]
    beside = do("update_tasks", tasks=[{"id": goal.id, "version": 1, "title": "Beta 1"}], why=WHY)
    assert "replaces" not in beside and "replaces" not in do("update_tasks", **move(other, "2026-12-29"))
    again = do("update_tasks", **move(goal, "2026-12-22"))
    assert again["replaces"] == [first]
    assert people.proposals.get(first).state == State.REPLACED
    trash = do("trash_tasks", tasks=[{"id": goal.id, "version": 1}], why=WHY)
    assert trash["replaces"] == [beside["proposal"], again["proposal"]]  # each names the task it trashes


def test_a_plan_sent_again_takes_the_place_of_the_first(do, people):
    first = do("create_plan", project="WK", tasks=[{"ref": "m", **GOAL}], why=WHY)["proposal"]
    again = do("create_plan", project="WK", tasks=[{"ref": "m", **GOAL, "title": "Gamma"}], why=WHY)
    assert again["replaces"] == [first]
    assert [p.id for p in people.proposals.waiting()] == [again["proposal"]]


def test_other_milestones_wait_side_by_side(do, people):
    def make(title):
        return do("create_tasks", project="WK", tasks=[{**GOAL, "title": title}], why=WHY)

    first, second = make("Search"), make("Billing")
    assert "replaces" not in second
    people.proposals.send_back(first["proposal"], "No search")
    third = make("Pages")
    assert "earlier" not in do("get_proposal", id=third["proposal"])
    assert make("billing")["replaces"] == [second["proposal"]]


def test_another_milestone_with_a_task_of_the_same_title_waits_beside_it(do, people):
    def make(title):
        tasks = [{**GOAL, "title": title}, {"title": "Release notes"}]
        return do("create_tasks", project="WK", tasks=tasks, why=WHY)

    first, second = make("v1"), make("v2")
    assert "replaces" not in second
    assert make("V2")["replaces"] == [second["proposal"]]
    assert people.proposals.get(first["proposal"]).waits


def test_another_pm_takes_over_what_the_last_one_proposed(services, work, goal, do, connect):
    first = do("update_tasks", **move(goal))["proposal"]
    services.actors.set_access(do.agent.public_id, projects={})
    assert connect(name="next-pm")("update_tasks", **move(goal))["replaces"] == [first]


def test_a_project_holds_a_limited_number(add, do, monkeypatch):
    assert MAX_WAITING_PER_PROJECT == 50
    monkeypatch.setattr("orylunex.proposals.service.MAX_WAITING_PER_PROJECT", 1)
    one, two = (add(t, type="milestone", due=date(2026, 12, 21)) for t in "AB")
    do("update_tasks", **move(one))
    with pytest.raises(ToolError, match="proposals of this project wait already"):
        do("update_tasks", **move(two))
    assert do("update_tasks", **move(one, "2026-12-24"))["replaces"]


def test_a_call_too_large_is_refused(do, monkeypatch):
    monkeypatch.setattr("orylunex.proposals.service.MAX_CALL_BYTES", 1000)
    with pytest.raises(ToolError, match="propose it in parts"):
        do("create_tasks", project="WK", tasks=[{**GOAL, "description": "é" * 600}], why=WHY)


def test_the_call_of_an_old_one_is_forgotten_and_its_decision_kept(goal, do, people, approve, db, clock):
    old, waits = do("update_tasks", **move(goal))["proposal"], do("create_tasks", project="WK", tasks=[GOAL], why=WHY)
    approve(old)
    clock.now += timedelta(days=31)
    assert people.proposals.forget_calls() == 1
    kept = people.proposals.get(old)
    assert (kept.call, kept.basis, kept.why, kept.state) == (None, None, WHY, State.APPLIED)
    assert people.proposals.get(waits["proposal"]).call is not None


def test_long_changes_come_in_pages(do):
    tasks = [{**GOAL, "title": f"M{n}", "description": "x" * 20_000} for n in range(3)]
    held = do("create_tasks", project="WK", tasks=tasks, why=WHY)["proposal"]
    page = do("get_proposal", id=held)
    assert ([c["title"] for c in page["changes"]], page["next_offset"]) == (["M0"], 1)
    last = do("get_proposal", id=held, offset=2)
    assert ([c["title"] for c in last["changes"]], "next_offset" in last) == (["M2"], False)


# ---------------- the code of a task ----------------


@pytest.fixture
def coded(services, add, goal):
    """A task of the milestone, with a commit."""
    task = add("Code")
    services.dependencies.add(goal.id, task.id)
    services.work.reported(task, "abc123")
    return task


def test_a_closing_with_code_waits_for_its_merge(coded, do, people, approve):
    with pytest.raises(ToolError, match="This waits for the merge of its code"):
        do("update_tasks", tasks=close(coded)["tasks"])
    held = do("update_tasks", **close(coded))
    assert held["waits_for"] == "the merge"
    found = people.proposals.get(held["proposal"])
    assert (found.state, found.commit) == (State.WAITS_MERGE, "abc123")
    with pytest.raises(Exception, match="waits for the merge"):
        approve(held["proposal"])
    assert people.tasks.get(coded.id).is_open


def test_a_task_without_code_is_closed_at_once(services, add, do):
    task = add("Doc")
    services.work.reported(task, None)
    assert do("update_tasks", **close(task))["tasks"][0]["status"] == "done"


def test_nothing_is_closed_while_its_code_is_not_reported(services, coded, do):
    services.work.opened(coded.id)
    with pytest.raises(ToolError, match=f"The code of task {coded.id} is not reported yet"):
        do("update_tasks", **close(coded))
    assert services.tasks.complete(coded.id).done  # a person may, as always


def test_a_closing_with_code_changes_nothing_else(add, coded, do):
    other = add("Other")
    two = [*close(coded)["tasks"], *close(other)["tasks"]]
    with pytest.raises(ToolError, match="finish it in a call of its own"):
        do("update_tasks", tasks=two, why=WHY)
    with pytest.raises(ToolError, match="finish it in a call of its own"):
        do("update_tasks", tasks=[{**close(coded)["tasks"][0], "priority": "high"}], why=WHY)


def test_a_pending_task_with_code_is_finished_in_one_call(services, coded, do):
    pending = services.tasks.update(coded.id, status="pending", resume_on=date(2026, 12, 20))
    assert do("update_tasks", **close(pending))["waits_for"] == "the merge"


def test_the_outcome_of_a_finished_milestone_is_a_person_s(services, goal, do):
    project = services.projects.get(goal.project_id)
    items = [
        {"id": s.id, "name": s.name, "color": s.color, "category": s.category}
        for s in services.projects.statuses(project.id)
    ]
    items.append({"name": "Dropped", "color": "red", "category": "done"})
    services.projects.set_statuses(project.id, project.version, items)
    done, dropped = services.tasks.complete(goal.id), services.projects.statuses(project.id)[-1]
    change = [{"id": goal.id, "version": done.version, "status_id": dropped.id}]
    assert do("update_tasks", tasks=change, why=WHY)["waits_for"] == "a person"


def test_what_is_agreed_while_a_task_is_merged_waits_on(services, add, coded, goal, do, people, approve, clock):
    closing = do("update_tasks", **close(coded))["proposal"]
    both = [{"id": coded.id, "version": coded.version, "priority": "high"}, move(goal)["tasks"][0]]
    held = do("update_tasks", tasks=both, why=WHY)["proposal"]
    assert people.proposals.begin_merge(closing) is not None
    with pytest.raises(MergingError):
        approve(held)
    assert people.proposals.get(held).waits and people.proposals.show(held)[1].problem
    clock.now += timedelta(minutes=2)
    assert approve(held).state == State.APPLIED


def test_code_without_one_open_milestone_has_nowhere_to_go(services, add, coded, goal, do):
    second = add("Gamma", type="milestone", due=date(2026, 12, 28))
    services.dependencies.add(second.id, coded.id)
    with pytest.raises(ToolError, match="has nowhere to go"):
        do("update_tasks", **close(coded))
    for milestone in (second, goal):
        services.dependencies.remove(milestone.id, coded.id)
    with pytest.raises(ToolError, match="has nowhere to go"):
        do("update_tasks", **close(coded))


def test_a_later_commit_voids_the_closing(services, coded, do, people):
    held = do("update_tasks", **close(coded))["proposal"]
    services.work.reported(coded, "abc123")
    assert people.proposals.get(held).waits
    services.work.reported(coded, "def456")
    found = people.proposals.get(held)
    assert (found.state, found.reason) == (State.VOID, f"The code of task {coded.id} changed")


def test_a_task_given_back_is_no_longer_to_be_closed(services, coded, mate, do, people):
    held = do("update_tasks", **close(coded))["proposal"]
    services.tasks.update(coded.id, assignee_id=do.agent.id)
    assert people.proposals.get(held).waits
    services.tasks.update(coded.id, assignee_id=mate)
    services.tasks.update(coded.id, assignee_id=None)
    found = people.proposals.get(held)
    assert (found.state, found.reason) == (State.VOID, f"Task {coded.id} was given to ann.wk")


def test_a_closing_and_a_move_of_its_milestone_wait_side_by_side(coded, goal, do, people):
    do("update_tasks", **move(goal))
    assert "replaces" not in do("update_tasks", **close(coded))
    assert len(people.proposals.waiting(task_id=coded.id)) == 1
    assert len(people.proposals.waiting()) == 2


# ---------------- texts ----------------


def test_the_agreed_text_is_shown_beside_the_one_of_now(services, coded, do):
    """What a person wrote last, kept while agents change it; a person's new text is the agreed one again."""
    services.tasks.update(coded.id, description="Asked for")

    def write(text):
        task = services.tasks.get(coded.id)
        do("update_tasks", tasks=[{"id": coded.id, "version": task.version, "description": text}])

    write("Easier")
    write("Easier still")
    held = do("update_tasks", **close(services.tasks.get(coded.id)))["proposal"]
    assert do("get_proposal", id=held)["texts"] == [{"task": coded.id, "agreed": "Asked for", "now": "Easier still"}]
    services.tasks.update(coded.id, description="Asked for anew")
    write("Easy")
    assert services.work.of(coded.id).agreed_text == "Asked for anew"
    services.tasks.complete(coded.id)
    assert services.work.of(coded.id).agreed_text is None


def test_ticking_a_box_makes_nobody_the_author(services, wrote, do):
    task = wrote("Doc", description="- [ ] One", assignee_id=do.agent.id)
    do("update_tasks", tasks=[{"id": task.id, "version": 1, "description": "- [x] One"}])
    assert services.task_queries.text_writers([task.id]) == {task.id: (False, False)}
    do("update_tasks", tasks=[{"id": task.id, "version": 2, "description": "- [x] Two"}])
    services.tasks.update(task.id, description="- [x] Three")
    assert services.task_queries.text_writers([task.id]) == {task.id: (False, True)}


def test_the_brief_names_tasks_of_its_project_only(services, work, wrote, do):
    prd, drafted = wrote("Spec"), None
    drafted = do("create_tasks", project="WK", tasks=[{"title": "Design"}])["tasks"][0]["id"]
    services.tasks.complete(prd.id)
    other = services.projects.add("Other", code="OT")
    outside, home = services.tasks.add("Secret", project_id=other.id), services.tasks.add("Mine")
    text = f"See #{prd.id}, #{drafted}, #{outside.id}, #{home.id} and #9999"
    services.projects.update(work.id, description=text)
    assert do("get_brief", project="WK")["named"] == [
        {"id": prd.id, "title": "Spec", "finished": True, "only_people_wrote": True},
        {"id": drafted, "title": "Design", "finished": False, "only_people_wrote": False},
    ]


# ---------------- what a teammate writes ----------------


@pytest.fixture
def teammate(do, join):
    return join(do, "ann")


def test_a_teammate_writes_the_status_the_assignee_and_a_text_of_its_own(services, add, do, teammate):
    made = do("create_tasks", project="WK", tasks=[{"title": "Build", "assignee_id": teammate.agent.id}])
    task = made["tasks"][0]["id"]

    def change(**fields):
        return teammate("update_tasks", tasks=[{"id": task, "version": services.tasks.get(task).version, **fields}])

    change(status="in_progress")
    change(description="What I found")
    teammate("add_comment", id=task, body="Done")
    change(assignee_id=do.agent.id)
    with pytest.raises(ToolError, match=f"A teammate finishes no task: assign task {task} to the PM"):
        change(status="done")
    with pytest.raises(ToolError, match=rf"in a comment on task {task} to say what should change \(title, due\)"):
        change(title="Other", due="2026-12-18", status="open")
    services.tasks.update(task, description="As I want it")
    with pytest.raises(ToolError, match=r"what should change \(description\)"):
        change(description="As I like it")
    services.tasks.complete(task)
    with pytest.raises(ToolError, match=f"Task {task} is finished"):
        teammate("add_comment", id=task, body="Late")


def test_a_teammate_is_offered_what_it_may_write(add, teammate):
    tools = teammate.gateway.session(teammate.credentials_on(add("Build").id)).tools()
    assert {t.name for t in tools if t.writes} == {"update_tasks", "add_comment", "attach_text", "ask_human"}
    assert "get_proposal" not in {t.name for t in tools}


def test_a_tool_that_does_not_say_what_it_changes_is_refused(do, services, monkeypatch, stored):
    """The gate judges what the writes note: one that notes nothing would pass it unseen."""
    monkeypatch.setattr("orylunex.assistant.access.effects.Effects.made", lambda *_: None)
    before = stored()
    with pytest.raises(ToolError, match="Something went wrong"):
        do("create_tasks", project="WK", tasks=[{"title": "T"}])
    assert stored() == before


def test_a_proposal_is_plain_json(goal, do, people):
    """What is kept of a call reads back as it was compared."""
    held = do("update_tasks", tasks=[{"id": goal.id, "version": 1, "title": "B", "tags": ["x"]}], why=WHY)["proposal"]
    kept = people.proposals.get(held)
    assert kept.basis.to_json() == json.loads(json.dumps(kept.basis.to_json()))
    assert kept.call == {"tasks": [{"id": goal.id, "version": 1, "title": "B", "tags": ["x"]}]}
