"""The manual order of tasks."""

import random
from datetime import UTC, datetime

import pytest

from orylunex.core.errors import ConflictError, NotFoundError, VersionConflictError
from orylunex.tasks.models import Page, TaskSearch, TaskStatus


def order(services, project=None, **filters):
    return [t.title for t in services.task_queries.query(TaskSearch(project=project, **filters), Page(sort="manual"))]


@pytest.fixture
def abc(services):
    """Tasks A, B, C, D of the Inbox, A on top; by title."""
    return {title: services.tasks.add(title) for title in reversed("ABCD")}


def test_a_new_task_goes_on_top(services, abc):
    assert order(services) == ["A", "B", "C", "D"]


@pytest.mark.parametrize(
    ("task", "where", "anchor", "expected"),
    [
        ("D", "before", "B", "ADBC"),
        ("D", "after", "B", "ABDC"),
        ("D", "before", "A", "DABC"),
        ("A", "before", "C", "BACD"),
        ("A", "after", "C", "BCAD"),
        ("A", "after", "D", "BCDA"),
        ("A", "before", "B", "ABCD"),  # already there
        ("B", "after", "A", "ABCD"),
    ],
)
def test_move_next_to_another_task(services, abc, task, where, anchor, expected):
    services.ordering.move(abc[task].id, **{where: abc[anchor].id})
    assert order(services) == list(expected)


def test_many_moves_match_a_plain_list(services, db):
    """Against a model: every move lands exactly where asked, and no two tasks ever share a position."""
    rng = random.Random(7)
    ids = [services.tasks.add(str(i)).id for i in range(12)][::-1]
    for _ in range(200):
        task, anchor = rng.sample(ids, 2)
        where = rng.choice(["before", "after"])
        services.ordering.move(task, **{where: anchor})
        ids.remove(task)
        ids.insert(ids.index(anchor) + (where == "after"), task)
        assert [t.id for t in services.task_queries.query(TaskSearch(project=None), Page(sort="manual"))] == ids
    assert db.query("SELECT COUNT(DISTINCT position) FROM tasks")[0][0] == 12


def test_a_move_is_not_an_edit(services, abc, clock):
    before = abc["D"]
    moved = services.ordering.move(before.id, before=abc["A"].id)
    assert (moved.version, moved.updated_at) == (before.version, before.updated_at)
    assert [e.type for e in services.task_queries.history(before.id)[0]] == ["created"]
    services.tasks.update(before.id, expected_version=before.version, title="D2")  # someone was editing it


def test_a_move_can_change_the_status(services, abc):
    moved = services.ordering.move(
        abc["D"].id, before=abc["A"].id, expected_version=abc["D"].version, status=TaskStatus.PENDING
    )
    assert (moved.status, moved.version) == (TaskStatus.PENDING, abc["D"].version + 1)
    assert order(services) == ["D", "A", "B", "C"]


def test_a_refused_status_leaves_the_order(services, abc):
    stale = abc["D"].version
    services.tasks.update(abc["D"].id, title="D2")
    with pytest.raises(VersionConflictError):
        services.ordering.move(abc["D"].id, before=abc["A"].id, expected_version=stale, status="pending")
    services.dependencies.add(abc["C"].id, abc["B"].id)
    with pytest.raises(ConflictError):  # blocked
        services.ordering.move(abc["C"].id, before=abc["A"].id, expected_version=abc["C"].version, status="done")
    assert order(services) == ["A", "B", "C", "D2"]


def test_the_neighbor_must_be_an_active_task_of_the_same_project(services, abc):
    project = services.projects.add("P")
    other = services.tasks.add("Other", project_id=project.id)
    services.tasks.delete(abc["B"].id)
    for anchor in (other.id, abc["B"].id, 999):
        with pytest.raises(ValueError, match="no longer there"):
            services.ordering.move(abc["D"].id, before=anchor)
    with pytest.raises(ValueError, match="next to itself"):
        services.ordering.move(abc["D"].id, before=abc["D"].id)
    with pytest.raises(NotFoundError):
        services.ordering.move(abc["B"].id, before=abc["A"].id)
    for both_or_none in ({}, {"before": abc["A"].id, "after": abc["C"].id}):
        with pytest.raises(ValueError, match="either before or after"):
            services.ordering.move(abc["D"].id, **both_or_none)


def test_a_project_and_the_inbox_each_have_their_own_order(services, abc):
    project = services.projects.add("P")
    ids = {t: services.tasks.add(t, project_id=project.id).id for t in "ZYX"}
    services.ordering.move(ids["Z"], before=ids["X"])
    assert order(services, project.id) == ["Z", "X", "Y"]
    assert order(services) == ["A", "B", "C", "D"]
    with pytest.raises(ValueError, match="needs a project"):
        services.task_queries.query(page=Page(sort="manual"))


def test_a_task_filed_in_a_project_goes_on_top_of_it(services, abc):
    project = services.projects.add("P")
    for title in "ZYX":
        services.tasks.add(title, project_id=project.id)
    services.tasks.update(abc["C"].id, project_id=project.id)
    assert order(services, project.id) == ["C", "X", "Y", "Z"]


def test_an_edit_or_a_status_change_keeps_the_place(services, abc):
    services.tasks.update(abc["B"].id, title="B2", priority="high")
    services.tasks.complete(abc["C"].id)
    assert order(services) == ["A", "B2", "C", "D"]


def test_a_task_restored_from_the_trash_is_back_where_it_was(services, abc):
    services.tasks.delete(abc["B"].id)
    services.ordering.move(abc["A"].id, after=abc["D"].id)
    services.ordering.move(abc["D"].id, before=abc["C"].id)
    services.tasks.restore(abc["B"].id)
    assert order(services) == ["B", "D", "C", "A"]


def test_tasks_of_a_deleted_project_keep_their_order_on_top_of_the_inbox(services, abc):
    project = services.projects.add("P")
    ids = {t: services.tasks.add(t, project_id=project.id).id for t in "ZYX"}
    services.ordering.move(ids["Z"], before=ids["X"])
    services.projects.delete(project.id)
    for task_id in ids.values():
        services.tasks.restore(task_id)
    assert order(services) == ["Z", "X", "Y", "A", "B", "C", "D"]


def test_runs_follow_their_schedule_into_a_project(services, db, abc):
    rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-11"}
    schedule = services.schedules.add("Run", rule=rule)
    project = services.projects.add("P")
    services.tasks.add("X", project_id=project.id)
    assert order(services) == ["Run", "A", "B", "C", "D"]
    services.schedules.update(schedule.id, project_id=project.id)
    assert order(services, project.id) == ["Run", "X"]
    assert order(services) == ["A", "B", "C", "D"]


def test_runs_that_join_a_project_go_above_its_tasks_the_latest_first(services, clock):
    rule = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-11", "missed": "stack"}
    schedule = services.schedules.add("Run", rule={**rule, "time": "08:00", "timezone": "UTC"})
    project = services.projects.add("P")
    for i in range(9):  # more than the tasks of Home: the runs' places there would be among these
        services.tasks.add(f"X{i}", project_id=project.id)
    clock.now = datetime(2026, 12, 13, 9, tzinfo=UTC)
    services.schedules.run_due()
    services.schedules.update(schedule.id, project_id=project.id)
    placed = services.task_queries.query(TaskSearch(project=project.id), Page(sort="manual"))
    assert [t.run_no for t in placed[:4]] == [3, 2, 1, None]
