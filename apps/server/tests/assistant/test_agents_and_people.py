"""What agents know of the people they work for, once there are several."""

import json
import re

import pytest
from assistant_support import SameDatabase, features_of
from signing import ADMIN, PHRASE, SCRIPT_HEADERS, accounts_of, make_app, signed_in

from orylunex.accounts.models import LinkKind
from orylunex.actors.models import actor_ref
from orylunex.assistant import errors
from orylunex.assistant.errors import ToolError
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.assistant.session_texts import text_of
from orylunex.core.acting import acting
from orylunex.services import build_services


@pytest.fixture
def bob(db, services, clock, join):
    """A second person, a member."""
    accounts = accounts_of(db, clock)
    _, secret = accounts.make_link(accounts.first_admin(), LinkKind.INVITE)
    return accounts.join(secret, "bob", PHRASE).person


def leave(services, person):
    """The admin disables a person."""
    now = services.accounts.person(person.id)
    return services.accounts.update_person(now.id, now.version, disabled=True)


def test_an_agent_s_team_has_every_active_person(services, do, agent, bob):
    """Whoever they are, in every project."""

    def people():
        brief = {m["name"] for m in do("get_brief", project="WK")["team"] if m["kind"] == "human"}
        overview = {m["name"] for m in do("overview")["team"] if m["kind"] == "human"}
        assert overview == brief
        return brief

    assert people() == {"Me", "bob"}
    leave(services, bob)
    assert people() == {"Me"}


def test_an_agent_assigns_to_agents_only(services, do, agent, wrote, bob):
    """Of a person, whoever it is, it asks what it needs."""
    for person in (bob.id, 1):
        with pytest.raises(ToolError, match="An agent assigns tasks to agents only: ask people"):
            do("create_tasks", project="WK", tasks=[{"title": "Look at it", "assignee_id": person}])
        mine = wrote("Mine", assignee_id=do.agent.id)
        with pytest.raises(ToolError, match="An agent assigns tasks to agents only: ask people"):
            do("update_tasks", tasks=[{"id": mine.id, "version": 1, "assignee_id": person}])
        given = wrote("Given", assignee_id=agent.agent.id)
        agent("add_comment", id=given.id, body="Done")
        with pytest.raises(ToolError, match="An agent assigns tasks to agents only: ask people"):
            agent("update_tasks", tasks=[{"id": given.id, "version": 1, "assignee_id": person}])
    leave(services, bob)
    with pytest.raises(ToolError, match=rf"^Nothing was changed\..*Actor {bob.id} not found"):
        do("create_tasks", project="WK", tasks=[{"title": "Another", "assignee_id": bob.id}])


def test_what_a_disabled_person_has_stays_theirs(services, do, wrote, bob):
    task = wrote("Look at it", assignee_id=bob.id)
    leave(services, bob)
    assert do("get_task", id=task.id)["assignee"]["name"] == "bob"
    with pytest.raises(ToolError, match=f"Task {task.id} is a person's"):
        do("update_tasks", tasks=[{"id": task.id, "version": 1, "title": "Mine now"}])


def test_what_a_person_did_names_them_as_a_person(services, do, add, bob):
    """An answer, a comment, a change; an agent's own has no `kind`."""
    task = add("Build", assignee_id=do.agent.id)
    do("ask_human", id=task.id, question="Which?")
    question = services.questions.waiting_of_task(task.stored_id)[0]
    by = {"id": bob.id, "name": "bob", "kind": "person"}
    with acting(actor_ref(bob)):  # as a request of the web UI
        services.comments.add(task.stored_id, f"@{do.agent.id} hurry")
        services.questions.answer(question.id, "This one")
        services.tasks.update(task.stored_id, title="Build it")
    work = do("my_work")
    assert [(a["answer"], a["by"]) for a in work["answered"]] == [("This one", by)]
    assert [(c["comment"], c["by"]) for c in work["mentioned_you"]] == [(f"@{do.agent.id} hurry", by)]
    seen = do("get_task", id=task.id)
    assert [q["answered_by"] for q in seen["questions"]] == [by]
    assert next(e for e in seen["history"] if e["type"] == "updated")["by"] == by
    do("add_comment", id=task.id, body="On it")
    assert do("get_task", id=task.id)["comments"][0]["by"] == {"id": do.agent.id, "name": "pm-bot"}


