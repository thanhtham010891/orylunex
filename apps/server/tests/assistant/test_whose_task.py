"""Whose a task is decides what an agent may do with it: one test at least for each row of the rule, and for each way
around it. `add` makes a task of agents, `wrote` one of a person."""

import json
from datetime import date

import pytest

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.core.acting import acting
from orylunex.proposals.models import State
from orylunex.tasks.models import TaskType

SECRET = "Zebra"
DUE = date(2026, 12, 18)


@pytest.fixture
def me(services):
    """The admin, as the web UI records what it does."""
    return services.actors.get(1)


@pytest.fixture
def call(services, me, do):
    """A person calls the PM on a task."""

    def make(task, text="look"):
        with acting(actor_ref(me)):
            return services.comments.add(task.id, f"@{do.agent.id} {text}")

    return make


@pytest.fixture
def ready(do):
    return lambda: json.loads(do.gateway.session(do.credentials).ask("ready", {"project": "WK"}))


@pytest.fixture
def mate(add, agent):
    """Calls a tool as the teammate at work on a task of its own, whatever task the call names."""
    own = add("Of dev-bot", assignee_id=agent.agent.id)
    session = agent.gateway.session(agent.credentials_on(own.id))
    return lambda tool, **given: json.loads(session.call(tool, given))


def change(task, services, **fields):
    return {"tasks": [{"id": task.id, "version": services.tasks.get(task.id).version, **fields}]}


def writes(task, services, mine):
    """Every way the PM has to change a task."""
    version = services.tasks.get(task.id).version
    return {
        "title": ("update_tasks", change(task, services, title="Mine")),
        "status": ("update_tasks", change(task, services, status="done")),
        "trash": ("trash_tasks", {"tasks": [{"id": task.id, "version": version}]}),
        "ask": ("ask_human", {"id": task.id, "question": "Why?"}),
        "take": ("claim_task", {"id": task.id, "version": version}),
        "give": ("update_tasks", change(task, services, assignee_id=mine.assignee_id)),
        "comment": ("add_comment", {"id": task.id, "body": "Hi"}),
        "attach": ("attach_text", {"id": task.id, "filename": "a.txt", "content": "x"}),
        "wait": ("link_tasks", {"add": [{"task": task.id, "blocked_by": mine.id}]}),
        "blocks": ("create_tasks", {"project": "WK", "tasks": [{"title": "New", "blocks": [task.id]}]}),
    }


def allowed(call_tool, tried, stored):
    """Which of the changes are taken; a refused one leaves nothing behind."""
    taken = set()
    for name, (tool, given) in tried().items():
        before = stored()
        try:
            call_tool(tool, **given)
            taken.add(name)
        except ToolError:
            assert stored() == before, name
    return taken


# ---------------- assigned to nobody, made by a person ----------------


@pytest.fixture
def hidden(db, services, wrote, add, do):
    """A person's task nobody has, tied to everything an agent reads: it blocks the PM's task and waits for it, is
    mentioned, has a file and a question, is late and starts too early, and is in the baseline."""
    services.tasks.delete(wrote("First").id)
    with db.transaction() as conn:  # no id of a task is also one of something else
        conn.execute("UPDATE sqlite_sequence SET seq = 5000 WHERE name = 'tasks'")
    mine = add("Mine", assignee_id=do.agent.id, start_date=date(2026, 12, 14), due=date(2026, 12, 15))
    zebra = wrote(
        f"{SECRET} one",
        description=f"After #{mine.id}",
        start_date=date(2026, 12, 15),
        due=date(2026, 12, 16),
        tags=["zebratag"],
    )
    late = wrote(f"{SECRET} late", due=date(2026, 12, 1))
    other = add("Other", assignee_id=do.agent.id, start_date=date(2026, 12, 16), due=date(2026, 12, 17))
    services.dependencies.add(zebra.id, mine.id)
    services.dependencies.add(other.id, zebra.id)
    file = services.attachments.add(zebra.id, "zebra.txt", b"stripes")
    services.questions.ask(zebra.id, f"{SECRET}?")
    services.timeline.save_baseline(mine.project_id)
    services.tasks.delete(wrote(f"{SECRET} gone").id)
    return mine, zebra, other, late, file


