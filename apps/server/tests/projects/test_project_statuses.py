"""Custom statuses of a project."""

import unicodedata

import pytest

from orylunex.core.errors import VersionConflictError
from orylunex.core.sqlfuncs import count_queries
from orylunex.dependencies.service import BlockedTaskError
from orylunex.tasks.models import TaskSearch, TaskStatus, TaskType

WEEKLY = {"trigger": "after_completion", "frequency": "weekly", "starts_on": "2026-12-07"}


def names(statuses):
    return [(s.name, s.category) for s in statuses]


def plain(statuses, **extra):
    """The editable form of statuses, as the editor sends them back."""
    return [{"id": s.id, "name": s.name, "color": s.color, "category": s.category} for s in statuses] + list(
        extra.get("add", [])
    )


@pytest.fixture
def projects(services):
    return services.projects


@pytest.fixture
def tasks(services):
    return services.tasks


@pytest.fixture
def dev(projects):
    """A project with Review and Testing in progress, and Waiting for customer pending."""
    project = projects.add("Dev")
    statuses = projects.statuses(project.id)
    return projects.set_statuses(
        project.id,
        project.version,
        plain(
            statuses,
            add=[
                {"name": "Review", "color": "violet", "category": "in_progress"},
                {"name": "Testing", "color": "teal", "category": "in_progress"},
                {"name": "Waiting for customer", "color": "orange", "category": "pending"},
            ],
        ),
    )


def status(projects, project, name):
    (found,) = [s for s in projects.statuses(project.id) if s.name == name]
    return found


# ---------------- statuses of a project ----------------


def test_a_new_project_has_the_four_defaults(projects):
    project = projects.add("Fresh")
    assert names(projects.statuses(project.id)) == [
        ("To do", "open"),
        ("In progress", "in_progress"),
        ("On hold", "pending"),
        ("Done", "done"),
    ]


def test_statuses_are_grouped_by_category_in_the_order_given(projects):
    project = projects.add("P")
    current = projects.statuses(project.id)
    # Sent out of category order: the list comes back grouped, keeping the order inside each category.
    sent = [
        plain(current)[3],
        {"name": "Released", "color": "green", "category": "done"},
        {"name": "Backlog", "color": "slate", "category": "open"},
        *plain(current)[:3],
    ]
    updated = projects.set_statuses(project.id, project.version, sent)
    assert updated.version == project.version + 1
    assert names(projects.statuses(project.id)) == [
        ("Backlog", "open"),
        ("To do", "open"),
        ("In progress", "in_progress"),
        ("On hold", "pending"),
        ("Done", "done"),
        ("Released", "done"),
    ]


def test_renaming_and_swapping_names_keeps_ids(projects):
    project = projects.add("P")
    todo, doing, hold, done = projects.statuses(project.id)
    sent = plain([todo, doing, hold, done])
    sent[0]["name"], sent[1]["name"] = "In progress", "To do"
    projects.set_statuses(project.id, project.version, sent)
    after = projects.statuses(project.id)
    assert [(s.id, s.name) for s in after[:2]] == [(todo.id, "In progress"), (doing.id, "To do")]


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda s: s[:3], "at least one status"),  # no done status left
        (lambda s: s + [{"name": f"S{i}", "color": "red", "category": "open"} for i in range(9)], "at most 12"),
        (lambda s: [*s, {"name": "to DO", "color": "red", "category": "open"}], "unique"),
        (
            lambda s: [
                *s,
                {"name": unicodedata.normalize("NFC", "Chờ"), "color": "red", "category": "open"},
                {"name": unicodedata.normalize("NFD", "chờ"), "color": "red", "category": "open"},
            ],
            "unique",
        ),
        (lambda s: [{**s[0], "id": 999}, *s[1:]], "not a status of this project"),
        (lambda s: [{**s[0], "category": "done"}, *s[1:]], "cannot change"),
        (lambda s: [{**s[0], "name": " "}, *s[1:]], "Name"),
        (lambda s: [{**s[0], "name": "x" * 31}, *s[1:]], "Name"),
        (lambda s: [{**s[0], "color": "black"}, *s[1:]], "Color"),
        (lambda s: [{**s[0], "category": "missed"}, *s[1:]], "Category"),
        (lambda s: [*s, s[0]], "twice"),
    ],
)
def test_invalid_status_lists_are_refused(projects, change, message):
    project = projects.add("P")
    with pytest.raises(ValueError, match=message):
        projects.set_statuses(project.id, project.version, change(plain(projects.statuses(project.id))))


