"""Pending until a date: a pending task returns by itself to the status it left."""

from datetime import UTC, date, datetime, timedelta

import pytest

from orylunex.tasks.models import TaskStatus

TODAY = date(2026, 12, 10)  # the clock fixture's date, in UTC
# The app of the API tests runs on the real clock: a resume date it always takes as after today (DueDate allows it).
LATER = "2100-12-31"
FIVE = [
    {"name": "To do", "color": "slate", "category": "open"},
    {"name": "Doing", "color": "blue", "category": "in_progress"},
    {"name": "Review", "color": "violet", "category": "in_progress"},
    {"name": "On hold", "color": "amber", "category": "pending"},
    {"name": "Done", "color": "green", "category": "done"},
]


def _statuses(services, project):
    return {s.name: s for s in services.projects.statuses(project.id)}


def test_entering_pending_keeps_the_status_left_and_a_later_day(service, queries):
    task = service.add("Wait for the customer")
    service.update(task.id, status="in_progress")
    waiting = service.update(task.id, status="pending", resume_on=date(2026, 12, 20))
    assert (waiting.resume_on, waiting.resume_status) == (date(2026, 12, 20), TaskStatus.IN_PROGRESS)
    assert waiting.to_dict()["resume_on"] == "2026-12-20"
    events, _ = queries.history(task.id)
    assert events[0].changes == {
        "status": {"from": "in_progress", "to": "pending"},
        "resume_on": {"from": None, "to": "2026-12-20"},
    }


@pytest.mark.parametrize("day", [TODAY, TODAY - timedelta(days=1)])
def test_the_resume_date_is_after_today(service, day):
    task = service.add("T")
    with pytest.raises(ValueError, match="after today"):
        service.update(task.id, status="pending", resume_on=day)
    assert service.get(task.id).status == TaskStatus.OPEN


def test_only_a_pending_task_has_a_resume_date(service):
    task = service.add("T")
    with pytest.raises(ValueError, match="Only a pending task"):
        service.update(task.id, resume_on=date(2026, 12, 20))
    with pytest.raises(ValueError, match="Only a pending task"):
        service.update(task.id, status="in_progress", resume_on=date(2026, 12, 20))


def test_leaving_pending_clears_the_resume_date(service, queries):
    task = service.add("T")
    service.update(task.id, status="pending", resume_on=date(2026, 12, 20))
    back = service.update(task.id, status="open")
    assert (back.resume_on, back.resume_status, back.resume_status_id) == (None, None, None)
    events, _ = queries.history(task.id)
    assert events[0].changes == {"status": {"from": "pending", "to": "open"}}


def test_the_date_can_be_set_changed_and_cleared_while_pending(service):
    task = service.add("T")
    service.update(task.id, status="in_progress")
    service.update(task.id, status="pending")
    assert service.update(task.id, resume_on=date(2026, 12, 15)).resume_on == date(2026, 12, 15)
    cleared = service.update(task.id, resume_on=None)
    assert cleared.resume_on is None
    assert cleared.resume_status == TaskStatus.IN_PROGRESS  # the status left is still kept


def test_the_stored_resume_date_sent_back_unchanged_is_not_checked_again(service, clock):
    """A client sending every field back, the day the task resumes (before the scheduler's pass), edits fine."""
    task = service.add("T")
    service.update(task.id, status="pending", resume_on=date(2026, 12, 11))
    clock.now += timedelta(days=1)
    edited = service.update(task.id, title="T2", resume_on=date(2026, 12, 11))
    assert (edited.title, edited.resume_on) == ("T2", date(2026, 12, 11))
    with pytest.raises(ValueError, match="after today"):
        service.update(task.id, resume_on=date(2026, 12, 9))


