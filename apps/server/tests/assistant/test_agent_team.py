"""An agent team that runs a project on its own:
the PM, routed questions, the Brief, the pause."""

import json
from datetime import timedelta

import pytest

from orylunex.actors.service import OnePmError
from orylunex.assistant.errors import ToolError
from orylunex.questions.service import MAX_WAITING_PER_PROJECT

NEVER = 9999


@pytest.fixture
def team(connect, join):
    """The PM of WK and two teammates, dev-bot and test-bot (one process)."""
    pm = connect(name="pm-bot")
    dev = join(pm, "dev-bot")
    tester = join(pm, "test-bot")
    return pm, dev, tester


def owner_queue(services):
    return [q.question for q in services.questions.waiting(100)]


# ---------------- routing ----------------


def test_a_team_member_asks_the_pm_and_the_pm_asks_the_owner(services, add, team):
    pm, dev, _ = team
    task = add("Build")
    assert dev("ask_human", id=task.id, question="Which database?") == {"asked": True, "to": "pm"}
    assert pm("ask_human", id=task.id, question="Approve the plan?") == {"asked": True, "to": "owner"}
    assert owner_queue(services) == ["Approve the plan?"]
    assert services.questions.count_waiting() == 1
    waiting = pm("my_work")["questions_for_you"]
    assert [(q["question"], q["asker"]["name"], q["task"]["id"]) for q in waiting] == [
        ("Which database?", "dev-bot", task.id)
    ]
    assert waiting[0]["escalates_at"] == "2026-12-10 13:00"  # asked at 9:00 UTC, the org's zone; 4 hours later


@pytest.mark.parametrize("change", ["disabled", "left"])
def test_what_was_asked_of_a_pm_that_is_gone_waits_for_the_owner(services, add, team, change):
    """And its teammate asks nobody: its session ended with the PM that opened it."""
    pm, dev, _ = team
    task = add("Build")
    session = dev.gateway.session(dev.credentials_on(task.id))
    session.call("ask_human", {"id": task.id, "question": "Before?"})
    if change == "disabled":
        services.actors.set_disabled(pm.agent.public_id, True)
    else:
        services.actors.set_access(pm.agent.public_id, projects={})
    assert owner_queue(services) == ["Before?"]
    with pytest.raises(ToolError, match="may no longer work"):
        session.call("ask_human", {"id": task.id, "question": "After?"})
    assert owner_queue(services) == ["Before?"]


def test_after_4_hours_a_question_to_the_pm_waits_for_the_owner(services, add, team, clock):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    clock.now += timedelta(hours=4)
    assert owner_queue(services) == []  # 4 hours exactly: not more than 4 hours ago
    assert len(pm("my_work")["questions_for_you"]) == 1
    clock.now += timedelta(seconds=1)
    assert owner_queue(services) == ["Which?"]
    assert "questions_for_you" not in pm("my_work")


def test_once_passed_on_a_question_waits_for_the_owner_and_is_listed_once(services, add, team):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    question_id = pm("my_work")["questions_for_you"][0]["question_id"]
    assert pm("answer_question", question_id=question_id, pass_to_owner=True) == {"passed_to_owner": True}
    assert owner_queue(services) == ["Which?"]
    assert "questions_for_you" not in pm("my_work")
    waiting = services.questions.waiting(10)
    assert waiting[0].recipient["name"] == "pm-bot"  # "asked pm-bot first"
    services.questions.answer(question_id, "This one")
    [answered] = dev("get_task", id=task.id)["questions"]
    assert (answered["answer"], answered["answered_by"]["kind"]) == ("This one", "person")


@pytest.mark.parametrize("change", ["enabled again", "invited back"])
def test_escalation_is_final(services, work, add, team, change):
    """A question never goes back to the PM once it waits for the owner."""
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    if change == "enabled again":
        services.actors.set_disabled(pm.agent.public_id, True)
        services.actors.set_disabled(pm.agent.public_id, False)
    else:
        services.actors.set_access(pm.agent.public_id, projects={})
        services.actors.set_access(pm.agent.public_id, projects={work.id: "pm"})
    assert owner_queue(services) == ["Which?"]
    assert "questions_for_you" not in pm("my_work")


