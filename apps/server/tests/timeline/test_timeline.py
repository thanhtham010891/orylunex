import threading
from datetime import date, time

import pytest

from orylunex.core.db import Database
from orylunex.dependencies.repository import DependencyRepository
from orylunex.dependencies.service import DependencyService
from orylunex.services import build_services
from orylunex.tasks.models import ANY_PROJECT, Task
from orylunex.timeline.api import to_json
from orylunex.timeline.cpm import ALL_DAYS, critical_path
from orylunex.timeline.queries import TimelineQueries
from orylunex.timeline.repository import PlanRepository

D = date


def t(id, days):
    return Task(id=id, title=f"T{id}", due=D(2026, 1, days), start_date=D(2026, 1, 1))


def test_critical_path_picks_the_longest_chain():
    # 1 (3d) -> 2 (5d) -> 4 (2d);  1 -> 3 (1d) -> 4
    tasks = [t(1, 3), t(2, 5), t(3, 1), t(4, 2)]
    result = critical_path(tasks, [(2, 1), (3, 1), (4, 2), (4, 3)])
    assert result["path"] == [1, 2, 4]
    assert result["days"] == 10
    assert result["slack"] == {1: 0, 2: 0, 3: 4, 4: 0}


def test_independent_tasks():
    result = critical_path([t(1, 2), t(2, 5)], [])
    assert result["path"] == [2]
    assert result["slack"] == {1: 3, 2: 0}


def test_empty():
    assert critical_path([], []) == {"slack": {}, "path": [], "days": 0, "work_days": {}}


def test_cycle_is_reported():
    with pytest.raises(ValueError):
        critical_path([t(1, 1), t(2, 1)], [(1, 2), (2, 1)])


@pytest.fixture
def timeline(plans, dependency_repo):
    return TimelineQueries(plans, dependency_repo)


@pytest.fixture
def deps(dependency_repo, repo, event_repo, clock):
    return DependencyService(dependency_repo, repo, event_repo, clock=clock)


def test_build(service, project_service, deps, timeline):
    web = project_service.add("Web")
    design = service.add("Design", project_id=web.id, start_date=D(2026, 12, 1), due=D(2026, 12, 3))
    build = service.add("Build", project_id=web.id, start_date=D(2026, 12, 3), due=D(2026, 12, 9))
    docs = service.add("Docs", project_id=web.id, due=D(2026, 12, 5))
    idea = service.add("Idea", project_id=web.id)
    other = service.add("Elsewhere", due=D(2026, 12, 1))
    deps.add(build.id, design.id)
    deps.add(docs.id, design.id)

    result = to_json(timeline.build(web.id))

    assert result["range"] == {"start": "2026-12-01", "end": "2026-12-09"}
    assert [x["id"] for x in result["tasks"]] == [design.id, build.id, docs.id]
    assert result["unscheduled"] == [{"id": idea.id, "title": "Idea", "type": "normal", "status": "open"}]
    assert other.id not in [x["id"] for x in result["tasks"]]
    assert result["critical_path"] == [design.id, build.id]
    assert result["critical_path_days"] == 10
    by_id = {x["id"]: x for x in result["tasks"]}
    assert by_id[build.id]["blocked_by"] == [design.id]
    assert by_id[docs.id]["slack_days"] == 6
    assert by_id[build.id]["critical"] is True
    # Build starts on the day Design is due.
    assert result["warnings"] == [
        {
            "type": "starts_before_blocker_due",
            "task": {"id": build.id, "title": "Build"},
            "blocker": {"id": design.id, "title": "Design"},
            "starts": "2026-12-03",
            "starts_time": None,
            "blocker_due": "2026-12-03",
            "blocker_due_time": None,
        }
    ]


def test_done_tasks_are_shown_but_not_critical_and_do_not_warn(service, deps, timeline):
    a = service.add("A", due=D(2026, 12, 5))
    b = service.add("B", due=D(2026, 12, 4))
    deps.add(b.id, a.id)
    service.complete(a.id)
    result = to_json(timeline.build(ANY_PROJECT))
    assert result["warnings"] == []
    assert result["critical_path"] == [b.id]


