"""Milestones: a point in time that other work leads to."""

from datetime import date

import pytest

from orylunex.dependencies.service import BlockedTaskError
from orylunex.tasks.models import TaskSearch, TaskStatus, TaskType
from orylunex.timeline.api import to_json
from orylunex.timeline.queries import TimelineQueries

RELEASE = date(2026, 12, 31)


@pytest.fixture
def milestone(service):
    return service.add("Release v1", due=RELEASE, type=TaskType.MILESTONE)


def test_create(milestone):
    assert (milestone.type, milestone.due, milestone.start_date) == (TaskType.MILESTONE, RELEASE, None)


@pytest.mark.parametrize(
    "fields, message",
    [
        ({}, "needs a due date"),
        ({"due": RELEASE, "start_date": date(2026, 12, 1)}, "no start date"),
    ],
)
def test_create_refuses_fields_a_milestone_cannot_have(service, fields, message, queries):
    with pytest.raises(ValueError, match=message):
        service.add("Release", type=TaskType.MILESTONE, **fields)
    assert queries.tasks == []


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"due": None}, "needs a due date"),
        ({"start_date": date(2026, 12, 1)}, "no start date"),
    ],
)
def test_update_keeps_the_rules(service, milestone, changes, message):
    with pytest.raises(ValueError, match=message):
        service.update(milestone.id, **changes)
    assert service.get(milestone.id).version == 1


def test_editing_other_fields(service, milestone):
    moved = service.update(milestone.id, title="Release v1.0", due=date(2027, 1, 15), description="Public")
    assert (moved.title, moved.due, moved.type) == ("Release v1.0", date(2027, 1, 15), TaskType.MILESTONE)


def test_reached_when_marked_done_and_cannot_be_skipped(service, milestone):
    assert service.complete(milestone.id).status == TaskStatus.DONE
    with pytest.raises(ValueError):
        service.update(milestone.id, status="skipped")


def test_blocked_by_the_work_leading_to_it(services, service, milestone):
    work = service.add("Finish the docs", due=date(2026, 12, 20))
    services.dependencies.add(milestone.id, work.id)

    with pytest.raises(BlockedTaskError):
        service.complete(milestone.id)
    service.complete(work.id)
    assert service.complete(milestone.id).done


def test_a_milestone_can_block_other_work(services, service, milestone):
    later = service.add("Announce", due=date(2027, 1, 5))
    services.dependencies.add(later.id, milestone.id)
    with pytest.raises(BlockedTaskError):
        service.complete(later.id)


def test_timeline_shows_a_point_that_adds_no_days(services, service, milestone, plans, dependency_repo):
    build = service.add("Build", start_date=date(2026, 12, 21), due=date(2026, 12, 25))
    announce = service.add("Announce", start_date=date(2027, 1, 1), due=date(2027, 1, 2))
    services.dependencies.add(milestone.id, build.id)
    services.dependencies.add(announce.id, milestone.id)

    result = to_json(TimelineQueries(plans, dependency_repo).build())

    point = next(t for t in result["tasks"] if t["id"] == milestone.id)
    assert (point["type"], point["duration_days"], point["start_date"]) == ("milestone", 0, None)
    assert result["critical_path"] == [build.id, milestone.id, announce.id]
    assert result["critical_path_days"] == 5 + 0 + 2


def test_filter_by_type(service, milestone, queries):
    service.add("Normal work")
    assert [t.title for t in queries.query(TaskSearch(types=[TaskType.MILESTONE]))] == ["Release v1"]


# ---------------- API ----------------


def test_api_create_and_filter(client):
    res = client.post("/api/tasks", json={"title": "Release", "type": "milestone", "due": "2026-12-31"})
    assert res.status_code == 201
    assert res.json()["type"] == "milestone"
    client.post("/api/tasks", json={"title": "Work"})

    assert [t["title"] for t in client.get("/api/tasks", params={"type": "milestone"}).json()] == ["Release"]
    assert len(client.get("/api/tasks", params={"type": "normal,milestone"}).json()) == 2


def test_api_type_cannot_change(client):
    task = client.post("/api/tasks", json={"title": "Work"}).json()
    res = client.patch(f"/api/tasks/{task['id']}", json={"type": "milestone", "version": 1})
    assert res.status_code == 422


def test_api_clearing_the_date_is_422(client):
    m = client.post("/api/tasks", json={"title": "Release", "type": "milestone", "due": "2026-12-31"}).json()
    res = client.patch(f"/api/tasks/{m['id']}", json={"due": None, "version": 1})
    assert res.status_code == 422
    assert "due date" in res.json()["detail"]