def test_a_deleted_project_s_questions_wait_for_the_owner_for_good(services, work, add, team):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    question_id = pm("my_work")["questions_for_you"][0]["question_id"]
    services.projects.delete(work.id)
    assert services.questions.get(question_id).escalated_at is not None


def test_the_pm_answers_and_the_asker_reads_who_answered(services, add, team):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    question_id = pm("my_work")["questions_for_you"][0]["question_id"]
    assert pm("answer_question", question_id=question_id, answer="Postgres") == {"answered": True}
    [answered] = dev("get_task", id=task.id)["questions"]
    assert (answered["answer"], answered["answered_by"]["name"]) == ("Postgres", "pm-bot")
    events = [e for e in pm("get_task", id=task.id)["history"] if e["type"] == "answered"]
    assert [(e["by"]["name"], e["changes"]["answer"]) for e in events] == [("pm-bot", "Postgres")]
    assert owner_queue(services) == []


def test_an_asker_taken_out_of_the_project_is_still_named_on_its_question(services, work, add, team):
    """The asker and the answerer are recorded on a member task: their leaving the project hides nothing else."""
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    services.actors.set_access(dev.agent.public_id, projects={})
    waiting = pm("my_work")["questions_for_you"]
    assert [(q["asker"]["name"], q["question"]) for q in waiting] == [("dev-bot", "Which?")]


def test_an_answer_of_a_pm_taken_out_of_the_project_leaves_the_task_readable(services, work, add, team, connect):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    pm("answer_question", question_id=pm("my_work")["questions_for_you"][0]["question_id"], answer="Postgres")
    services.actors.set_access(pm.agent.public_id, projects={})
    next_pm = connect(name="next-pm")
    assert next_pm("get_task", id=task.id)["questions"][0]["answered_by"]["name"] == "pm-bot"


def test_the_owner_may_answer_a_question_that_still_waits_for_the_pm(services, add, team):
    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    question = services.questions.waiting_of_task(task.id)[0]
    services.questions.answer(question.id, "Mine")
    assert "questions_for_you" not in pm("my_work")
    [answered] = dev("get_task", id=task.id)["questions"]
    assert (answered["answered_by"]["kind"], answered["answer"]) == ("person", "Mine")


# ---------------- answer_question's texts ----------------


@pytest.fixture
def question_cases(services, work, add, team):
    """Every kind of question id the PM of WK may give, by name."""
    pm, _, _ = team
    outside = services.projects.add("Outside", code="OU")
    other_pm = services.actors.add_agent("out-pm", {outside.id: "pm"}).actor
    mine, trashed = add("Mine"), add("Trashed")
    out_task = services.tasks.add("Out task", project_id=outside.id)
    home_task = services.tasks.add("Home task")
    ids = {}
    ids["mine"] = services.questions.ask(mine.id, "Mine?", recipient_id=pm.agent.id).id
    ids["answered"] = services.questions.ask(mine.id, "Answered?", recipient_id=pm.agent.id).id
    services.questions.answer(ids["answered"], "Yes")
    ids["passed"] = services.questions.ask(mine.id, "Passed?", recipient_id=pm.agent.id).id
    services.questions.pass_on(ids["passed"])
    ids["outside"] = services.questions.ask(out_task.id, "Outside?", recipient_id=other_pm.id).id
    ids["outside_to_me"] = services.questions.ask(out_task.id, "Outside to me?", recipient_id=pm.agent.id).id
    ids["home"] = services.questions.ask(home_task.id, "Home?").id
    ids["other_recipient"] = services.questions.ask(mine.id, "To the owner?").id
    pm("ask_human", id=mine.id, question="My own?")
    ids["own"] = services.questions.waiting(100)[-1].id
    ids["trashed"] = services.questions.ask(trashed.id, "Trashed?", recipient_id=pm.agent.id).id
    services.tasks.delete(trashed.id)
    return pm, ids


NOT_FOUND = ["outside", "outside_to_me", "home", "other_recipient", "own", "trashed"]