def test_a_member_approves_a_plan_and_an_agent_does_not(services, do, agent, add, bob):
    """The PM reads a person's answer as one, whichever person."""
    task = add("Plan approval")
    do("ask_human", id=task.id, question="Approve?")
    question = services.questions.waiting(10)[0]
    with acting(actor_ref(bob)):
        services.questions.answer(question.id, "Approved")
    assert [a["by"]["kind"] for a in do("my_work")["answered"]] == ["person"]
    agent("ask_human", id=task.id, question="Which?")
    do("answer_question", question_id=do("my_work")["questions_for_you"][0]["question_id"], answer="This")
    asked = next(q for q in agent("get_task", id=task.id)["questions"] if q["question"] == "Which?")
    assert "kind" not in asked["answered_by"]


def test_the_admin_approves_a_plan_in_the_web_ui_and_the_pm_reads_it_as_a_person_s(tmp_path, static_dir, clock):
    """After the upgrade, the person a database had is the admin; their answer, given in the
    web UI, is a person's to the PM, as the owner's was before people signed in."""
    app = make_app(tmp_path / "org.db", static_dir=static_dir, files_dir=tmp_path / "files", clock=clock)
    with signed_in(app, headers=SCRIPT_HEADERS) as admin:
        db = app.state.db
        services = build_services(db, tmp_path / "files", clock=clock)
        work = services.projects.add("Work", color="blue", code="WK")
        made = services.actors.add_agent("pm-bot", {work.id: "pm"})

        def features(database, agent):
            built = build_services(database, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(agent))
            return features_of(built)

        gateway = AgentGateway(SameDatabase(db), 200, features)
        credentials = Credentials(made.actor.public_id, made.token)

        def pm(tool, **arguments):
            return json.loads(gateway.session(credentials).call(tool, arguments))

        task = services.tasks.add("The plan", project_id=work.id, assignee_id=made.actor.id)
        pm("ask_human", id=task.id, question="Approve the plan?")
        (question,) = services.questions.waiting(10)
        answered = admin.post(f"/api/questions/{question.id}/answer", json={"answer": "Approved"})
        assert answered.status_code == 200, answered.text
        admin_id = admin.get("/api/session").json()["person"]["id"]
        assert admin_id == 1  # the person of the database before the upgrade
        assert [(a["answer"], a["by"]) for a in pm("my_work")["answered"]] == [
            ("Approved", {"id": 1, "name": ADMIN, "kind": "person"})
        ]


GONE = re.compile(r"\b(developers?|testers?|viewers?|merge_status|developer_cycle|tester_cycle)\b", re.IGNORECASE)
"""The roles before a PM formed its team, and what came with them."""


@pytest.mark.parametrize("who", ["pm", "teammate", "in no project"])
def test_no_text_an_agent_reads_speaks_of_one_person_or_of_a_role_that_is_gone(who, do, agent, add, connect, over_mcp):
    """The instructions, the prompts, the description of every tool and field, the refusals, and what a session
    starts with."""
    if who == "teammate":
        agent.credentials = agent.credentials_on(add("Build").id)
    call = {"pm": do, "teammate": agent}.get(who) or connect(projects=[], name="no-bot")

    async def talk(client):
        texts = [client.instructions]
        for prompt in (await client.list_prompts()).prompts:
            given = {a.name: "x" for a in prompt.arguments or []}
            texts += [prompt.description, *(a.description for a in prompt.arguments or [])]
            texts += [m.content.text for m in (await client.get_prompt(prompt.name, given)).messages]
        for tool in (await client.list_tools()).tools:
            texts += [tool.description, json.dumps(tool.input_schema)]
        return texts

    texts = over_mcp(call, talk)
    assert len(texts) > 20
    refusals = [v for k, v in vars(errors).items() if k.isupper() and isinstance(v, str)]
    assert len(refusals) > 10
    starts = [text_of("ann.wk", "WK", None), text_of("ann.wk", "WK", 7)]
    for text in [*texts, *refusals, *starts]:
        assert not GONE.search(text), text
        assert not re.search(r"\bthe (owner|person)\b(?! who)", text, re.IGNORECASE), text
