from dataclasses import replace
from datetime import UTC, date, datetime

from orylunex.core.db import Database
from orylunex.tasks.models import Priority, Task, TaskStatus
from orylunex.tasks.repository import TaskRepository

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def make_task(title="Task", **fields):
    return Task(id=None, title=title, created_at=NOW, updated_at=NOW, **fields)


def test_add_assigns_id_and_get_returns_same_data(repo):
    saved = repo.add(
        make_task(
            "Một",
            description="Chi tiết\nnhiều dòng",
            priority=Priority.HIGH,
            due=date(2026, 12, 31),
            tags=["home", "việc"],
        )
    )
    assert saved.id == 1
    assert repo.get(saved.id) == saved


def test_get_missing_returns_none(repo):
    assert repo.get(42) is None


def test_list_is_ordered_by_id(repo):
    for title in ["A", "B", "C"]:
        repo.add(make_task(title))
    assert [t.title for t in repo.list()] == ["A", "B", "C"]


def test_update_persists_changes(repo):
    task = repo.add(make_task("Old", due=date(2026, 12, 31)))
    task = replace(task, title="New", status=TaskStatus.DONE, completed_at=NOW, due=None)
    assert repo.update(task, expected_version=1, content_changed=True) is True
    assert repo.get(task.id).title == "New"
    assert repo.get(task.id).done is True
    assert repo.get(task.id).due is None
    assert repo.get(task.id).version == 2


def test_update_writes_the_text_only_when_told(repo):
    task = replace(repo.add(make_task("Old")), title="New", priority=Priority.HIGH)
    repo.update(task, expected_version=1)
    stored = repo.get(task.id)
    assert (stored.title, stored.priority) == ("Old", Priority.HIGH)


def test_delete_reports_whether_row_existed(repo):
    task = repo.add(make_task())
    assert repo.delete(task.id) is True
    assert repo.delete(task.id) is False
    assert repo.list() == []


def test_ids_are_not_reused_after_delete(repo):
    repo.add(make_task("A"))
    b = repo.add(make_task("B"))
    repo.delete(b.id)
    assert repo.add(make_task("C")).id == 3


def test_data_persists_in_file(tmp_path):
    path = tmp_path / "nested" / "orylunex.db"
    first = Database(path)
    TaskRepository(first).add(make_task("Persisted"))
    first.close()

    second = Database(path)
    assert [t.title for t in TaskRepository(second).list()] == ["Persisted"]
    second.close()