@pytest.mark.parametrize("arguments", [{"answer": "Yes"}, {"pass_to_owner": True}])
def test_answer_question_says_not_found_for_every_question_it_may_not_touch(question_cases, arguments):
    """Byte-identical to an id that never existed."""
    pm, ids = question_cases

    def refusal(question_id):
        with pytest.raises(ToolError) as refused:
            pm("answer_question", question_id=question_id, **arguments)
        return str(refused.value).replace(str(question_id), "N")

    never = refusal(NEVER)
    assert never == "Nothing was changed. Question N not found"
    for case in NOT_FOUND:
        assert refusal(ids[case]) == never, case


def test_answer_question_says_answered_or_passed_on_only_for_the_pm_s_own(question_cases):
    pm, ids = question_cases
    with pytest.raises(ToolError) as answered:
        pm("answer_question", question_id=ids["answered"], answer="Again")
    assert str(answered.value) == f"Nothing was changed. Question {ids['answered']} is already answered"
    with pytest.raises(ToolError) as passed:
        pm("answer_question", question_id=ids["passed"], answer="Late")
    assert str(passed.value) == f"Nothing was changed. Question {ids['passed']} now waits for a person: leave it."
    assert pm("answer_question", question_id=ids["mine"], answer="Fine") == {"answered": True}


@pytest.mark.parametrize("arguments", [{}, {"answer": "Yes", "pass_to_owner": True}, {"pass_to_owner": False}])
def test_answer_question_takes_exactly_one_of_answer_and_pass_to_owner(team, arguments):
    pm, _, _ = team
    with pytest.raises(ToolError, match="Give either answer or pass_to_owner: true"):
        pm("answer_question", question_id=1, **arguments)


def test_only_a_pm_is_offered_answer_question(add, team):
    add("Build")
    _, dev, tester = team
    for agent in (dev, tester):
        with pytest.raises(ToolError, match="There is no tool named answer_question"):
            agent("answer_question", question_id=1, answer="x")


# ---------------- the owner's queue ----------------


def test_one_project_fills_its_own_places_never_another_project_s(services, work, add, connect, monkeypatch, join):
    """Escalations of A fill A's 50 places; B's PM still asks the owner."""
    other = services.projects.add("Bravo", code="BR")
    a_pm = connect(name="a-pm")
    b_pm = connect(projects=[other.id], name="b-pm", gateway=a_pm.gateway)
    devs = [join(a_pm, f"dev-{n}") for n in range(3)]
    task = add("Build")
    asked = 0
    for dev in devs:
        for _ in range(20):
            if asked == MAX_WAITING_PER_PROJECT + 5:
                break
            dev("ask_human", id=task.id, question=f"Q{asked}?")
            asked += 1
    for q in services.questions.waiting_of_task(task.id):
        services.questions.pass_on(q.id)  # escalations are never refused: 55 now wait for the owner
    assert services.questions.count_waiting(work.id) == MAX_WAITING_PER_PROJECT + 5
    with pytest.raises(ToolError) as refused:
        a_pm("ask_human", id=task.id, question="Approve?")
    assert str(refused.value) == (
        "Nothing was changed. 50 questions of WK wait for a person: wait for some to be answered."
    )
    b_task = services.tasks.add("Bravo task", project_id=other.id)
    assert b_pm("ask_human", id=b_task.id, question="Approve?") == {"asked": True, "to": "owner"}


def test_asking_the_pm_is_never_refused_by_the_owner_s_limits(services, work, add, team, monkeypatch):
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING_PER_PROJECT", 1)
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING", 1)
    pm, dev, _ = team
    task = add("Build")
    pm("ask_human", id=task.id, question="Approve?")
    assert dev("ask_human", id=task.id, question="Which?") == {"asked": True, "to": "pm"}


# ---------------- the Brief ----------------