def test_an_id_of_another_project_is_refused(projects):
    a, b = projects.add("A"), projects.add("B")
    sent = plain(projects.statuses(a.id))
    sent[0]["id"] = projects.statuses(b.id)[0].id
    with pytest.raises(ValueError, match="not a status of this project"):
        projects.set_statuses(a.id, a.version, sent)


def test_an_outdated_version_is_refused(projects):
    project = projects.add("P")
    with pytest.raises(VersionConflictError):
        projects.set_statuses(project.id, project.version + 1, plain(projects.statuses(project.id)))


def test_sending_the_same_list_changes_nothing(projects):
    project = projects.add("P")
    assert projects.set_statuses(project.id, project.version, plain(projects.statuses(project.id))).version == 1


# ---------------- tasks ----------------


def test_a_project_task_starts_in_the_default_open_status(projects, tasks, dev):
    task = tasks.add("Login page", project_id=dev.id)
    assert task.status_id == status(projects, dev, "To do").id
    assert tasks.add("Inbox task").status_id is None


def test_moving_inside_a_category_changes_only_the_status_id(projects, tasks, dev, queries):
    task = tasks.add("Login page", project_id=dev.id)
    started = tasks.update(task.id, status_id=status(projects, dev, "Review").id)
    assert started.status == TaskStatus.IN_PROGRESS
    testing = tasks.update(task.id, status_id=status(projects, dev, "Testing").id)
    assert (testing.status, testing.completed_at) == (TaskStatus.IN_PROGRESS, None)
    events, _ = queries.history(task.id)
    assert events[0].changes == {
        "status_name": {
            "from": {"id": started.status_id, "name": "Review"},
            "to": {"id": testing.status_id, "name": "Testing"},
        },
    }
    assert events[1].changes == {
        "status": {"from": "open", "to": "in_progress"},
        "status_name": {
            "from": {"id": task.status_id, "name": "To do"},
            "to": {"id": started.status_id, "name": "Review"},
        },
    }


def test_a_category_alone_picks_the_default_status_of_that_category(projects, tasks, dev):
    task = tasks.add("Login page", project_id=dev.id)
    assert tasks.update(task.id, status="in_progress").status_id == status(projects, dev, "In progress").id
    tasks.update(task.id, status_id=status(projects, dev, "Testing").id)
    # The same category again keeps the chosen status.
    assert tasks.update(task.id, status="in_progress").status_id == status(projects, dev, "Testing").id
    assert tasks.complete(task.id).status_id == status(projects, dev, "Done").id


def test_status_and_status_id_must_agree(projects, tasks, dev):
    task = tasks.add("Login page", project_id=dev.id)
    with pytest.raises(ValueError, match="do not agree"):
        tasks.update(task.id, status="done", status_id=status(projects, dev, "Review").id)
    same = tasks.update(task.id, status="in_progress", status_id=status(projects, dev, "Review").id)
    assert same.status == TaskStatus.IN_PROGRESS


def test_a_status_of_another_project_or_for_an_inbox_task_is_refused(projects, tasks, dev):
    other = projects.add("Other")
    task = tasks.add("Login page", project_id=dev.id)
    with pytest.raises(ValueError, match="not a status of the task's project"):
        tasks.update(task.id, status_id=projects.statuses(other.id)[1].id)
    inbox = tasks.add("Inbox task")
    with pytest.raises(ValueError, match="not a status of the task's project"):
        tasks.update(inbox.id, status_id=status(projects, dev, "Review").id)


