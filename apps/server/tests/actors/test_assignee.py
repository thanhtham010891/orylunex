"""Assigning tasks to actors."""

import pytest

from orylunex.tasks.models import TaskSearch

ME = 1


@pytest.fixture
def bot(services):
    return services.actors.add_agent("dev-bot").actor


def test_a_task_is_assigned_and_the_history_names_both_ends(services, bot):
    task = services.tasks.add("Build", assignee_id=ME)
    updated = services.tasks.update(task.stored_id, assignee_id=bot.id)
    assert updated.assignee_id == bot.id
    events, _ = services.task_queries.history(task.stored_id)
    assert events[0].changes == {
        "assignee": {
            "from": {"id": ME, "name": "Me", "kind": "human"},
            "to": {"id": bot.id, "name": "dev-bot", "kind": "agent"},
        }
    }
    cleared = services.tasks.update(task.stored_id, assignee_id=None)
    assert cleared.assignee_id is None


def test_an_unknown_actor_is_refused(services):
    with pytest.raises(ValueError, match="Actor 99 not found"):
        services.tasks.add("Build", assignee_id=99)
    task = services.tasks.add("Build")
    with pytest.raises(ValueError, match="Actor 99 not found"):
        services.tasks.update(task.stored_id, assignee_id=99)


def test_the_list_filters_by_assignee(services, bot):
    mine = services.tasks.add("Mine", assignee_id=ME)
    theirs = services.tasks.add("Theirs", assignee_id=bot.id)
    nobodys = services.tasks.add("Nobody's")
    q = services.task_queries
    assert [t.id for t in q.query(TaskSearch(assignee=bot.id))] == [theirs.id]
    assert [t.id for t in q.query(TaskSearch(assignee=ME))] == [mine.id]
    assert [t.id for t in q.query(TaskSearch(assignee="none"))] == [nobodys.id]
    assert q.count(TaskSearch(assignee="none")) == 1
    assert q.count(TaskSearch(assignee="NONE")) == 1
    assert [t.id for t in q.query(TaskSearch(assignee="DEV-BOT"))] == [theirs.id]


def test_the_api_assigns_lists_and_filters(client, add_task):
    task = add_task(client, "Build", assignee_id=ME)
    assert task["assignee_id"] == ME
    assert task["assignee"] == {"id": ME, "name": "Me", "kind": "human"}
    other = add_task(client, "Other")
    assert other["assignee"] is None

    assert [t["id"] for t in client.get("/api/tasks?assignee=1").json()] == [task["id"]]
    assert [t["id"] for t in client.get("/api/tasks?assignee=none").json()] == [other["id"]]
    assert [t["id"] for t in client.get("/api/tasks?assignee=ME").json()] == [task["id"]]  # by name
    assert client.get("/api/tasks?assignee=nobody-here").json() == []
    assert client.get("/api/tasks?assignee=1x").status_code == 422

    res = client.patch(f"/api/tasks/{task['id']}", json={"assignee_id": None, "version": task["version"]})
    assert res.status_code == 200
    assert res.json()["assignee"] is None
    res = client.patch(f"/api/tasks/{task['id']}", json={"assignee_id": 42, "version": 2})
    assert res.status_code == 422
    assert "Actor 42 not found" in res.text