def test_get_brief_gives_the_brief_in_full_with_its_team_and_pm(services, work, add, team, clock):
    add("Build")
    pm, dev, _ = team
    brief = "Build the shop.\n\n" + "x" * 300
    services.projects.update(work.id, description=brief)
    got = dev("get_brief", project="wk")
    assert (got["code"], got["name"], got["brief"]) == ("WK", "Work", brief)
    assert got["updated_at"] == "2026-12-10 09:00"
    assert got["updated_by"] == {"id": 1, "name": "Me", "kind": "person"}  # changed with no author: the first admin's
    assert got["pm"] == {"id": pm.agent.id, "name": "pm-bot"}
    assert [(m["name"], m.get("role")) for m in got["team"]] == [
        ("Me", None),
        ("dev-bot", "teammate"),
        ("pm-bot", "pm"),
        ("test-bot", "teammate"),
    ]
    assert [s["category"] for s in got["statuses"]] == ["open", "in_progress", "pending", "done"]
    first = got["hash"]
    clock.now += timedelta(hours=1)
    services.projects.update(work.id, color="red")
    assert dev("get_brief", project="WK")["hash"] == first  # only the Brief moves the hash
    services.projects.update(work.id, description="Build the shop, in red.")
    again = dev("get_brief", project="WK")
    assert (again["hash"] != first, again["updated_at"]) == (True, "2026-12-10 10:00")
    overview = dev("overview")["projects"][0]
    assert overview["pm"] == {"id": pm.agent.id, "name": "pm-bot"}
    assert overview["description"] == "Build the shop, in red."


def test_get_brief_says_which_person_last_changed_the_brief(services, db, work, ask):
    from orylunex.core.acting import acting

    with db.transaction() as tx:
        lan = tx.execute(
            "INSERT INTO actors (name, kind, access, created_at)"
            " VALUES ('Lan', 'human', 'member', '2026-01-01T00:00:00+00:00')"
        )
    with acting({"id": lan.lastrowid, "name": "Lan", "kind": "human"}):
        services.projects.update(work.id, description="Ship it")
    services.projects.set_agents_paused(work.id, True)  # by someone else: the Brief is still Lan's
    assert ask("get_brief", project="WK")["updated_by"] == {"id": lan.lastrowid, "name": "Lan", "kind": "person"}


def test_an_agent_reads_the_brief_of_now_and_never_an_older_one(services, work, add, team):
    """What was taken out of the Brief is no longer the people's word, and may be what should not have been in it."""
    task = add("Build")
    services.projects.update(work.id, description="The password is hunter2")
    services.projects.update(work.id, description="Build the shop")
    [event, _], _ = services.projects.history(work.id)
    assert services.projects.brief_texts(work.id, event.id).before == "The password is hunter2"
    pm, dev, _ = team
    proposal = pm("set_brief", project="WK", brief="Build the shop, in red", why="You said so")["proposal"]
    of_both = [("get_brief", {"project": "WK"}), ("overview", {}), ("get_task", {"id": task.id})]
    of_the_pm = [
        ("my_work", {}),
        ("has_work", {}),
        ("team_status", {"project": "WK"}),
        ("get_proposal", {"id": proposal}),
        ("recent_activity", {"hours": 48}),
        ("find_tasks", {"text": "hunter2", "status": "all"}),
        ("get_plan", {"project": "WK"}),
    ]
    for agent, calls in ((pm, of_both + of_the_pm), (dev, of_both)):
        for tool, arguments in calls:
            assert "hunter2" not in json.dumps(agent(tool, **arguments)), tool


def test_overview_cuts_the_brief_and_says_where_the_rest_is(services, work, ask):
    services.projects.update(work.id, description="y" * 250)
    assert ask("overview")["projects"][0]["description"] == "y" * 200 + "… (`get_brief` has the rest)"


def test_get_brief_of_an_outside_project(services, ask):
    services.projects.add("Outside", code="OU")
    with pytest.raises(ToolError, match=r"^Project OU not found$"):
        ask("get_brief", project="OU")


# ---------------- one PM ----------------