def test_resumes_on_its_day_to_the_project_status_it_left(services, clock, queries):
    tasks, projects = services.tasks, services.projects
    project = projects.add("Work")
    project = projects.set_statuses(project.id, project.version, FIVE)
    statuses = _statuses(services, project)
    task = tasks.add("T", project_id=project.id)
    tasks.update(task.id, status_id=statuses["Review"].id)
    waiting = tasks.update(task.id, status="pending", resume_on=date(2026, 12, 12))
    assert waiting.resume_status_id == statuses["Review"].id

    clock.now += timedelta(days=1)
    assert tasks.resume_due() == 0
    assert tasks.get(task.id).status == TaskStatus.PENDING

    clock.now += timedelta(days=1)
    assert tasks.resume_due() == 1
    back = tasks.get(task.id)
    assert (back.status, back.status_id, back.resume_on, back.resume_status) == (
        TaskStatus.IN_PROGRESS,
        statuses["Review"].id,
        None,
        None,
    )
    assert back.version == waiting.version + 1
    events, _ = queries.history(task.id)
    assert events[0].type == "updated"
    assert events[0].changes == {
        "resumed": True,
        "status": {"from": "pending", "to": "in_progress"},
        "status_name": {
            "from": {"id": statuses["On hold"].id, "name": "On hold"},
            "to": {"id": statuses["Review"].id, "name": "Review"},
        },
    }
    assert tasks.resume_due() == 0  # once only


def test_resumes_at_the_start_of_the_org_day(services, clock):
    services.settings.update(services.settings.get().version, timezone="Asia/Ho_Chi_Minh")
    task = services.tasks.add("T")
    services.tasks.update(task.id, status="pending", resume_on=date(2026, 12, 11))
    clock.now = datetime(2026, 12, 10, 16, 59, tzinfo=UTC)  # 23:59 on the 10th in Hanoi
    assert services.tasks.resume_due() == 0
    clock.now = datetime(2026, 12, 10, 17, 0, tzinfo=UTC)  # midnight on the 11th
    assert services.tasks.resume_due() == 1


def test_a_deleted_status_hands_over_to_the_one_taking_its_tasks(services, clock):
    tasks, projects = services.tasks, services.projects
    project = projects.add("Work")
    project = projects.set_statuses(project.id, project.version, FIVE)
    statuses = _statuses(services, project)
    task = tasks.add("T", project_id=project.id)
    tasks.update(task.id, status_id=statuses["Review"].id)
    tasks.update(task.id, status="pending", resume_on=date(2026, 12, 11))
    keep = [s for s in projects.statuses(project.id) if s.name != "Review"]
    projects.set_statuses(
        project.id,
        projects.get(project.id).version,
        [{"id": s.id, "name": s.name, "color": s.color, "category": s.category} for s in keep],
    )

    clock.now += timedelta(days=1)
    tasks.resume_due()
    assert tasks.get(task.id).status_id == statuses["Doing"].id


def test_a_task_that_was_done_or_inbox_resumes_to_open(services, clock):
    tasks = services.tasks
    project = services.projects.add("Work")
    done = tasks.add("Was done", project_id=project.id)
    tasks.complete(done.id)
    tasks.update(done.id, status="pending", resume_on=date(2026, 12, 11))
    inbox = tasks.add("Inbox")
    tasks.update(inbox.id, status="pending", resume_on=date(2026, 12, 11))

    clock.now += timedelta(days=1)
    assert tasks.resume_due() == 2
    to_do = services.projects.statuses(project.id)[0]
    assert (tasks.get(done.id).status, tasks.get(done.id).status_id) == (TaskStatus.OPEN, to_do.id)
    assert (tasks.get(inbox.id).status, tasks.get(inbox.id).status_id) == (TaskStatus.OPEN, None)


def test_a_task_in_the_trash_resumes_once_restored(services, clock):
    tasks = services.tasks
    task = tasks.add("T")
    tasks.update(task.id, status="pending", resume_on=date(2026, 12, 11))
    tasks.delete(task.id)
    clock.now += timedelta(days=2)
    assert tasks.resume_due() == 0
    tasks.restore(task.id)
    assert tasks.resume_due() == 1
    assert tasks.get(task.id).status == TaskStatus.OPEN


def test_resuming_keeps_the_due_date_and_overdue(service, clock):
    task = service.add("T", due=date(2026, 12, 5))
    service.update(task.id, status="pending", resume_on=date(2026, 12, 11))
    clock.now += timedelta(days=1)
    service.resume_due()
    back = service.get(task.id)
    assert back.due == date(2026, 12, 5) and back.is_overdue(service.today())


