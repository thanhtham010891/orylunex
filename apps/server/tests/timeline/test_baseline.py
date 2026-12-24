from datetime import date

import pytest

from orylunex.core.errors import NotFoundError
from orylunex.timeline.api import to_json
from orylunex.timeline.queries import TimelineQueries
from orylunex.timeline.repository import Baseline, BaselineRepository
from orylunex.timeline.service import TimelineService

D = date
WEEKDAYS = frozenset({0, 1, 2, 3, 4})


@pytest.fixture
def baselines(db):
    return BaselineRepository(db)


@pytest.fixture
def timeline(plans, baselines, clock):
    return TimelineService(plans, baselines, clock=clock)


@pytest.fixture
def plans_now(plans, dependency_repo, baselines):
    """The plans as they are read, each beside its baseline."""
    return TimelineQueries(plans, dependency_repo, working_days=lambda: WEEKDAYS, baselines=baselines)


@pytest.fixture
def web(project_service):
    return project_service.add("Web")


def test_the_repository_keeps_one_baseline_a_project(baselines, web, clock):
    assert baselines.get(web.id) is None
    first = Baseline(web.id, clock(), {1: (D(2026, 12, 1), D(2026, 12, 3)), 2: (None, D(2026, 12, 4))})
    baselines.save(first)
    assert baselines.get(web.id) == first

    second = Baseline(web.id, clock(), {3: (None, D(2027, 1, 4))})
    baselines.save(second)
    assert baselines.get(web.id) == second
    assert baselines.delete(web.id) is True
    assert baselines.delete(web.id) is False


def test_a_project_saves_the_dates_of_its_dated_tasks(service, web, timeline, baselines, clock):
    design = service.add("Design", project_id=web.id, start_date=D(2026, 12, 14), due=D(2026, 12, 15))
    docs = service.add("Docs", project_id=web.id, due=D(2026, 12, 18))
    service.add("Idea", project_id=web.id)
    service.add("Elsewhere", due=D(2026, 12, 18))

    assert timeline.save_baseline(web.id) == {"saved_at": clock().isoformat(), "tasks": 2}
    assert baselines.get(web.id).tasks == {
        design.id: (D(2026, 12, 14), D(2026, 12, 15)),
        docs.id: (None, D(2026, 12, 18)),
    }


def test_the_timeline_shows_each_task_against_the_baseline(service, web, timeline, plans_now):
    design = service.add("Design", project_id=web.id, start_date=D(2026, 12, 14), due=D(2026, 12, 15))
    docs = service.add("Docs", project_id=web.id, due=D(2026, 12, 18))  # a Friday
    timeline.save_baseline(web.id)
    service.update(docs.id, due=D(2026, 12, 22))  # the next Tuesday: two working days later
    service.update(design.id, due=D(2026, 12, 14))
    late = service.add("Added after", project_id=web.id, due=D(2026, 12, 23))

    plan = to_json(plans_now.build(web.id))

    rows = {row["id"]: row for row in plan["tasks"]}
    assert {k: rows[docs.id][k] for k in ("baseline_start", "baseline_due", "slip_days")} == {
        "baseline_start": None,
        "baseline_due": "2026-12-18",
        "slip_days": 2,
    }
    assert rows[design.id]["baseline_start"] == "2026-12-14"
    assert rows[design.id]["slip_days"] == -1
    assert rows[late.id]["baseline_due"] is None
    assert rows[late.id]["slip_days"] is None
    assert plan["baseline"] == {
        "saved_at": "2026-12-10T09:00:00+00:00",
        "end": "2026-12-18",
        "end_now": "2026-12-23",
        "slip_days": 3,
    }


def test_the_range_takes_in_the_baseline_dates(service, web, timeline, plans_now):
    task = service.add("Design", project_id=web.id, start_date=D(2026, 12, 14), due=D(2026, 12, 15))
    timeline.save_baseline(web.id)
    service.update(task.id, start_date=D(2026, 12, 21), due=D(2026, 12, 22))

    assert to_json(plans_now.build(web.id))["range"] == {"start": "2026-12-14", "end": "2026-12-22"}


def test_a_baseline_whose_tasks_lost_their_dates_has_no_end_now(service, web, timeline, plans_now):
    task = service.add("Design", project_id=web.id, due=D(2026, 12, 15))
    timeline.save_baseline(web.id)
    service.update(task.id, due=None)

    plan = to_json(plans_now.build(web.id))

    assert plan["baseline"]["end_now"] is None
    assert plan["baseline"]["slip_days"] is None
    assert plan["range"] is None


def test_without_a_baseline_or_outside_one_project_there_is_none(service, web, timeline, plans_now):
    task = service.add("Design", project_id=web.id, due=D(2026, 12, 15))
    assert to_json(plans_now.build(web.id))["baseline"] is None
    timeline.save_baseline(web.id)

    everything = to_json(plans_now.build())

    assert everything["baseline"] is None
    assert everything["tasks"][0]["id"] == task.id
    assert everything["tasks"][0]["baseline_due"] is None


def test_a_project_with_no_dated_task_has_nothing_to_keep(service, web, timeline, baselines):
    service.add("Idea", project_id=web.id)
    with pytest.raises(ValueError, match="nothing to keep"):
        timeline.save_baseline(web.id)
    assert baselines.get(web.id) is None


def test_saving_again_replaces_the_baseline(service, web, timeline, baselines):
    task = service.add("Design", project_id=web.id, due=D(2026, 12, 15))
    timeline.save_baseline(web.id)
    service.update(task.id, due=D(2026, 12, 16))
    timeline.save_baseline(web.id)
    assert baselines.get(web.id).tasks == {task.id: (None, D(2026, 12, 16))}


def test_clearing_removes_the_baseline(service, web, timeline, baselines):
    service.add("Design", project_id=web.id, due=D(2026, 12, 15))
    timeline.save_baseline(web.id)
    timeline.clear_baseline(web.id)
    assert baselines.get(web.id) is None
    with pytest.raises(NotFoundError, match=f"Project {web.id} has no baseline"):
        timeline.clear_baseline(web.id)


@pytest.mark.parametrize("action", ["save_baseline", "clear_baseline"])
def test_an_unknown_project_is_not_found(timeline, action):
    with pytest.raises(NotFoundError, match="Project 99 not found"):
        getattr(timeline, action)(99)


def test_deleting_the_project_deletes_its_baseline(service, web, timeline, project_service, db):
    service.add("Design", project_id=web.id, due=D(2026, 12, 15))
    timeline.save_baseline(web.id)
    project_service.delete(web.id)
    assert db.query("SELECT count(*) FROM baselines")[0][0] == 0
