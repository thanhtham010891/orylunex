"""Questions to the person."""

import pytest

from orylunex.actors.models import actor_ref
from orylunex.core.db import Database
from orylunex.core.errors import NotFoundError
from orylunex.questions.models import MAX_QUESTION_LENGTH
from orylunex.questions.service import MAX_WAITING, MAX_WAITING_PER_ASKER, AlreadyAnsweredError
from orylunex.services import build_services


@pytest.fixture
def as_bot(db, tmp_path, clock, services):
    bot = services.actors.add_agent("qa-bot").actor
    return build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(bot))


def test_a_question_waits_until_it_is_answered_once(services, as_bot):
    task = services.tasks.add("Build")
    asked = as_bot.questions.ask(task.stored_id, "  Which one?  ")
    assert (asked.question, asked.answer, asked.asked_by["name"]) == ("Which one?", None, "qa-bot")
    assert [q.id for q in services.questions.waiting(10)] == [asked.id]
    assert services.questions.count_waiting() == 1

    answered = services.questions.answer(asked.id, "This one")
    assert (answered.answer, answered.answered_at is not None) == ("This one", True)
    assert services.questions.waiting(10) == []
    with pytest.raises(AlreadyAnsweredError):
        services.questions.answer(asked.id, "Again")

    events, _ = services.task_queries.history(task.stored_id)
    assert [(e.type, e.actor and e.actor["name"]) for e in events] == [
        ("answered", "Me"),  # nobody signed in here: the first admin
        ("asked", "qa-bot"),
        ("created", "Me"),
    ]
    assert events[0].changes == {"question_id": asked.id, "question": "Which one?", "answer": "This one"}


def test_the_oldest_question_comes_first_and_trashed_tasks_are_left_out(services, as_bot):
    first, second = services.tasks.add("A"), services.tasks.add("B")
    one = as_bot.questions.ask(first.stored_id, "One?")
    two = as_bot.questions.ask(second.stored_id, "Two?")
    assert [q.id for q in services.questions.waiting(10)] == [one.id, two.id]
    services.tasks.delete(first.stored_id)
    assert [q.id for q in services.questions.waiting(10)] == [two.id]
    assert services.questions.count_waiting() == 1
    with pytest.raises(NotFoundError):
        services.questions.answer(one.id, "late")


@pytest.mark.parametrize("text", ["", "  ", "x" * (MAX_QUESTION_LENGTH + 1)])
def test_an_empty_or_long_question_is_refused(services, text):
    task = services.tasks.add("Build")
    with pytest.raises(ValueError, match="A question"):
        services.questions.ask(task.stored_id, text)


def test_an_unknown_question_is_not_found(services):
    with pytest.raises(NotFoundError):
        services.questions.answer(99, "x")


def test_there_is_a_limit_of_waiting_questions(services, monkeypatch):
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING", 2)
    task = services.tasks.add("Build")
    services.questions.ask(task.stored_id, "1?")
    services.questions.ask(task.stored_id, "2?")
    with pytest.raises(ValueError, match="2 questions already wait"):
        services.questions.ask(task.stored_id, "3?")
    assert MAX_WAITING == 1_000


def test_one_asker_cannot_take_every_place_in_the_list(services, as_bot, monkeypatch):
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING_PER_ASKER", 2)
    task = services.tasks.add("Build")
    as_bot.questions.ask(task.stored_id, "1?")
    as_bot.questions.ask(task.stored_id, "2?")
    with pytest.raises(ValueError, match="You already have 2 questions waiting"):
        as_bot.questions.ask(task.stored_id, "3?")
    assert services.questions.ask(task.stored_id, "Another asker?").asked_by is None
    assert MAX_WAITING_PER_ASKER == 20


def test_restoring_a_task_never_puts_more_questions_in_wait_than_the_limits(services, as_bot, monkeypatch):
    """The questions of a task in the trash come back with it: they still count, so a restore is never refused."""
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING_PER_ASKER", 2)
    monkeypatch.setattr("orylunex.questions.service.MAX_WAITING", 3)
    first, second = services.tasks.add("First"), services.tasks.add("Second")
    as_bot.questions.ask(first.stored_id, "1?")
    as_bot.questions.ask(first.stored_id, "2?")
    services.tasks.delete(first.stored_id)
    with pytest.raises(ValueError, match="You already have 2 questions waiting"):
        as_bot.questions.ask(second.stored_id, "3?")
    services.questions.ask(second.stored_id, "Another asker?")
    with pytest.raises(ValueError, match="3 questions already wait"):
        services.questions.ask(second.stored_id, "One more?")
    services.tasks.restore(first.stored_id)
    assert services.questions.count_waiting() == 3


def test_the_api_lists_and_answers(client, add_task, tmp_path, clock):
    task = add_task(client, "Build")
    db = Database(tmp_path / "orylunex.db")  # the app's file: an agent asks through its own connection
    try:
        question_id = build_services(db, tmp_path / "files", clock=clock).questions.ask(task["id"], "Why?").id
    finally:
        db.close()
    client.post(f"/api/tasks/{task['id']}/attachments", files={"file": ("plan.md", b"1. Build", "text/markdown")})

    res = client.get("/api/questions")
    assert (res.status_code, res.headers["X-Total-Count"]) == (200, "1")
    assert res.json() == [
        {
            "id": question_id,
            "task": {"id": task["id"], "title": "Build", "attachments": 1},
            "asked_by": None,
            "question": "Why?",
            "asked_at": clock.now.isoformat(),
            "answer": None,
            "answered_at": None,
            "asked_first": None,
            "answered_by": None,
        }
    ]
    res = client.post(f"/api/questions/{question_id}/answer", json={"answer": "Because"})
    assert (res.status_code, res.json()["answer"]) == (200, "Because")
    assert client.post(f"/api/questions/{question_id}/answer", json={"answer": "x"}).status_code == 409
    assert client.post(f"/api/questions/{question_id}/answer", json={"answer": " "}).status_code == 422
    assert client.post("/api/questions/99/answer", json={"answer": "x"}).status_code == 404
    assert client.get("/api/questions").headers["X-Total-Count"] == "0"
    assert [e["type"] for e in client.get(f"/api/tasks/{task['id']}/history").json()] == [
        "answered",
        "attachment_added",
        "asked",
        "created",
    ]


def test_the_waiting_questions_of_one_project_or_of_home(client, tmp_path, clock):
    db = Database(tmp_path / "orylunex.db")  # the app's database: the agent works through its own connection
    try:
        base = build_services(db, tmp_path / "files", clock=clock)
        bot = base.actors.add_agent("qa-bot").actor
        as_bot = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(bot))
        project = base.projects.add("Website")
        inside = as_bot.questions.ask(base.tasks.add("Inside", project_id=project.id).stored_id, "Which one?")
        home = as_bot.questions.ask(base.tasks.add("At home").stored_id, "When?")
    finally:
        db.close()

    def waiting(project):
        res = client.get("/api/questions", params={"project": project} if project else {})
        assert res.status_code == 200
        return [q["id"] for q in res.json()], res.headers["X-Total-Count"]

    assert waiting(None) == ([inside.id, home.id], "2")
    assert waiting(project.id) == ([inside.id], "1")
    assert waiting("none") == ([home.id], "1")
    assert client.get("/api/questions", params={"project": "web"}).status_code == 422