def test_no_reading_names_a_task_a_person_gave_to_nobody(services, hidden, do, mate):
    mine, zebra, other, late, file = hidden
    reads = [
        ("overview", {}),
        ("get_brief", {"project": "WK"}),
        ("find_tasks", {"status": "all"}),
        ("find_tasks", {"assignee": "none", "status": "all"}),
        ("find_tasks", {"text": SECRET}),
        ("find_tasks", {"tag": "zebratag"}),
        ("find_tasks", {"overdue": True}),
        ("get_task", {"id": mine.id}),
        ("get_task", {"id": other.id}),
        ("get_plan", {"project": "WK"}),
        ("project_health", {"project": "WK"}),
        ("team_status", {"project": "WK"}),
        ("recent_activity", {"hours": 24}),
        ("my_work", {}),
        ("has_work", {}),
    ]
    for tool, given in reads:
        text = json.dumps(do(tool, **given))
        assert SECRET not in text, (tool, text)
        assert f'"id": {zebra.id},' not in text and f'"id": {late.id},' not in text, (tool, text)
    assert SECRET not in json.dumps([mate("find_tasks", status="all"), mate("get_plan", project="WK")])
    for caller in (do, mate):
        for task in (zebra, late):
            with pytest.raises(ToolError, match=f"^Task {task.id} not found$"):
                caller("get_task", id=task.id)
        with pytest.raises(ToolError, match=f"^Task {zebra.id} not found$"):
            caller("read_attachment", task=zebra.id, attachment=file.id)
        with pytest.raises(ToolError, match=f"^Attachment {file.id} not found$"):
            caller("read_attachment", task=mine.id, attachment=file.id)


def test_what_is_not_shown_is_counted(services, hidden, do):
    mine, _, other, _, _ = hidden
    (project,) = do("overview")["projects"]
    assert (project["tasks"], project["unfinished"], project["not_shown"]) == (2, 2, 2)  # not the one in the trash
    seen = do("get_task", id=mine.id)
    assert (seen["blocks_outside"], seen["mentioned_in_outside"]) == (1, 1)
    assert "blocks" not in seen
    waiting = do("get_task", id=other.id)
    assert (waiting["blocked"], waiting["blocked_by_outside"]) == (True, 1)
    assert waiting["history"][0]["changes"]["task"] == {"outside": True}
    health = do("project_health", project="WK")
    assert (health["total"], health["blocked"], health["blocked_by_outside"]) == (2, 1, 1)
    assert "overdue" not in health or health["overdue"] == 0


def test_a_plan_counts_with_what_it_does_not_name(hidden, do):
    """The dates are those of the whole project: only the names are left out."""
    _, zebra, other, _, _ = hidden
    plan = do("get_plan", project="WK")
    assert zebra.id not in plan["critical_path"]["task_ids"]
    assert plan["critical_path"]["working_days"] >= 5
    assert plan["conflicts_with_outside"] == 2
    row = next(t for t in plan["tasks"] if t["id"] == other.id)
    assert "blocked_by" not in row or zebra.id not in row["blocked_by"]
    trial = do(
        "create_plan",
        project="WK",
        tasks=[{"ref": "a", "title": "A", "start_date": "2026-12-16", "due": "2026-12-17", "blocked_by": [other.id]}],
        dry_run=True,
    )
    assert zebra.id not in trial["critical_path"]["tasks"]