def test_the_rules_of_the_category_still_apply(services, projects, tasks, dev):
    a, b = tasks.add("A", project_id=dev.id), tasks.add("B", project_id=dev.id)
    services.dependencies.add(b.id, a.id)
    with pytest.raises(BlockedTaskError):
        tasks.update(b.id, status_id=status(projects, dev, "Done").id)
    milestone = tasks.add("Launch", type=TaskType.MILESTONE, due=a.created_at.date(), project_id=dev.id)
    for name in ("Review", "Waiting for customer"):
        with pytest.raises(ValueError):
            tasks.update(milestone.id, status_id=status(projects, dev, name).id)


def test_an_inbox_task_joining_a_project_gets_the_default_of_its_category(projects, tasks, dev):
    task = tasks.add("Captured")
    tasks.update(task.id, status="pending")
    assert tasks.update(task.id, project_id=dev.id).status_id == status(projects, dev, "On hold").id


def test_runs_follow_the_project_and_missed_or_skipped_have_no_status(services, projects, tasks, dev):
    schedule = services.schedules.add("Report", dict(WEEKLY))
    services.schedules.update(schedule.id, project_id=dev.id)
    (run,) = services.schedule_queries.runs(schedule.id)
    assert run.status_id == status(projects, dev, "To do").id
    assert tasks.update(run.id, status_id=status(projects, dev, "Review").id).status == TaskStatus.IN_PROGRESS
    assert tasks.update(run.id, status="skipped").status_id is None
    (next_run,) = [r for r in services.schedule_queries.runs(schedule.id) if r.is_open]
    assert next_run.status_id == status(projects, dev, "To do").id


def test_a_run_joins_the_project_in_the_default_status_of_its_own_category(services, projects, tasks, dev):
    schedule = services.schedules.add("Report", dict(WEEKLY))
    (run,) = services.schedule_queries.runs(schedule.id)
    tasks.update(run.id, status="in_progress")
    services.schedules.update(schedule.id, project_id=dev.id)
    joined = tasks.get(run.id)
    assert (joined.status, joined.status_id) == (TaskStatus.IN_PROGRESS, status(projects, dev, "In progress").id)


def test_deleting_a_status_moves_its_tasks_within_the_category(projects, tasks, dev, queries):
    review, testing = status(projects, dev, "Review"), status(projects, dev, "Testing")
    task = tasks.add("Login page", project_id=dev.id)
    tasks.update(task.id, status_id=review.id)
    trashed = tasks.add("Old", project_id=dev.id)
    tasks.update(trashed.id, status_id=review.id)
    tasks.delete(trashed.id)
    assert projects.status_usage(dev.id)[review.id] == 2

    project = projects.get(dev.id)
    kept = [
        s
        for s in plain(projects.statuses(dev.id))
        if s["id"] not in (review.id, status(projects, dev, "In progress").id)
    ]
    projects.set_statuses(dev.id, project.version, kept)

    moved = tasks.get(task.id)
    assert (moved.status, moved.status_id, moved.completed_at) == (TaskStatus.IN_PROGRESS, testing.id, None)
    assert moved.version == 3
    events, _ = queries.history(task.id)
    assert events[0].changes == {
        "status_name": {"from": {"id": review.id, "name": "Review"}, "to": {"id": testing.id, "name": "Testing"}}
    }
    assert tasks.restore(trashed.id).status_id == testing.id


