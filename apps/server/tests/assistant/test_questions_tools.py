"""An agent's own work, the team's recent activity and questions to the person."""

from datetime import timedelta

import pytest

from orylunex.assistant.toolbox import ToolError


def test_my_work_lists_my_tasks_questions_and_answers(services, add, agent, clock, last_question):
    mine = add("Mine", assignee_id=agent.agent.id)
    add("Not mine", assignee_id=1)
    services.tasks.add("Mine at Home", assignee_id=agent.agent.id)  # outside
    done = add("Done", assignee_id=agent.agent.id)
    services.tasks.update(done.stored_id, status="done")

    # No PM in WK: it goes to the owner.
    assert agent("ask_human", id=mine.id, question="Which **database**?") == {"asked": True, "to": "owner"}
    agent("ask_human", id=mine.id, question="Old?")
    services.questions.answer(last_question(), "Long ago")
    clock.now += timedelta(days=8)
    agent("ask_human", id=mine.id, question="Later?")
    services.questions.answer(last_question(), "Yes")

    work = agent("my_work")
    assert [t["title"] for t in work["tasks"]] == ["Mine"]
    assert [q["question"] for q in work["waiting_for_answer"]] == ["Which **database**?"]
    assert [(q["question"], q["answer"]) for q in work["answered"]] == [("Later?", "Yes")]
    assert work["waiting_for_answer"][0]["task"] == {"id": mine.id, "title": "Mine"}
    assert all("id" not in q for q in work["waiting_for_answer"] + work["answered"])


def test_my_work_in_some_projects_and_after_leaving_one(services, work, add, connect):
    other = services.projects.add("Frontend", code="FE")
    agent = connect(projects={work.id: "developer", other.id: "developer"})
    back = add("Back", assignee_id=agent.agent.id)
    front = services.tasks.add("Front", project_id=other.id, assignee_id=agent.agent.id)
    agent("ask_human", id=back.id, question="Back?")
    agent("ask_human", id=front.id, question="Front?")
    assert [t["title"] for t in agent("my_work", projects=["fe"])["tasks"]] == ["Front"]
    assert [q["question"] for q in agent("my_work")["waiting_for_answer"]] == ["Front?", "Back?"]
    services.actors.set_access(agent.agent.public_id, projects={work.id: "developer"})
    left = agent("my_work")
    assert ([t["title"] for t in left["tasks"]], [q["question"] for q in left["waiting_for_answer"]]) == (
        ["Back"],
        ["Back?"],
    )
    with pytest.raises(ToolError, match="Project FE not found"):
        agent("my_work", projects=["FE"])


def test_the_questions_left_in_a_project_the_agent_left_do_not_count_against_it(services, work, add, connect):
    """An agent removed from a project no longer sees its questions there, so they neither count toward its 20
    nor tell it, by a refusal, that they still wait."""
    other = services.projects.add("Frontend", code="FE")
    agent = connect(projects={work.id: "developer", other.id: "developer"})
    front = services.tasks.add("Front", project_id=other.id)
    for i in range(20):
        agent("ask_human", id=front.id, question=f"Front {i}?")
    services.actors.set_access(agent.agent.public_id, projects={work.id: "developer"})
    back = add("Back")
    agent("ask_human", id=back.id, question="Back?")
    assert [q["question"] for q in agent("my_work")["waiting_for_answer"]] == ["Back?"]


def test_an_agent_still_has_at_most_20_questions_waiting_in_its_projects(services, add, agent):
    task = add("Back")
    for i in range(20):
        agent("ask_human", id=task.id, question=f"Back {i}?")
    with pytest.raises(ToolError, match=r"^Nothing was changed\. task \d+: You already have 20 questions waiting"):
        agent("ask_human", id=task.id, question="One more?")


def test_an_agent_is_told_the_org_has_too_many_questions_without_the_number(services, add, agent, monkeypatch):
    """The org-wide limit counts every project's questions; its refusal says no number."""
    from orylunex.questions import service as questions

    monkeypatch.setattr(questions, "MAX_WAITING", 1)
    task = add("Back")
    services.questions.ask(task.id, "The person's own question?")
    with pytest.raises(ToolError) as refused:
        agent("ask_human", id=task.id, question="Mine?")
    assert str(refused.value) == (
        "Nothing was changed. Too many questions wait for an answer in Orylunex: wait for some to be answered"
    )


def test_a_question_shows_on_its_task_and_in_its_history(services, add, agent, last_question):
    task = add("Build")
    agent("ask_human", id=task.id, question="SQL or NoSQL?")
    services.questions.answer(last_question(), "SQL")
    seen = agent("get_task", id=task.id)
    by = {"id": agent.agent.id, "name": "dev-bot"}
    assert [(q["question"], q["answer"], q["by"]) for q in seen["questions"]] == [("SQL or NoSQL?", "SQL", by)]
    assert all("question_id" not in e.get("changes", {}) for e in seen["history"])
    assert [e["type"] for e in seen["history"]][:2] == ["answered", "asked"]
    assert services.tasks.get(task.stored_id).version == 1


def test_a_question_needs_an_active_task(services, add, agent):
    task = add("Build")
    services.tasks.delete(task.stored_id)
    with pytest.raises(ToolError, match=f"Task {task.id} not found"):
        agent("ask_human", id=task.id, question="Still?")


def test_recent_activity_tells_who_did_what_lately(services, add, agent, clock):
    old = add("Old")
    clock.now += timedelta(hours=30)
    task = add("New")
    services.tasks.add("Home")  # outside
    agent("update_tasks", tasks=[{"id": task.id, "version": 1, "title": "Newer"}])
    events = agent("recent_activity")["events"]
    assert [(e["task"]["id"], e["type"], e.get("by")) for e in events] == [
        (task.id, "updated", {"id": agent.agent.id, "name": "dev-bot"}),
        (task.id, "created", {"id": 1, "name": "Me", "kind": "person"}),
    ]
    assert events[0]["task"]["title"] == "Newer"
    assert old.id in {e["task"]["id"] for e in agent("recent_activity", hours=48)["events"]}
    assert len(agent("recent_activity", hours=48, limit=1)["events"]) == 1


def test_my_work_shows_the_answers_however_many_questions_wait(services, add, agent, monkeypatch, last_question):
    monkeypatch.setattr("orylunex.assistant.team.MAX_MY_QUESTIONS", 1)
    task = add("Build")
    agent("ask_human", id=task.id, question="1?")
    first = last_question()
    agent("ask_human", id=task.id, question="2?")
    agent("ask_human", id=task.id, question="3?")
    services.questions.answer(first, "One")
    work = agent("my_work")
    assert [q["question"] for q in work["waiting_for_answer"]] == ["3?"]
    assert work["waiting_for_answer_left_out"] == 1
    assert [q["answer"] for q in work["answered"]] == ["One"]
    assert "answered_left_out" not in work


def test_the_questions_of_a_task_say_how_many_are_left_out(add, agent):
    task = add("Build")
    for i in range(7):
        agent("ask_human", id=task.id, question=f"{i}?")
    seen = agent("get_task", id=task.id)
    assert (len(seen["questions"]), seen["questions_left_out"]) == (5, 2)