def test_a_project_has_at_most_one_pm(services, work, team):
    pm, dev, _ = team
    with pytest.raises(
        OnePmError, match=r"^Project WK already has a PM: pm-bot\. Take that agent out of the project first\.$"
    ):
        services.actors.add_agent("second-pm", {work.id: "pm"})
    with pytest.raises(OnePmError):
        services.actors.set_access(dev.agent.public_id, projects={work.id: "pm"})
    services.actors.set_access(pm.agent.public_id, projects={})
    services.actors.set_access(dev.agent.public_id, projects={work.id: "pm"})
    services.actors.set_access(dev.agent.public_id, projects={work.id: "pm"})  # the PM itself, again


def test_no_assistant_module_reaches_the_owner_s_paths():
    """No MCP tool calls add_agent or set_access."""
    from pathlib import Path

    import orylunex.assistant

    root = Path(orylunex.assistant.__file__).parent
    for path in root.rglob("*.py"):
        text = path.read_text()
        assert "add_agent" not in text and "set_access" not in text, path


# ---------------- pause ----------------


@pytest.fixture
def paused(services, work, add, team):
    """WK paused, with a task, a question to its PM, and a second project FE of the same PM."""
    pm, dev, _ = team
    task = add("Build", assignee_id=dev.agent.id)
    blocker = add("First")
    dev("ask_human", id=task.id, question="Which?")
    question_id = pm("my_work")["questions_for_you"][0]["question_id"]
    other = services.projects.add("Frontend", code="FE")
    services.actors.set_access(pm.agent.public_id, projects={work.id: "pm", other.id: "pm"})
    front = services.tasks.add("Front", project_id=other.id, due=services.settings.today())
    services.projects.set_agents_paused(work.id, True)
    return pm, dev, task, blocker, question_id, front


PAUSED = "Nothing was changed. A person paused the agents of WK: read only until they are resumed."


def test_every_write_on_a_paused_project_is_refused(services, paused, stored):
    pm, dev, task, blocker, question_id, front = paused
    calls = [
        (pm, "create_tasks", {"project": "WK", "tasks": [{"title": "New"}]}),
        (pm, "create_plan", {"project": "WK", "tasks": [{"ref": "a", "title": "A"}]}),
        (pm, "update_tasks", {"tasks": [{"id": task.id, "version": task.version, "title": "X"}]}),
        (pm, "claim_task", {"id": blocker.id, "version": blocker.version}),
        (dev, "add_comment", {"id": task.id, "body": "Done"}),
        (dev, "ask_human", {"id": task.id, "question": "Again?"}),
        (pm, "answer_question", {"question_id": question_id, "answer": "Yes"}),
        (pm, "answer_question", {"question_id": question_id, "pass_to_owner": True}),
        (dev, "attach_text", {"id": task.id, "filename": "log.txt", "content": "ok"}),
        (pm, "trash_tasks", {"tasks": [{"id": task.id, "version": task.version}]}),
        (pm, "link_tasks", {"add": [{"task": front.id, "blocked_by": blocker.id}]}),
    ]
    before = stored()
    for agent, tool, arguments in calls:
        with pytest.raises(ToolError) as refused:
            agent(tool, **arguments)
        assert str(refused.value) == PAUSED, tool
    assert stored() == before


def test_a_shift_that_reaches_a_paused_project_is_refused(services, work, paused):
    pm, _, _, blocker, _, front = paused
    services.projects.set_agents_paused(work.id, False)
    follower = services.tasks.add("Follows", project_id=work.id, due=front.due)
    services.dependencies.add(follower.id, front.id)
    services.projects.set_agents_paused(work.id, True)
    later = front.due + timedelta(days=1)  # Thursday to Friday: the follower in WK would move
    with pytest.raises(ToolError) as refused:
        pm("shift_followers", task=front.id, old_date=front.due.isoformat(), new_date=later.isoformat(), dry_run=True)
    assert str(refused.value) == PAUSED
    del blocker


def test_a_paused_project_still_reads_and_the_agent_writes_elsewhere(services, work, paused):
    pm, dev, task, _, question_id, front = paused
    assert dev("get_task", id=task.id)["title"] == "Build"
    assert dev("get_brief", project="WK")["code"] == "WK"
    assert pm("my_work")["questions_for_you"][0]["question_id"] == question_id
    assert pm("add_comment", id=front.id, body="Still here") == {"commented": True}
    services.projects.set_agents_paused(work.id, False)
    assert dev("add_comment", id=task.id, body="Back") == {"commented": True}


