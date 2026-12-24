"""What a run of a schedule may not do on its own."""

from datetime import UTC, datetime

import pytest

from orylunex.tasks.models import TaskStatus

WEEKLY = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}
DAILY_8AM = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "08:00", "timezone": "UTC"}


def open_run(services, schedule):
    return next(r for r in services.schedule_queries.runs(schedule.id) if r.is_open)


def test_a_run_is_not_filed_in_a_project_on_its_own(services):
    """Its project follows its schedule's: else the next run would come in Home, and deleting the project would leave
    the run active in Home."""
    project = services.projects.add("Ops")
    schedule = services.schedules.add("Report", dict(WEEKLY))
    run = open_run(services, schedule)
    with pytest.raises(ValueError, match="project_id of a run is set by its schedule"):
        services.tasks.update(run.id, project_id=project.id)
    with pytest.raises(ValueError, match="project_id of a run is set by its schedule"):
        services.bulk_tasks.update([(run.id, run.version)], {"project_id": project.id})
    assert services.tasks.get(run.id).project_id is None

    services.schedules.update(schedule.id, project_id=project.id)  # the schedule files its runs with it
    services.projects.delete(project.id)
    assert [t.id for t in services.task_queries.tasks] == []


def test_a_run_through_the_api_is_refused_a_project(client):
    project = client.post("/api/projects", json={"name": "Ops"}).json()
    schedule = client.post("/api/schedules", json={"title": "Report", "rule": WEEKLY}).json()
    run = schedule["open_runs"][0]
    res = client.patch(f"/api/tasks/{run['id']}", json={"version": run["version"], "project_id": project["id"]})
    assert res.status_code == 422
    assert client.get(f"/api/tasks/{run['id']}").json()["project_id"] is None


@pytest.fixture
def missed(services, clock):
    """A run of a fixed schedule marked missed: the next one came while it was open."""
    schedule = services.schedules.add("Report", dict(DAILY_8AM))
    for day in (11, 12):
        clock.now = datetime(2026, 12, day, 8, 1, tzinfo=UTC)
        services.schedules.run_due()
    first = services.schedule_queries.runs(schedule.id)[0]
    assert first.status == TaskStatus.MISSED
    return first


@pytest.mark.parametrize("status", [TaskStatus.OPEN, TaskStatus.IN_PROGRESS])
def test_a_missed_run_is_not_reopened(services, missed, status):
    """A schedule that marks its runs missed keeps at most one open run."""
    with pytest.raises(ValueError, match="A missed run can only be done late or skipped"):
        services.tasks.update(missed.id, status=status)
    assert services.tasks.get(missed.id).status == TaskStatus.MISSED


@pytest.mark.parametrize("status", [TaskStatus.DONE, TaskStatus.SKIPPED])
def test_a_missed_run_can_be_done_late_or_skipped(services, missed, status):
    assert services.tasks.update(missed.id, status=status).status == status