def test_a_hidden_task_fails_in_every_call_as_one_that_never_was(services, hidden, do, stored):
    mine, zebra, *_ = hidden
    never = 9_999
    before = stored()
    for name, (tool, given) in writes(zebra, services, mine).items():
        said = []
        for number in (zebra.id, never):
            as_json = json.dumps(given).replace(f'"id": {zebra.id}', f'"id": {number}')
            as_json = as_json.replace(f'"task": {zebra.id}', f'"task": {number}').replace(
                f"[{zebra.id}]", f"[{number}]"
            )
            with pytest.raises(ToolError) as refused:
                do(tool, **json.loads(as_json))
            said.append(str(refused.value).replace(str(number), "N"))
        assert said[0] == said[1] and "Task N not found" in said[0], name
    assert stored() == before


def test_a_refusal_does_not_name_a_hidden_blocker(hidden, services, do):
    mine, zebra, other, _, _ = hidden
    with pytest.raises(ToolError) as refused:
        do("update_tasks", **change(other, services, status="done"))
    assert "a task you cannot see blocks it" in str(refused.value)
    assert f"#{zebra.id}" not in str(refused.value)
    with pytest.raises(ToolError) as refused:
        do("link_tasks", add=[{"task": mine.id, "blocked_by": other.id}])
    assert "a cycle through a task you cannot see" in str(refused.value)


def test_a_finished_task_of_a_person_can_be_read(services, wrote, do):
    """What was decided before stays known."""
    task = wrote("Decision")
    services.tasks.complete(task.id)
    assert do("get_task", id=task.id)["title"] == "Decision"
    with pytest.raises(ToolError, match=f"Task {task.id} is a person's: read it only"):
        do("update_tasks", **change(task, services, status="open"))


def test_called_on_it_the_pm_takes_it_before_it_works(services, wrote, add, do, call, stored):
    mine, task = add("Mine", assignee_id=do.agent.id), wrote("Idea", description="By me")
    call(task)
    assert do("get_task", id=task.id)["description"] == "By me"
    assert do("my_work")["mentioned_you"][0]["task"]["id"] == task.id
    tried = {k: v for k, v in writes(task, services, mine).items() if k not in ("take", "give")}
    assert allowed(do, lambda: tried, stored) == {"comment", "attach", "wait", "blocks"}
    with pytest.raises(ToolError, match=f"Task {task.id} is a person's, and nobody has it: first take it"):
        do("update_tasks", **change(task, services, title="Mine"))
    taken = do("claim_task", id=task.id, version=1)["task"]
    assert (taken["assignee"]["id"], taken["status"]) == (do.agent.id, "in_progress")
    do("update_tasks", **change(task, services, title="Mine"))


def test_called_on_it_the_pm_gives_it_to_a_teammate(services, wrote, do, agent, call):
    task = wrote("Idea")
    call(task)
    do("update_tasks", **change(task, services, assignee_id=agent.agent.id, priority="high"))
    assert services.tasks.get(task.id).assignee_id == agent.agent.id
    agent("add_comment", id=task.id, body="On it")


def test_a_call_shows_a_task_to_the_pm_only(wrote, mate, call):
    task = wrote("Idea")
    call(task)
    with pytest.raises(ToolError, match="not found"):
        mate("get_task", id=task.id)


# ---------------- assigned to a person ----------------


def test_a_task_a_person_has_is_read_only(services, wrote, add, do, stored):
    mine, task = add("Mine", assignee_id=do.agent.id), wrote("Theirs", assignee_id=1)
    assert do("get_task", id=task.id)["assignee"]["name"] == "Me"
    assert allowed(do, lambda: writes(task, services, mine), stored) == set()
    with pytest.raises(ToolError, match=f"Task {task.id} is a person's: read it only"):
        do("add_comment", id=task.id, body="Hi")


def test_it_is_a_person_s_whoever_made_it(services, add, do, stored):
    mine, task = add("Mine", assignee_id=do.agent.id), add("Made by agents", assignee_id=1)
    assert allowed(do, lambda: writes(task, services, mine), stored) == set()


