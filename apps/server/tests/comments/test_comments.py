"""Comments on tasks."""

import pytest

from orylunex.actors.models import actor_ref
from orylunex.comments.service import AGENT_MENTION, MAX_COMMENT_LENGTH
from orylunex.core.db import Database
from orylunex.core.errors import NotFoundError
from orylunex.services import build_services


def test_a_comment_is_an_entry_of_the_activity_and_leaves_the_task_alone(services):
    task = services.tasks.add("Build")
    event = services.comments.add(task.stored_id, "  Done the **first** part  ")
    assert (event.type, event.changes, event.actor) == ("commented", {"body": "Done the **first** part"}, None)
    assert services.tasks.get(task.stored_id).version == task.version
    comments, count = services.comments.newest(task.stored_id, 5)
    assert ([c.id for c in comments], count) == ([event.id], 1)


def test_the_newest_comments_come_first_and_other_events_are_left_out(services):
    task = services.tasks.add("Build")
    first = services.comments.add(task.stored_id, "one")
    services.tasks.update(task.stored_id, title="Build it")
    second = services.comments.add(task.stored_id, "two")
    comments, count = services.comments.newest(task.stored_id, 1)
    assert ([c.id for c in comments], count) == ([second.id], 2)
    assert first.id < second.id


def test_a_comment_of_an_agent_names_it(db, tmp_path, clock, services):
    bot = services.actors.add_agent("qa-bot").actor
    as_bot = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(bot))
    task = services.tasks.add("Build")
    as_bot.comments.add(task.stored_id, "Found a bug")
    [comment], _ = services.comments.newest(task.stored_id, 5)
    assert comment.actor == {"id": bot.id, "name": "qa-bot", "kind": "agent"}
    assert comment.via == "assistant"


@pytest.mark.parametrize("body", ["", "   ", "x" * (MAX_COMMENT_LENGTH + 1)])
def test_an_empty_or_long_comment_is_refused(services, body):
    task = services.tasks.add("Build")
    with pytest.raises(ValueError, match="A comment"):
        services.comments.add(task.stored_id, body)


def test_a_trashed_task_takes_no_comment(services):
    task = services.tasks.add("Build")
    services.tasks.delete(task.stored_id)
    with pytest.raises(NotFoundError):
        services.comments.add(task.stored_id, "late")


def test_the_api_adds_a_comment(client, add_task):
    task = add_task(client, "Build")
    res = client.post(f"/api/tasks/{task['id']}/comments", json={"body": "Looks good"})
    assert res.status_code == 201, res.text
    assert res.json()["type"] == "commented"
    assert res.json()["changes"] == {"body": "Looks good"}
    assert res.json()["actor"] == {"id": 1, "name": "Me", "kind": "human"}  # who is signed in
    history = client.get(f"/api/tasks/{task['id']}/history").json()
    assert [e["type"] for e in history] == ["commented", "created"]
    assert client.get(f"/api/tasks/{task['id']}").json()["version"] == 1

    assert client.post(f"/api/tasks/{task['id']}/comments", json={"body": " "}).status_code == 422
    assert client.post(f"/api/tasks/{task['id']}/comments", json={"body": 1}).status_code == 422
    assert client.post("/api/tasks/999/comments", json={"body": "x"}).status_code == 404


def test_the_history_is_read_as_a_conversation_and_as_changes(client, add_task, tmp_path, clock):
    """The task page shows the comments, questions and answers apart from the changes of the task."""
    task = add_task(client, "Build")
    client.post(f"/api/tasks/{task['id']}/comments", json={"body": "Hi"})
    client.patch(f"/api/tasks/{task['id']}", json={"version": task["version"], "title": "Build it"})
    db = Database(tmp_path / "orylunex.db")  # an agent asks through its own connection
    try:
        question = build_services(db, tmp_path / "files", clock=clock).questions.ask(task["id"], "Why?")
    finally:
        db.close()
    client.post(f"/api/questions/{question.id}/answer", json={"answer": "Because"})

    def types(**params):
        res = client.get(f"/api/tasks/{task['id']}/history", params=params)
        assert res.status_code == 200, res.text
        return [e["type"] for e in res.json()], res.headers["X-Total-Count"]

    assert types(part="conversation") == (["answered", "asked", "commented"], "3")
    assert types(part="changes") == (["updated", "created"], "2")
    assert types()[1] == "5"
    assert types(part="story") == (["answered", "asked", "commented", "created"], "4")  # not the edit of its title
    version = client.get(f"/api/tasks/{task['id']}").json()["version"]
    client.patch(f"/api/tasks/{task['id']}", json={"version": version, "status": "in_progress"})
    assert types(part="story", limit=1) == (["updated"], "5")
    assert types(part="conversation", limit=1, offset=1) == (["asked"], "3")
    assert client.get(f"/api/tasks/{task['id']}/history", params={"part": "comments"}).status_code == 422


def test_an_agent_mention_is_at_and_ascii_digits_as_a_word_of_its_own():
    """The same rule as the web UI's (apps/web/src/shared/lib/mentions.ts)."""
    assert AGENT_MENTION.findall("@7 hi, (@8), @9! cc @10.") == ["7", "8", "9", "10"]
    assert AGENT_MENTION.findall("me@7 v1.@7 /@7 -@7 @@7 #12@7 @7-b @7x @1234567890 @\u0663 @07 @0") == []
