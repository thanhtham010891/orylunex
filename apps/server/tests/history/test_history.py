from datetime import date, timedelta

import pytest

from orylunex.core.errors import VersionConflictError
from orylunex.history.models import MAX_HISTORY_PAGE
from orylunex.services import build_services
from orylunex.tasks.lookup import TaskNotFoundError
from orylunex.tasks.models import Priority


def events(queries, task_id):
    """(type, changes) pairs, oldest first."""
    items, _ = queries.history(task_id, limit=MAX_HISTORY_PAGE)
    return [(e.type, e.changes) for e in reversed(items)]


# ---------------- optimistic locking ----------------


def test_new_task_starts_at_version_1(service):
    assert service.add("A").version == 1


def test_update_increments_version(service):
    task = service.add("A")
    assert service.update(task.id, expected_version=1, title="B").version == 2
    assert service.get(task.id).version == 2


def test_update_with_outdated_version_is_refused(service):
    task = service.add("A")
    service.update(task.id, expected_version=1, title="Theirs")

    with pytest.raises(VersionConflictError) as err:
        service.update(task.id, expected_version=1, title="Mine")

    assert err.value.current.title == "Theirs"
    assert err.value.current.version == 2
    assert service.get(task.id).title == "Theirs"


def test_update_without_expected_version_skips_the_check(service):
    task = service.add("A")
    service.update(task.id, title="B")
    assert service.update(task.id, title="C").version == 3


def test_noop_update_keeps_version_and_logs_nothing(service, clock, queries):
    task = service.add("Same", Priority.HIGH, tags=["x"])
    clock.now += timedelta(hours=1)

    result = service.update(task.id, expected_version=1, title="  Same ", priority="high", tags=["x"])

    assert result.version == 1
    assert result.updated_at == task.updated_at
    assert [t for t, _ in events(queries, task.id)] == ["created"]


def test_invalid_update_does_not_bump_version(service):
    task = service.add("A")
    with pytest.raises(ValueError):
        service.update(task.id, expected_version=1, title="B", tags=["has space"])
    assert service.get(task.id).version == 1
    assert service.get(task.id).title == "A"


def test_trash_and_restore_bump_version(service):
    task = service.add("A")
    assert service.delete(task.id).version == 2
    assert service.restore(task.id).version == 3


def test_project_update_conflict(project_service):
    project = project_service.add("P")
    assert project_service.update(project.id, expected_version=1, name="Q").version == 2

    with pytest.raises(VersionConflictError) as err:
        project_service.update(project.id, expected_version=1, color="red")

    assert err.value.current.name == "Q"
    assert project_service.get(project.id).color == "indigo"


def test_project_noop_update_keeps_version(project_service):
    project = project_service.add("P", color="red")
    assert project_service.update(project.id, expected_version=1, name="P", color="red").version == 1


# ---------------- history ----------------


def test_created_event(service, queries):
    task = service.add("Write docs")
    assert events(queries, task.id) == [("created", {"title": "Write docs"})]


def test_update_records_from_and_to(service, project_service, queries):
    project = project_service.add("Work")
    task = service.add("A", Priority.LOW, due=date(2030, 1, 1), tags=["x"])

    service.update(
        task.id,
        title="B",
        priority="high",
        due=None,
        tags=["x", "y"],
        status="done",
        project_id=project.id,
        description="",  # unchanged: not recorded
    )

    [(kind, changes)] = events(queries, task.id)[1:]
    assert kind == "updated"
    assert changes == {
        "title": {"from": "A", "to": "B"},
        "priority": {"from": "low", "to": "high"},
        "due": {"from": "2030-01-01", "to": None},
        "tags": {"from": ["x"], "to": ["x", "y"]},
        "status": {"from": "open", "to": "done"},
        # Filed in a project, the task gets the project's default status of its new category.
        "status_name": {"from": None, "to": {"id": project_service.statuses(project.id)[-1].id, "name": "Done"}},
        "project": {"from": None, "to": {"id": project.id, "name": "Work"}},
    }


def test_complete_and_reopen_are_recorded(service, queries):
    task = service.add("A")
    service.complete(task.id)
    service.reopen(task.id)
    assert events(queries, task.id)[1:] == [
        ("updated", {"status": {"from": "open", "to": "done"}}),
        ("updated", {"status": {"from": "done", "to": "open"}}),
    ]