def test_called_there_the_pm_talks_and_its_own_work_is_waited_for(services, wrote, add, do, call, stored):
    mine, task = add("Mine", assignee_id=do.agent.id), wrote("Theirs", assignee_id=1)
    call(task)
    assert allowed(do, lambda: writes(task, services, mine), stored) == {"comment", "attach", "wait", "blocks"}
    assert [t["title"] for t in do("get_task", id=task.id)["blocked_by"]] == ["Mine", "New"]
    with pytest.raises(ToolError, match="comment on it or attach files, nothing else"):
        do("update_tasks", **change(task, services, title="Mine"))
    do("link_tasks", remove=[{"task": task.id, "blocked_by": mine.id}])


def test_a_person_s_task_never_waits_for_another_person_s(services, wrote, do, call):
    first, second = wrote("First", assignee_id=1), wrote("Second", assignee_id=1)
    call(first)
    with pytest.raises(ToolError, match=f"Task {first.id} is a person's: it waits for a task of yours only"):
        do("link_tasks", add=[{"task": first.id, "blocked_by": second.id}])
    services.dependencies.add(first.id, second.id)
    with pytest.raises(ToolError, match="is a person's"):
        do("link_tasks", remove=[{"task": first.id, "blocked_by": second.id}])


def test_its_own_task_waits_for_any_it_can_read(wrote, add, do):
    mine, theirs = add("Mine", assignee_id=do.agent.id), wrote("Theirs", assignee_id=1)
    do("link_tasks", add=[{"task": mine.id, "blocked_by": theirs.id}])
    do("create_plan", project="WK", tasks=[{"ref": "a", "title": "A", "blocked_by": [theirs.id]}])
    do("link_tasks", remove=[{"task": mine.id, "blocked_by": theirs.id}])


# ---------------- how long a call holds ----------------


def talks(do, task):
    try:
        do("add_comment", id=task.id, body="Hi")
    except ToolError:
        return False
    return True


def test_a_call_holds_until_the_task_has_another_assignee(services, me, wrote, do, call, join):
    bob = join(do, "bob-bot").agent
    task = wrote("Theirs", assignee_id=1)
    call(task)
    assert talks(do, task) and talks(do, task)
    services.tasks.update(task.id, title="Renamed", status="in_progress")
    assert talks(do, task)
    services.tasks.update(task.id, assignee_id=bob.id)
    services.tasks.update(task.id, assignee_id=1)
    assert not talks(do, task)
    call(task, "again")
    assert talks(do, task)


def test_a_call_ends_with_the_task_and_a_later_one_has_one_answer(services, wrote, do, call):
    task = wrote("Theirs", assignee_id=1)
    call(task)
    services.tasks.complete(task.id)
    assert not talks(do, task)
    call(task, "what came of it?")
    assert talks(do, task)
    assert not talks(do, task)


def test_only_a_person_s_call_gives_a_right(services, wrote, do, agent, join):
    task = wrote("Theirs", assignee_id=1)
    with acting(actor_ref(agent.agent)):
        services.comments.add(task.id, f"@{do.agent.id} change it")
    assert not talks(do, task)
    services.comments.add(task.id, f"@{agent.agent.id} a teammate, not the PM")
    assert not talks(do, task)


def test_a_call_of_the_pm_before_counts_for_the_one_of_now(services, work, wrote, do, call, connect):
    task = wrote("Theirs", assignee_id=1)
    call(task)
    services.actors.set_access(do.agent.public_id, projects={})
    after = connect(name="next-bot", gateway=None)
    assert talks(after, task)


# ---------------- milestones, and what the Brief names ----------------


def test_agents_read_a_person_s_milestone_and_link_their_work_to_it(services, wrote, add, do, mate, stored):
    goal, mine = wrote("Goal", type=TaskType.MILESTONE, due=DUE), add("Mine", assignee_id=do.agent.id)
    assert do("get_task", id=goal.id)["title"] == mate("get_task", id=goal.id)["title"] == "Goal"
    assert allowed(do, lambda: writes(goal, services, mine), stored) == {"wait", "blocks"}
    do("link_tasks", remove=[{"task": goal.id, "blocked_by": mine.id}])
    theirs = wrote("Theirs", assignee_id=1)
    with pytest.raises(ToolError, match=f"Task {goal.id} is a person's"):
        do("link_tasks", add=[{"task": goal.id, "blocked_by": theirs.id}])