def test_a_question_of_another_recipient_in_a_paused_project_is_not_found(services, paused):
    """The pause never says more than not found would."""
    pm, _, task, _, _, _ = paused
    other = services.questions.ask(task.id, "To the owner?").id
    with pytest.raises(ToolError, match=f"^Nothing was changed. Question {other} not found$"):
        pm("answer_question", question_id=other, answer="x")


def test_a_pause_saved_just_before_the_call_holds(services, work, add, agent, db):
    """Read inside the call's write transaction: a pause committed by another connection before it is seen."""
    task = add("Build")
    db.query("SELECT 1")
    with db.transaction() as conn:
        conn.execute("UPDATE projects SET agents_paused_at = '2026-12-10T09:00:00+00:00' WHERE id = ?", (work.id,))
    with pytest.raises(ToolError, match="paused the agents of WK"):
        agent("add_comment", id=task.id, body="Too late")


# ---------------- the output check learns the new fields ----------------


@pytest.fixture
def guard(services, work, add, team):
    """The PM's output check, on the real data: a question to it in WK, and one to the PM of an outside project."""
    from assistant_support import features_of

    from orylunex.assistant.access.binding import Access
    from orylunex.assistant.access.egress import EgressGuard
    from orylunex.assistant.access.membership import Membership

    pm, dev, _ = team
    task = add("Build")
    dev("ask_human", id=task.id, question="Which?")
    mine = services.questions.waiting_of_task(task.id)[0].id
    outside = services.projects.add("Outside", code="OU")
    out_pm = services.actors.add_agent("out-pm", {outside.id: "pm"}).actor
    out_task = services.tasks.add("Out", project_id=outside.id)
    theirs = services.questions.ask(out_task.id, "Out?", recipient_id=out_pm.id).id
    to_owner = services.questions.ask(task.id, "To the owner?").id
    agent = services.actors.get(pm.agent.id)
    rows = services.actors.memberships(agent.id)
    membership = Membership.of(agent, rows, services.actors.project_states([p for p, _, _ in rows]))
    view = Access(features_of(services)).view_for(membership)
    return EgressGuard(membership, view.lookup), mine, theirs, to_owner, out_pm.id, dev.agent.id


def test_the_output_check_accepts_the_new_fields_of_the_agent_s_own(guard):
    egress, mine, _, _, _, dev_id = guard
    egress.result("my_work", {"questions_for_you": [{"question_id": mine, "asker": {"id": dev_id, "name": "dev"}}]})
    egress.result("get_brief", {"code": "WK", "pm": {"id": dev_id, "name": "x"}, "team": [{"id": 1, "role": "pm"}]})


@pytest.mark.parametrize("planted", ["theirs", "to_owner", "never", "out_pm"])
def test_the_output_check_refuses_a_planted_outside_question_or_actor(guard, planted):
    from orylunex.assistant.errors import GENERIC

    egress, _, theirs, to_owner, out_pm, _ = guard
    answers = {
        "theirs": {"questions_for_you": [{"question_id": theirs}]},
        "to_owner": {"questions_for_you": [{"question_id": to_owner}]},
        "never": {"questions_for_you": [{"question_id": NEVER}]},
        "out_pm": {"projects": [{"code": "WK", "pm": {"id": out_pm, "name": "out-pm"}}]},
    }
    with pytest.raises(ToolError) as refused:
        egress.result("my_work", answers[planted])
    assert str(refused.value) == GENERIC


def test_a_refusal_naming_a_question_the_call_did_not_name_becomes_generic(guard):
    from orylunex.assistant.errors import GENERIC

    egress, mine, theirs, _, _, _ = guard
    assert egress.error("answer_question", f"Question {theirs} not found", {mine}) == GENERIC
    assert egress.error("answer_question", f"Question {mine} not found", {mine}) == f"Question {mine} not found"