def test_trash_and_restore_are_recorded(service, queries):
    task = service.add("A")
    service.delete(task.id)
    service.restore(task.id)
    assert [t for t, _ in events(queries, task.id)] == ["created", "trashed", "restored"]


def test_history_of_trashed_task_is_not_found(service, queries):
    task = service.add("A")
    service.delete(task.id)
    with pytest.raises(TaskNotFoundError):
        queries.history(task.id)


def test_ticking_a_step_is_an_edit_of_the_description(service, queries):
    """Lists to tick are task lists in the description: a tick is a new version and an `updated` event."""
    task = service.add("A", description="- [ ] One")
    ticked = service.update(task.id, expected_version=1, description="- [x] One")
    assert ticked.version == 2
    assert events(queries, task.id)[-1] == ("updated", {"description": {"from": 9, "to": 9, "ticked": True}})
    with pytest.raises(VersionConflictError):
        service.update(task.id, expected_version=1, description="- [ ] One")


def test_a_description_change_keeps_its_lengths_not_its_text(service, queries):
    """A description can be 50,000 characters and each tick rewrites it: keeping both texts would bloat the history."""
    task = service.add("A", description="x" * 50_000)
    service.update(task.id, expected_version=1, description="")
    service.update(task.id, expected_version=2, description="Short")

    assert events(queries, task.id)[1:] == [
        ("updated", {"description": {"from": 50_000, "to": 0}}),
        ("updated", {"description": {"from": 0, "to": 5}}),
    ]


def test_deleting_project_trashes_its_tasks_with_a_new_version(service, project_service, queries):
    project = project_service.add("Work")
    task = service.add("A", project_id=project.id)

    project_service.delete(project.id)

    assert queries.trash()[0].version == 2
    service.restore(task.id)
    assert events(queries, task.id)[-2] == (
        "trashed",
        {"reason": "project_deleted", "project": {"id": project.id, "name": "Work"}},
    )


def test_deleting_project_with_tasks_records_trash(service, project_service, queries):
    project = project_service.add("Work")
    task = service.add("A", project_id=project.id)
    done = service.add("Old", project_id=project.id)
    service.delete(done.id)  # already in the trash: not touched again

    project_service.delete(project.id)
    service.restore(task.id)

    assert events(queries, task.id)[1:] == [
        ("trashed", {"reason": "project_deleted", "project": {"id": project.id, "name": "Work"}}),
        ("restored", {}),
    ]
    service.restore(done.id)
    assert [t for t, _ in events(queries, done.id)] == ["created", "trashed", "restored"]


def test_history_is_newest_first_and_paginated(service, queries):
    task = service.add("v0")
    for i in range(1, 6):
        service.update(task.id, title=f"v{i}")

    page, total = queries.history(task.id, limit=2, offset=1)

    assert total == 6
    assert [e.changes["title"]["to"] for e in page] == ["v4", "v3"]


@pytest.mark.parametrize("limit, offset", [(0, 0), (MAX_HISTORY_PAGE + 1, 0), (10, -1)])
def test_history_rejects_bad_paging(service, limit, offset, queries):
    task = service.add("A")
    with pytest.raises(ValueError):
        queries.history(task.id, limit=limit, offset=offset)


def test_history_is_removed_with_the_task(service, event_repo):
    task = service.add("A")
    service.delete(task.id)
    service.purge(task.id)
    assert event_repo.count(task.id) == 0


def test_services_of_an_assistant_mark_everything_they_record(db, services, tmp_path):
    theirs = build_services(db, tmp_path / "files", via="assistant")
    task = services.tasks.add("T")
    theirs.tasks.update(task.id, title="Changed")
    schedule = theirs.schedules.add(
        "S", {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}
    )
    theirs.settings.update(week_start=6)
    events, _ = services.task_queries.history(task.id)
    assert [(e.type, e.via) for e in events] == [("updated", "assistant"), ("created", None)]
    events, _ = services.schedule_queries.history(schedule.id)
    assert [e.via for e in events] == ["assistant"]
    assert [r["via"] for r in db.query("SELECT via FROM events WHERE type = 'settings_changed'")] == ["assistant"]
