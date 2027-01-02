"""What the agents of a project leave to the people (GET /api/team/left-to-people)."""

from datetime import date

import pytest

from orylunex.actors.models import actor_ref
from orylunex.core.db import Database
from orylunex.services import build_services
from orylunex.tasks.models import TaskType

NOTHING = {"pm": None, "total": 0, "unseen": [], "held": []}


@pytest.fixture
def base(client, tmp_path, clock):
    db = Database(tmp_path / "orylunex.db")
    yield build_services(db, tmp_path / "files", clock=clock)
    db.close()


@pytest.fixture
def pm(base):
    project = base.projects.add("Web", code="WEB")
    return base.actors.add_agent("pm-bot", {project.id: "pm"}).actor


@pytest.fixture
def left(client):
    return lambda: client.get("/api/team/left-to-people?project=1").json()


def test_what_people_wrote_for_nobody_can_be_given_to_the_pm_at_once(client, base, pm, left):
    first, second = (base.tasks.add(title, project_id=1) for title in ("One", "Two"))
    named, called = (base.tasks.add(title, project_id=1) for title in ("Spec", "Called"))
    base.projects.update(1, description=f"Follow #{named.id}")
    base.comments.add(called.id, f"@{pm.id} look")
    base.tasks.add("Mine", project_id=1, assignee_id=1)
    base.tasks.add("Goal", project_id=1, type=TaskType.MILESTONE, due=date(2026, 12, 20))
    base.tasks.complete(base.tasks.add("Done", project_id=1).id)
    base.tasks.delete(base.tasks.add("Gone", project_id=1).id)
    found = left()
    assert found["pm"] == {"id": pm.id, "name": "pm-bot", "kind": "agent"}
    assert (found["total"], [t["title"] for t in found["unseen"]]) == (2, ["Two", "One"])
    one = [client.get(f"/api/team/left-to-people?project=1&task={t.id}").json() for t in (first, named)]
    assert [(f["total"], [t["title"] for t in f["unseen"]]) for f in one] == [(1, ["One"]), (0, [])]
    tasks = [{"id": t["id"], "version": t["version"]} for t in found["unseen"]]
    given = client.post("/api/tasks/bulk", json={"tasks": tasks, "changes": {"assignee_id": pm.id}})
    assert {t["id"]: t["assignee"]["id"] for t in given.json()} == {first.id: pm.id, second.id: pm.id}
    assert left()["total"] == 0


def test_a_milestone_of_agents_that_waits_for_people_only_is_named(tmp_path, base, pm, left):
    db = Database(tmp_path / "orylunex.db")
    agents = build_services(db, tmp_path / "files", via="assistant", actor=actor_ref(pm))
    try:
        goal, other = (
            agents.tasks.add(title, project_id=1, type=TaskType.MILESTONE, due=date(2026, 12, day))
            for title, day in (("Beta", 20), ("Release", 21))
        )
        built = agents.tasks.add("Build", project_id=1, assignee_id=pm.id)
    finally:
        db.close()
    theirs = base.tasks.add("Write the texts", project_id=1, assignee_id=1)
    own = base.tasks.add("Of a person", project_id=1, type=TaskType.MILESTONE, due=date(2026, 12, 22))
    alone = base.tasks.add("Alone", project_id=1, assignee_id=1)
    for task, blocker in ((goal, theirs), (goal, built), (other, base.tasks.add("Ship", project_id=1)), (own, alone)):
        base.dependencies.add(task.id, blocker.id)
    assert [h["milestone"]["title"] for h in left()["held"]] == ["Release"]
    # One that waits for a person's task is no more to do for an agent than that one is; and that one may lead to two.
    base.dependencies.add(built.id, alone.id)
    base.dependencies.add(other.id, theirs.id)
    assert {h["milestone"]["title"]: [t["title"] for t in h["tasks"]] for h in left()["held"]} == {
        "Beta": ["Write the texts", "Alone"],
        "Release": ["Write the texts", "Ship"],
    }
    base.dependencies.remove(other.id, theirs.id)
    base.tasks.complete(alone.id)
    base.tasks.complete(built.id)
    held = left()["held"]
    assert [(h["milestone"]["title"], [t["title"] for t in h["tasks"]]) for h in held] == [
        ("Beta", ["Write the texts"]),
        ("Release", ["Ship"]),
    ]


def test_without_an_active_pm_nothing_is_left_to_the_people(client, base, pm, left):
    base.tasks.add("One", project_id=1)
    base.actors.set_disabled(pm.public_id, disabled=True)
    assert left() == NOTHING
    assert client.get("/api/team/left-to-people?project=9").status_code == 404