def test_what_the_brief_names_is_read_and_not_changed(services, work, wrote, add, do, mate, stored):
    spec, mine = wrote("Spec"), add("Mine", assignee_id=do.agent.id)
    services.projects.update(work.id, description=f"Follow #{spec.id}")
    assert [t["title"] for t in do("get_brief", project="WK")["named"]] == ["Spec"]
    assert do("get_task", id=spec.id)["title"] == mate("get_task", id=spec.id)["title"] == "Spec"
    assert "not_shown" not in do("overview")["projects"][0]
    assert allowed(do, lambda: writes(spec, services, mine), stored) == set()


def test_the_brief_of_another_project_shows_nothing(services, work, wrote, connect):
    """Each project says what is read in it."""
    other = services.projects.add("Other", code="OT")
    task = wrote("Idea")
    services.projects.update(other.id, description=f"See #{task.id}")
    with pytest.raises(ToolError, match="not found"):
        connect(projects=[work.id, other.id])("get_task", id=task.id)


# ---------------- tasks that agents made, or had ----------------


def test_what_an_agent_makes_is_an_agent_s(services, do, agent):
    made = do("create_plan", project="WK", tasks=[{"ref": "a", "title": "A"}])["tasks"][0]
    assert services.tasks.get(made["id"]).assignee_id == do.agent.id
    made = do("create_tasks", project="WK", tasks=[{"title": "B", "assignee_id": agent.agent.id}])["tasks"][0]
    assert services.tasks.get(made["id"]).assignee_id == agent.agent.id


def test_an_agent_s_task_left_to_nobody_stays_the_pm_s_to_give(services, wrote, do, agent):
    """Made by a person and last had by an agent: left when that one went, or taken from it by a person."""
    task = wrote("Given", assignee_id=agent.agent.id)
    services.tasks.update(task.id, assignee_id=None)
    assert do("find_tasks", assignee="none")["total"] == 1
    assert do("claim_task", id=task.id, version=2)["task"]["assignee"]["id"] == do.agent.id


def test_a_person_who_had_it_last_puts_it_aside(services, wrote, do, agent):
    task = wrote("Given", assignee_id=agent.agent.id)
    services.tasks.update(task.id, assignee_id=1)
    services.tasks.update(task.id, assignee_id=None)
    with pytest.raises(ToolError, match="not found"):
        do("get_task", id=task.id)


def test_a_run_of_a_schedule_is_hidden_until_it_is_given(services, work, add, do, call):
    rule = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}
    schedule = services.schedules.add("Weekly", rule, project_id=work.id)
    (run,) = services.schedule_queries.runs(schedule.id)
    with pytest.raises(ToolError, match="not found"):
        do("get_task", id=run.id)
    call(run)
    do("add_comment", id=run.id, body="Done so")
    with pytest.raises(ToolError, match="Runs of a schedule cannot have dependencies"):
        do("create_tasks", project="WK", tasks=[{"title": "New", "blocks": [run.id]}])
    services.tasks.update(run.id, assignee_id=do.agent.id)
    do("update_tasks", **change(run, services, status="done"))


# ---------------- a teammate whose task is taken ----------------


def test_a_task_taken_during_a_session_has_one_last_word(services, add, agent, stored):
    task = add("Build", assignee_id=agent.agent.id)
    agent("add_comment", id=task.id, body="Begun")
    services.tasks.update(task.id, assignee_id=1)
    for tool, given in (
        ("update_tasks", change(task, services, status="in_progress")),
        ("ask_human", {"id": task.id, "question": "Why?"}),
        ("attach_text", {"id": task.id, "filename": "a.txt", "content": "x"}),
    ):
        with pytest.raises(ToolError, match=f"Task {task.id} is no longer yours: say in one comment"):
            agent(tool, **given)
    agent("add_comment", id=task.id, body="Half is there")
    before = stored()
    with pytest.raises(ToolError, match="is no longer yours"):
        agent("add_comment", id=task.id, body="And more")
    assert stored() == before


