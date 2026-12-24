"""A task or schedule that belongs to a project stays in it."""

import pytest

WEEKLY = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}


@pytest.fixture
def two_projects(services):
    return services.projects.add("Alpha"), services.projects.add("Beta")


def test_an_inbox_task_can_join_a_project(services, two_projects):
    alpha, _ = two_projects
    task = services.tasks.add("Captured")
    assert services.tasks.update(task.id, project_id=alpha.id).project_id == alpha.id


@pytest.mark.parametrize("target", ["other", "inbox"])
def test_a_project_task_cannot_leave_its_project(services, two_projects, target):
    alpha, beta = two_projects
    task = services.tasks.add("Filed", project_id=alpha.id)
    with pytest.raises(ValueError, match="cannot leave its project"):
        services.tasks.update(task.id, project_id=beta.id if target == "other" else None)
    assert services.tasks.get(task.id).project_id == alpha.id


def test_setting_the_same_project_again_is_not_a_change(services, two_projects):
    alpha, _ = two_projects
    task = services.tasks.add("Filed", project_id=alpha.id)
    assert services.tasks.update(task.id, project_id=alpha.id).version == task.version


def test_a_schedule_can_join_a_project_once_with_its_open_runs(services, two_projects):
    alpha, beta = two_projects
    schedule = services.schedules.add("Report", dict(WEEKLY))
    moved = services.schedules.update(schedule.id, project_id=alpha.id)
    assert moved.project_id == alpha.id
    assert {r.project_id for r in services.schedule_queries.runs(schedule.id)} == {alpha.id}
    for target in (beta.id, None):
        with pytest.raises(ValueError, match="cannot leave its project"):
            services.schedules.update(schedule.id, project_id=target)


def test_deleting_a_project_trashes_its_tasks_and_restore_puts_them_in_the_inbox(services, two_projects):
    alpha, _ = two_projects
    task = services.tasks.add("Filed", project_id=alpha.id)
    schedule = services.schedules.add("Report", dict(WEEKLY), project_id=alpha.id)
    services.projects.delete(alpha.id)
    assert [t.id for t in services.task_queries.trash()] == [task.id]
    assert [(s.id, s.project_id) for s in services.schedule_queries.trash()] == [(schedule.id, None)]
    restored = services.tasks.restore(task.id)
    assert restored.project_id is None


def test_api_refuses_leaving_a_project_and_has_no_inbox_option_on_delete(client):
    alpha = client.post("/api/projects", json={"name": "Alpha"}).json()
    task = client.post("/api/tasks", json={"title": "Filed", "project_id": alpha["id"]}).json()
    response = client.patch(f"/api/tasks/{task['id']}", json={"version": task["version"], "project_id": None})
    assert response.status_code == 422
    assert "cannot leave its project" in response.json()["detail"]
    assert client.delete(f"/api/projects/{alpha['id']}", params={"tasks": "keep"}).status_code == 422
    assert client.delete(f"/api/projects/{alpha['id']}").status_code == 204
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