def test_deleting_a_status_writes_the_events_of_its_tasks_in_one_statement(projects, tasks, event_repo):
    """As many statements for many tasks as for a few: a large project does not hold the write lock for seconds."""

    def delete_review(size):
        project = projects.add(f"P{size}")
        project = projects.set_statuses(
            project.id,
            project.version,
            plain(
                projects.statuses(project.id), add=[{"name": "Review", "color": "violet", "category": "in_progress"}]
            ),
        )
        review = status(projects, project, "Review")
        ids = [tasks.add(f"T{n}", project_id=project.id).stored_id for n in range(size)]
        for task_id in ids:
            tasks.update(task_id, status_id=review.id)
        kept = [s for s in plain(projects.statuses(project.id)) if s["id"] != review.id]
        with count_queries() as count:
            projects.set_statuses(project.id, project.version, kept)
        return count.statements, ids, review, status(projects, project, "In progress")

    few, *_ = delete_review(2)
    many, ids, review, target = delete_review(30)
    assert many == few
    for task_id in ids:
        assert event_repo.list(task_id, 1)[0].changes == {
            "status_name": {"from": {"id": review.id, "name": "Review"}, "to": {"id": target.id, "name": "In progress"}}
        }


def test_stats_and_filter_by_status(projects, tasks, dev, queries):
    review = status(projects, dev, "Review")
    a = tasks.add("A", project_id=dev.id)
    tasks.add("B", project_id=dev.id)
    tasks.update(a.id, status_id=review.id)
    assert [t.title for t in queries.query(TaskSearch(project=dev.id, status_id=review.id))] == ["A"]
    stats = queries.stats(project=dev.id)
    assert stats["in_progress"] == 1
    assert stats["by_status"] == {review.id: 1, status(projects, dev, "To do").id: 1}
    assert "by_status" not in queries.stats()


# ---------------- API ----------------


def test_api_statuses_round_trip(client):
    project = client.post("/api/projects", json={"name": "Dev"}).json()
    assert [s["name"] for s in project["statuses"]] == ["To do", "In progress", "On hold", "Done"]
    sent = [{k: s[k] for k in ("id", "name", "color", "category")} for s in project["statuses"]]
    sent.insert(2, {"name": "Review", "color": "violet", "category": "in_progress"})
    res = client.put(f"/api/projects/{project['id']}/statuses", json={"version": project["version"], "statuses": sent})
    assert res.status_code == 200, res.text
    updated = res.json()
    assert [s["name"] for s in updated["statuses"]] == ["To do", "In progress", "Review", "On hold", "Done"]
    review = updated["statuses"][2]

    task = client.post("/api/tasks", json={"title": "T", "project_id": project["id"]}).json()
    assert task["status_info"] == {k: updated["statuses"][0][k] for k in ("id", "name", "color", "category")}
    moved = client.patch(f"/api/tasks/{task['id']}", json={"version": task["version"], "status_id": review["id"]})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["status"], moved.json()["status_info"]["name"]) == ("in_progress", "Review")
    assert client.get(f"/api/projects/{project['id']}/statuses/usage").json() == {str(review["id"]): 1}
    listed = client.get("/api/tasks", params={"project": project["id"], "status_id": review["id"]}).json()
    assert [t["id"] for t in listed] == [task["id"]]
    assert client.get("/api/stats", params={"project": project["id"]}).json()["by_status"] == {str(review["id"]): 1}


def test_api_refuses_bad_status_lists_and_stale_versions(client):
    project = client.post("/api/projects", json={"name": "Dev"}).json()
    sent = [{k: s[k] for k in ("id", "name", "color", "category")} for s in project["statuses"]]
    url = f"/api/projects/{project['id']}/statuses"
    assert client.put(url, json={"version": project["version"], "statuses": sent[:3]}).status_code == 422
    assert client.put(url, json={"version": project["version"] + 1, "statuses": sent}).status_code == 409
    assert client.put(url, json={"version": project["version"], "statuses": sent, "extra": 1}).status_code == 422
    task = client.post("/api/tasks", json={"title": "T"}).json()
    res = client.patch(f"/api/tasks/{task['id']}", json={"version": task["version"], "status_id": sent[1]["id"]})
    assert res.status_code == 422
    assert task["status_info"] is None