def test_the_last_word_is_taken_also_where_nobody_has_the_task_any_more(services, wrote, agent):
    task = wrote("Theirs", assignee_id=agent.agent.id)
    session = agent.gateway.session(agent.credentials_on(task.id))
    services.tasks.update(task.id, assignee_id=1)
    services.tasks.update(task.id, assignee_id=None)
    session.call("add_comment", {"id": task.id, "body": "Half is there"})
    with pytest.raises(ToolError, match="is no longer yours"):
        session.call("add_comment", {"id": task.id, "body": "And more"})


def test_a_question_of_the_team_goes_to_the_people_with_the_task(services, add, do, agent):
    """The PM only reads what a person has, so it is not the one to answer there."""
    task = add("Build", assignee_id=agent.agent.id)
    agent("ask_human", id=task.id, question="Which color?")
    (asked,) = do("my_work")["questions_for_you"]
    assert services.questions.count_waiting() == 0
    services.tasks.update(task.id, assignee_id=1)
    assert services.questions.count_waiting() == 1
    assert "questions_for_you" not in do("my_work")
    for given in ({"answer": "Blue"}, {"pass_to_owner": True}):
        with pytest.raises(ToolError, match="now waits for a person: leave it"):
            do("answer_question", question_id=asked["question_id"], **given)


def test_a_closing_that_waits_ends_when_a_person_takes_the_task(services, add, do):
    task, goal = add("Build", assignee_id=do.agent.id), add("Goal", type=TaskType.MILESTONE, due=DUE)
    services.dependencies.add(goal.id, task.id)
    services.work.opened(task.id)
    services.work.reported(task, "a" * 40)
    held = do("update_tasks", **change(task, services, status="done"), why="It is there")["proposal"]
    assert services.proposals.get(held).state == State.WAITS_MERGE
    services.tasks.update(task.id, assignee_id=1)
    ended = services.proposals.get(held)
    assert (ended.state, ended.reason) == (State.VOID, f"Task {task.id} was given to Me")


def test_what_waits_to_change_a_milestone_ends_when_a_person_takes_it(services, add, do):
    goal, mine = add("Goal", type=TaskType.MILESTONE, due=DUE), add("Mine", assignee_id=do.agent.id)
    held = do("update_tasks", **change(goal, services, due="2026-12-23"), why="Later")["proposal"]
    plan = {"ref": "m", "title": "Next", "type": "milestone", "due": "2026-12-30", "blocked_by": [mine.id]}
    other = do("create_plan", project="WK", tasks=[plan], why="The Brief asks")["proposal"]
    services.tasks.update(goal.id, assignee_id=1)
    ended = services.proposals.get(held)
    assert (ended.state, ended.reason) == (State.VOID, f"Task {goal.id} was given to Me")
    assert services.proposals.get(other).state == State.WAITS_PERSON


def test_a_waiting_proposal_names_no_task_a_person_put_aside(services, wrote, add, do):
    goal = add("Goal", type=TaskType.MILESTONE, due=DUE)
    held = do("update_tasks", **change(goal, services, status="done"), why="All there", not_tried="")["proposal"]
    aside = wrote(f"{SECRET} one")
    services.dependencies.add(goal.id, aside.id)
    ended = services.proposals.get(held)
    assert ended.state == State.VOID
    assert ended.reason.startswith(f"Milestone {goal.id} got more work since: a task nobody has")
    assert str(aside.id) not in json.dumps(do("my_work")["proposals"][0]["reason"]).replace(f"Milestone {goal.id}", "")


# ---------------- planning again ----------------


def dated(add, title, day, **fields):
    return add(title, start_date=date(2026, 12, day), due=date(2026, 12, day), **fields)