def test_blocker_outside_scope_still_warns(service, project_service, deps, timeline):
    p = project_service.add("P")
    a = service.add("Outside", due=D(2026, 12, 10))
    b = service.add("Inside", project_id=p.id, due=D(2026, 12, 8))
    deps.add(b.id, a.id)
    result = to_json(timeline.build(p.id))
    assert [w["blocker"]["id"] for w in result["warnings"]] == [a.id]
    assert result["tasks"][0]["blocked_by"] == []


def test_a_blocker_trashed_while_the_timeline_is_read_is_still_found(tmp_path, clock):
    """The links are read first, the blockers in other projects next: a blocker trashed in between is in both."""
    db = Database(tmp_path / "o.db", read_connections=2)
    services = build_services(db, tmp_path / "files", clock=clock)
    p = services.projects.add("P")
    outside = services.tasks.add("Outside", due=D(2026, 12, 10))
    inside = services.tasks.add("Inside", project_id=p.id, due=D(2026, 12, 8))
    services.dependencies.add(inside.id, outside.id)

    class TrashedMeanwhile(PlanRepository):
        def plan_of(self, task_ids):
            other = threading.Thread(target=lambda: services.tasks.delete(outside.id))
            other.start()
            other.join(10)
            return super().plan_of(task_ids)

    try:
        result = to_json(TimelineQueries(TrashedMeanwhile(db), DependencyRepository(db)).build(p.id))
        assert [w["blocker"]["id"] for w in result["warnings"]] == [outside.id]
        assert db.query("SELECT deleted_at FROM tasks WHERE id = ?", (outside.id,))[0][0] is not None  # it was trashed
    finally:
        db.close()


def test_a_plan_is_computed_after_its_read_connection_is_free(tmp_path, clock):
    """The other requests read meanwhile, even when one timeline had the only read connection."""
    db = Database(tmp_path / "o.db", read_connections=1)
    services = build_services(db, tmp_path / "files", clock=clock)
    services.tasks.add("Dated", due=D(2026, 12, 10))
    read = []

    def working_days():  # asked once the rows are read
        other = threading.Thread(target=lambda: read.append(db.query("SELECT COUNT(*) FROM tasks")[0][0]))
        other.start()
        other.join(2)
        return ALL_DAYS

    try:
        TimelineQueries(PlanRepository(db), DependencyRepository(db), working_days=working_days).build()
        assert read == [1]
    finally:
        db.close()


def test_inbox_scope_and_trash(service, timeline):
    a = service.add("Inbox task", due=D(2026, 12, 1))
    b = service.add("Trashed", due=D(2026, 12, 2))
    service.delete(b.id)
    assert [x["id"] for x in to_json(timeline.build(None))["tasks"]] == [a.id]
    assert to_json(timeline.build(ANY_PROJECT))["range"] == {"start": "2026-12-01", "end": "2026-12-01"}


def test_times_decide_conflicts_on_the_same_day(service, deps, timeline):
    design = service.add("Design", due=D(2026, 12, 3), due_time=time(10, 0))
    after = service.add("Review", start_date=D(2026, 12, 3), start_time=time(14, 0), due=D(2026, 12, 3))
    before = service.add("Demo", start_date=D(2026, 12, 3), start_time=time(9, 0), due=D(2026, 12, 3))
    deps.add(after.id, design.id)
    deps.add(before.id, design.id)

    result = to_json(timeline.build(ANY_PROJECT))

    assert [(w["task"]["id"], w["starts_time"], w["blocker_due_time"]) for w in result["warnings"]] == [
        (before.id, "09:00", "10:00"),
    ]
    by_id = {x["id"]: x for x in result["tasks"]}
    assert (by_id[after.id]["start_time"], by_id[design.id]["due_time"]) == ("14:00", "10:00")


def test_in_progress_tasks_are_planned_work(service, deps, timeline):
    a = service.add("A", start_date=D(2026, 12, 1), due=D(2026, 12, 4))
    b = service.add("B", due=D(2026, 12, 4))
    deps.add(b.id, a.id)
    service.update(a.id, status="in_progress")
    result = to_json(timeline.build(ANY_PROJECT))
    assert result["critical_path"] == [a.id, b.id]
    assert len(result["warnings"]) == 1
