from datetime import timedelta

import pytest

from orylunex.schedules.repository import ScheduleRepository
from orylunex.settings.models import DEFAULT_TRASH_RETENTION_DAYS as TRASH_RETENTION_DAYS
from orylunex.tasks.lookup import TaskNotFoundError
from orylunex.tasks.models import TaskSearch
from orylunex.tasks.repository import TaskRepository


def test_delete_moves_task_to_trash(filled_service, clock, queries):
    trashed = filled_service.delete(2)

    assert trashed.deleted_at == clock.now
    assert [t.id for t in queries.tasks] == [1, 3]
    assert [t.id for t in queries.trash()] == [2]


def test_an_expired_task_is_gone_from_the_trash_before_the_purge(filled_service, clock):
    """Expired items disappear from the trash at once."""
    filled_service.delete(1)
    filled_service.delete(2)
    clock.now += timedelta(days=TRASH_RETENTION_DAYS, seconds=1)
    with pytest.raises(TaskNotFoundError):
        filled_service.restore(1)
    with pytest.raises(TaskNotFoundError):
        filled_service.purge(2)
    assert filled_service.purge_expired() == 2


def test_the_expired_trash_is_purged_in_batches(filled_service, clock, monkeypatch):
    """Each batch in its own transaction: a large trash never holds the write lock for long."""
    monkeypatch.setattr("orylunex.tasks.service.PURGE_BATCH", 2)
    for title in ("D", "E"):
        filled_service.add(title)
    for task_id in range(1, 6):
        filled_service.delete(task_id)
    clock.now += timedelta(days=TRASH_RETENTION_DAYS, seconds=1)
    batches = []
    delete_trashed = TaskRepository.delete_trashed

    def counted(self, *args, **kwargs):
        batches.append(delete_trashed(self, *args, **kwargs))
        return batches[-1]

    monkeypatch.setattr(TaskRepository, "delete_trashed", counted)
    assert filled_service.purge_expired() == 5
    assert batches == [2, 2, 1, 0]
    with pytest.raises(TaskNotFoundError):
        filled_service.get(2)


def test_trashed_task_cannot_be_updated_or_deleted_again(filled_service):
    filled_service.delete(1)
    with pytest.raises(TaskNotFoundError):
        filled_service.update(1, title="x")
    with pytest.raises(TaskNotFoundError):
        filled_service.delete(1)


def test_trashed_tasks_are_excluded_from_queries_and_stats(filled_service, queries):
    filled_service.delete(2)
    assert all(t.id != 2 for t in queries.query())
    assert queries.query(TaskSearch(q="prod")) == []
    assert queries.stats()["total"] == 2


def test_restore(filled_service, queries):
    filled_service.delete(1)
    restored = filled_service.restore(1)
    assert restored.deleted_at is None
    assert filled_service.get(1).title == "Write report"
    assert queries.trash() == []


def test_restore_active_task_raises(filled_service):
    with pytest.raises(TaskNotFoundError, match="not in the trash"):
        filled_service.restore(1)


def test_trash_sorted_most_recent_first(filled_service, clock, queries):
    filled_service.delete(1)
    clock.now += timedelta(minutes=1)
    filled_service.delete(3)
    assert [t.id for t in queries.trash()] == [3, 1]


def test_purge_only_works_for_trashed_tasks(filled_service, queries):
    with pytest.raises(TaskNotFoundError):
        filled_service.purge(1)
    filled_service.delete(1)
    filled_service.purge(1)
    assert queries.trash() == []
    with pytest.raises(TaskNotFoundError):
        filled_service.restore(1)


def test_empty_trash(filled_service, queries):
    filled_service.delete(1)
    filled_service.delete(2)
    assert filled_service.empty_trash() == 2
    assert queries.trash() == []
    assert [t.id for t in queries.tasks] == [3]


def test_purge_expired_respects_retention(filled_service, clock, queries):
    filled_service.delete(1)
    clock.now += timedelta(days=TRASH_RETENTION_DAYS - 1)
    filled_service.delete(2)
    assert filled_service.purge_expired() == 0

    clock.now += timedelta(days=1, seconds=1)
    assert filled_service.purge_expired() == 1
    assert [t.id for t in queries.trash()] == [2]


def test_purge_at(filled_service, clock, queries):
    task = filled_service.delete(1)
    assert queries.purge_at(task) == clock.now + timedelta(days=TRASH_RETENTION_DAYS)


def test_delete_project_with_tasks_moves_them_to_trash(service, project_service, queries):
    project = project_service.add("Temp")
    task = service.add("In project", project_id=project.id)

    project_service.delete(project.id)

    [trashed] = queries.trash()
    assert trashed.id == task.id
    assert trashed.project_id is None
    assert service.restore(task.id).project_id is None


DAILY = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "08:00", "timezone": "UTC"}


def test_empty_trash_also_empties_the_schedules(services, filled_service, schedule_queries):
    filled_service.delete(1)
    services.schedules.delete(services.schedules.add("Report", DAILY).id)
    assert filled_service.empty_trash() == 2
    assert schedule_queries.trash() == []


def test_a_failure_while_emptying_the_trash_keeps_the_batches_before_it(
    services, filled_service, queries, schedule_queries, monkeypatch
):
    """Each batch is whole: what it had not reached is still in the trash, and can be restored."""
    filled_service.delete(1)
    services.schedules.delete(services.schedules.add("Report", DAILY).id)

    def fail(*args, **kwargs):
        raise RuntimeError("disk gone")

    monkeypatch.setattr(ScheduleRepository, "delete_trashed", fail)
    with pytest.raises(RuntimeError):
        filled_service.empty_trash()
    assert queries.trash() == []
    [schedule] = schedule_queries.trash()
    assert services.schedules.restore(schedule.id).in_trash is False


def test_the_trash_is_emptied_in_batches_and_other_writers_go_in_between(filled_service, monkeypatch, db):
    """One transaction for the whole trash kept every other write waiting until it ended."""
    monkeypatch.setattr("orylunex.tasks.service.PURGE_BATCH", 1)
    for task_id in (1, 2, 3):
        filled_service.delete(task_id)
    pauses: list[int] = []

    def another_writes(_seconds: float) -> None:
        pauses.append(db._depth)  # 0: outside every transaction
        filled_service.add(f"Written meanwhile {len(pauses)}")

    monkeypatch.setattr("orylunex.core.trash.time.sleep", another_writes)
    assert filled_service.empty_trash() == 3
    assert pauses == [0, 0, 0]


def test_what_is_trashed_while_the_trash_is_emptied_stays_there(
    services, filled_service, queries, schedule_queries, clock, monkeypatch
):
    """Whoever emptied the trash never saw it there."""
    schedule = services.schedules.add("Report", DAILY)
    filled_service.delete(1)

    def trash_more(_seconds: float) -> None:
        clock.now += timedelta(seconds=1)
        filled_service.delete(2)
        services.schedules.delete(schedule.id)

    monkeypatch.setattr("orylunex.core.trash.time.sleep", trash_more)
    assert filled_service.empty_trash() == 1
    assert [t.id for t in queries.trash()] == [2]
    assert [s.id for s in schedule_queries.trash()] == [schedule.id]