def test_planning_again_leaves_the_tasks_of_people(services, wrote, add, do):
    first, mine = dated(add, "First", 14, assignee_id=do.agent.id), dated(add, "Mine", 15, assignee_id=do.agent.id)
    theirs, behind = dated(wrote, "Theirs", 15, assignee_id=1), dated(add, "Behind", 16, assignee_id=do.agent.id)
    aside = dated(wrote, f"{SECRET} one", 15)
    for task, blocker in ((mine, first), (theirs, first), (behind, theirs), (aside, first)):
        services.dependencies.add(task.id, blocker.id)
    moved = {"task": first.id, "old_date": "2026-12-14", "new_date": "2026-12-15"}
    trial = do("shift_followers", **moved, dry_run=True)
    assert [t["title"] for t in trial["tasks"]] == ["Mine"]
    assert (trial["stay"], trial["stay_outside"]) == ([{"id": theirs.id, "title": "Theirs"}], 1)
    seen = [{"id": t["id"], "version": t["version"]} for t in trial["tasks"]]
    do("shift_followers", **moved, tasks=seen, plan=trial["plan"])
    assert services.tasks.get(mine.id).due == date(2026, 12, 16)
    for task in (theirs, behind, aside):
        assert services.tasks.get(task.id).due == task.due


def test_what_stays_may_change_between_the_trial_and_the_move(services, wrote, add, do):
    first, mine, theirs = dated(add, "First", 14), dated(add, "Mine", 15), dated(wrote, "Theirs", 15, assignee_id=1)
    for task in (mine, theirs):
        services.dependencies.add(task.id, first.id)
    moved = {"task": first.id, "old_date": "2026-12-14", "new_date": "2026-12-15"}
    trial = do("shift_followers", **moved, dry_run=True)
    services.tasks.update(theirs.id, title="Theirs, renamed")
    seen = [{"id": t["id"], "version": t["version"]} for t in trial["tasks"]]
    assert do("shift_followers", **moved, tasks=seen, plan=trial["plan"])["saved"] is True


def test_what_waits_through_another_way_moves_all_the_same(services, wrote, add, do):
    first, theirs = dated(add, "First", 14), dated(wrote, "Theirs", 15, assignee_id=1)
    both = dated(add, "Both", 16)
    for task, blocker in ((theirs, first), (both, theirs), (both, first)):
        services.dependencies.add(task.id, blocker.id)
    trial = do("shift_followers", task=first.id, old_date="2026-12-14", new_date="2026-12-15", dry_run=True)
    assert ([t["title"] for t in trial["tasks"]], [t["title"] for t in trial["stay"]]) == (["Both"], ["Theirs"])


def test_a_person_s_task_elsewhere_stops_no_plan(services, add, do):
    other = services.projects.add("Other", code="OT")
    first, mine = dated(add, "First", 14), dated(add, "Mine", 15)
    far = services.tasks.add("Far", project_id=other.id, due=date(2026, 12, 15), assignee_id=1)
    for task in (mine, far):
        services.dependencies.add(task.id, first.id)
    trial = do("shift_followers", task=first.id, old_date="2026-12-14", new_date="2026-12-15", dry_run=True)
    assert ([t["title"] for t in trial["tasks"]], trial["stay"], trial["stay_outside"]) == (["Mine"], [], 1)


# ---------------- what wakes the PM ----------------


def test_what_a_person_keeps_for_later_starts_nobody(services, me, wrote, do, ready, call):
    do("my_work")
    before = ready()["pm"]
    with acting(actor_ref(me)):
        task = wrote(f"{SECRET} one")
        services.tasks.update(task.id, title=f"{SECRET} two")
        services.comments.add(task.id, "To myself")
        services.tasks.complete(task.id)
        services.tasks.reopen(task.id)
        services.tasks.delete(wrote(f"{SECRET} gone").id)
    assert ready()["pm"] == before
    assert do("has_work") == {"work": False}
    called = call(task)
    now = ready()["pm"]
    assert (now["turn"], now["activity"], now["held"]) == (called.id, called.id, before["held"])
    assert do("has_work")["new"] == ["mentioned"]