def test_api_sets_and_clears_the_resume_date(tmp_path, static_dir):

    from signing import make_app, signed_in

    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir)) as client:
        task = client.post("/api/tasks", json={"title": "T"}).json()
        assert task["resume_on"] is None
        res = client.patch(f"/api/tasks/{task['id']}", json={"version": 1, "status": "pending", "resume_on": LATER})
        assert res.status_code == 200 and res.json()["resume_on"] == LATER
        res = client.patch(f"/api/tasks/{task['id']}", json={"version": 2, "resume_on": "2020-01-01"})
        assert res.status_code == 422
        res = client.patch(f"/api/tasks/{task['id']}", json={"version": 2, "resume_on": None})
        assert res.status_code == 200 and res.json()["resume_on"] is None


def test_a_server_that_was_off_resumes_at_start(tmp_path, static_dir):

    from signing import make_app, signed_in

    path = tmp_path / "orylunex.db"
    with signed_in(make_app(path, static_dir=static_dir)) as client:
        task = client.post("/api/tasks", json={"title": "T"}).json()
        client.patch(f"/api/tasks/{task['id']}", json={"version": 1, "status": "in_progress"})
        client.patch(f"/api/tasks/{task['id']}", json={"version": 2, "status": "pending", "resume_on": LATER})
    # The day passes while the server is off.
    import sqlite3

    conn = sqlite3.connect(path)
    conn.execute("UPDATE tasks SET resume_on = '2020-01-01'")
    conn.commit()
    conn.close()
    with signed_in(make_app(path, static_dir=static_dir)) as client:
        back = client.get(f"/api/tasks/{task['id']}").json()
    assert (back["status"], back["resume_on"]) == ("in_progress", None)


def test_resume_dates_are_caught_up_in_batches_past_a_task_left_for_later(service, clock, monkeypatch):
    """Each batch in its own transaction: many tasks due on one day never hold the write lock for long. A task changed
    meanwhile is left for the next pass, and the batches go on past it rather than reading it again."""
    from orylunex.core.errors import VersionConflictError
    from orylunex.tasks.repository import TaskRepository
    from orylunex.tasks.service import TaskService

    monkeypatch.setattr("orylunex.tasks.service.RESUME_BATCH", 2)
    ids = [service.add(f"T{n}").id for n in range(5)]
    for task_id in ids:
        service.update(task_id, status="pending", resume_on=TODAY + timedelta(days=1))
    clock.now += timedelta(days=1)
    batches, to_resume, write = [], TaskRepository.to_resume, TaskService._write

    def counted(self, *args, **kwargs):
        found = to_resume(self, *args, **kwargs)
        batches.append([t.id for t in found])
        return found

    def changed_meanwhile(self, before, after, events):
        if before.id == ids[1]:
            raise VersionConflictError("changed by someone else", current=before)
        return write(self, before, after, events)

    monkeypatch.setattr(TaskRepository, "to_resume", counted)
    monkeypatch.setattr(TaskService, "_write", changed_meanwhile)
    assert service.resume_due() == 4
    assert batches == [ids[:2], ids[2:4], ids[4:]]
    assert [service.get(i).status for i in ids] == [TaskStatus.OPEN, TaskStatus.PENDING, *[TaskStatus.OPEN] * 3]


def test_a_long_pass_lets_other_processes_write(service, clock, db, monkeypatch):
    monkeypatch.setattr("orylunex.tasks.service.RESUME_BATCH", 1)
    for n in range(4):
        task = service.add(f"T{n}")
        service.update(task.id, status="pending", resume_on=TODAY + timedelta(days=1))
    clock.now += timedelta(days=1)
    pauses, now, resume = [], [0.0], service._resume

    def slow(task):
        now[0] += 0.25
        return resume(task)

    monkeypatch.setattr("orylunex.core.busy.time.sleep", lambda _seconds: pauses.append(db._depth))
    monkeypatch.setattr("orylunex.core.busy.time.monotonic", lambda: now[0])
    monkeypatch.setattr(service, "_resume", slow)
    assert service.resume_due() == 4
    assert pauses == [0, 0]  # after each 0.5 seconds, outside every transaction