def test_what_was_on_a_task_put_aside_later_starts_nobody(services, wrote, do, agent, ready):
    """A question of the team and an answer to the PM, on tasks a person took and then gave to nobody."""
    theirs, mine = wrote("Theirs", assignee_id=agent.agent.id), wrote("Mine", assignee_id=do.agent.id)
    agent("ask_human", id=theirs.id, question="Which color?")
    do("ask_human", id=mine.id, question="Until when?")
    (asked,) = services.questions.waiting_of_task(mine.id)
    for task in (theirs, mine):
        services.tasks.update(task.id, assignee_id=1)
        services.tasks.update(task.id, assignee_id=None)
    services.questions.answer(asked.id, "Friday")
    assert (ready()["pm"]["turn"], ready()["pm"]["held"]) == (0, 0)


def test_a_document_of_the_brief_wakes_the_pm(services, work, wrote, do, ready):
    spec = wrote("Spec")
    services.projects.update(work.id, description=f"Follow #{spec.id}")
    do("my_work")
    before = ready()["pm"]["activity"]
    services.tasks.update(spec.id, description="Now with a login")
    assert ready()["pm"]["activity"] > before
    assert do("has_work")["new"] == ["project"]


def test_the_brief_of_another_project_wakes_nobody(services, work, wrote, connect):
    other = services.projects.add("Other", code="OT")
    task = wrote("Idea")
    services.projects.update(other.id, description=f"See #{task.id}")
    both = connect(projects=[work.id, other.id])
    both("my_work")
    session = both.gateway.session(both.credentials)
    before = json.loads(session.ask("ready", {"project": "WK"}))["pm"]
    services.tasks.update(task.id, title="Idea two")
    assert both("has_work") == {"work": False}
    assert json.loads(session.ask("ready", {"project": "WK"}))["pm"] == before


def test_work_agents_left_still_waits_for_the_pm(services, wrote, add, ready, agent):
    assert ready()["pm"]["held"] == 0
    wrote("Aside")
    assert ready()["pm"]["held"] == 0
    add("Left by an agent")
    assert ready()["pm"]["held"] == 1
    services.tasks.update(wrote("Given", assignee_id=agent.agent.id).id, assignee_id=None)
    assert ready()["pm"]["held"] == 2


def test_the_pm_hands_over_only_milestones_of_agents(services, wrote, add, do, ready):
    """A person finishes their own."""
    for make in (wrote, add):
        goal, done = make("Goal", type=TaskType.MILESTONE, due=DUE), add("Done")
        services.dependencies.add(goal.id, done.id)
        services.tasks.complete(done.id)
    assert ready()["pm"]["handover"] == [goal.id]


def test_a_runner_still_knows_of_every_task(services, wrote, add, do, ready, agent):
    """One it is not told of is over for it, and it would end the work on it."""
    goal, aside = add("Goal", type=TaskType.MILESTONE, due=DUE), wrote("Aside")
    services.dependencies.add(goal.id, aside.id)
    (milestone,) = ready()["milestones"]
    assert [t["id"] for t in milestone["open"]] == [aside.id]
    given = wrote("Given", assignee_id=agent.agent.id)
    session = do.gateway.session(do.credentials)
    services.tasks.update(given.id, assignee_id=1)
    services.tasks.update(given.id, assignee_id=None)
    session.ask("report_code", {"task": given.id, "commit": None})


def test_an_approval_is_held_to_the_rule_of_then(services, add, do, connect):
    """A person took the milestone's task while the plan waited: nothing of it is done."""
    mine = add("Mine", assignee_id=do.agent.id)
    goal = {"ref": "m", "title": "Goal", "type": "milestone", "due": "2026-12-23"}
    held = do("create_plan", project="WK", tasks=[{**goal, "blocks": [mine.id]}], why="The Brief asks")["proposal"]
    services.tasks.update(mine.id, assignee_id=1)
    problem = do("get_proposal", id=held)["problem"]
    assert problem == f"Task {mine.id} is a person's now: agents leave it as it is"
