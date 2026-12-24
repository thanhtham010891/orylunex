"""Reports about a project: posted by the PM of its agents, at most 20 a day,
kept as they were, listed on the project's page and by the JSON API, the newest first."""

from datetime import datetime, timedelta, timezone

import pytest

from orylunex.actors.models import actor_ref
from orylunex.core.errors import NotFoundError
from orylunex.reports.models import MAX_BODY_LENGTH, MAX_REPORTS_A_DAY, MAX_TITLE_LENGTH
from orylunex.reports.service import TooManyReportsError
from orylunex.services import build_services


@pytest.fixture
def work(services):
    return services.projects.add("Work", code="WK")


@pytest.fixture
def as_pm(db, tmp_path, clock, services, work):
    pm = services.actors.add_agent("pm-bot", {work.id: "pm"}).actor
    return build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(pm))


def test_a_report_is_kept_with_its_author_and_listed_newest_first(as_pm, services, work, clock):
    first = as_pm.reports.post(work.id, "  Week 1  ", "Done: **3 tasks**")
    clock.now += timedelta(minutes=1)
    second = as_pm.reports.post(work.id, "Week 2", "Nothing new")
    assert (first.title, first.body, first.author["name"]) == ("Week 1", "Done: **3 tasks**", "pm-bot")
    found, total = services.reports.list(work.id, 10)
    assert ([r.id for r in found], total) == ([second.id, first.id], 2)
    assert [r.id for r in services.reports.list(work.id, 1, offset=1)[0]] == [first.id]


@pytest.mark.parametrize(
    ("title", "body"),
    [
        ("", "Body"),
        ("   ", "Body"),
        ("x" * (MAX_TITLE_LENGTH + 1), "Body"),
        ("Title", ""),
        ("T", "x" * (MAX_BODY_LENGTH + 1)),
    ],
)
def test_a_report_needs_a_title_and_a_body_within_their_limits(as_pm, work, title, body):
    with pytest.raises(ValueError):
        as_pm.reports.post(work.id, title, body)


def test_a_report_on_a_project_that_does_not_exist_is_refused(as_pm, services):
    with pytest.raises(NotFoundError):
        as_pm.reports.post(999, "Week", "Body")
    with pytest.raises(NotFoundError):
        services.reports.list(999, 10)
    with pytest.raises(NotFoundError):
        services.reports.get(999)


def test_twenty_reports_a_day_per_project_then_none_until_the_next_org_day(as_pm, services, work, clock):
    other = services.projects.add("Other", code="OT")
    services.settings.update(timezone="Asia/Ho_Chi_Minh")  # 09:00 UTC is 16:00 there: the day ends at 17:00 UTC
    for n in range(MAX_REPORTS_A_DAY):
        as_pm.reports.post(work.id, f"Report {n}", "Body")
    with pytest.raises(TooManyReportsError):
        as_pm.reports.post(work.id, "One more", "Body")
    as_pm.reports.post(other.id, "Another project counts apart", "Body")
    clock.now += timedelta(hours=7, minutes=59)
    with pytest.raises(TooManyReportsError):
        as_pm.reports.post(work.id, "Still today there", "Body")
    clock.now += timedelta(minutes=1)
    as_pm.reports.post(work.id, "Tomorrow there", "Body")
    assert services.reports.list(work.id, 50)[1] == MAX_REPORTS_A_DAY + 1


def test_the_day_of_reports_is_the_org_s_whatever_the_clock_s_zone(as_pm, work, clock):
    """The start of the org's day is in UTC, so the stored `created_at` must be too: compared as text, yesterday's
    `01:00+07:00` would look later than today's `00:00+00:00`."""
    clock.now = datetime(2026, 12, 10, 1, 0, tzinfo=timezone(timedelta(hours=7)))  # 18:00 UTC on the 9th
    for n in range(MAX_REPORTS_A_DAY):
        as_pm.reports.post(work.id, f"Report {n}", "Body")
    clock.now += timedelta(hours=7)  # 01:00 UTC on the 10th: a new day in the org's zone, UTC
    as_pm.reports.post(work.id, "The next day", "Body")


def test_the_api_lists_a_projects_reports_page_by_page(client, tmp_path, clock):
    project = client.post("/api/projects", json={"name": "Work"}).json()["id"]
    assert client.get(f"/api/projects/{project}/reports").json() == []
    app_services = build_services(client.app.state.db, tmp_path / "files", clock=clock)
    for n in range(12):
        app_services.reports.post(project, f"Week {n}", f"Body {n}")
    res = client.get(f"/api/projects/{project}/reports")
    assert res.status_code == 200
    assert res.headers["X-Total-Count"] == "12"
    assert [r["title"] for r in res.json()] == [f"Week {n}" for n in range(11, 1, -1)]
    rest = client.get(f"/api/projects/{project}/reports", params={"offset": 10}).json()
    assert [r["title"] for r in rest] == ["Week 1", "Week 0"]
    assert set(rest[0]) == {"id", "project_id", "author", "title", "body", "created_at"}
    assert client.get(f"/api/projects/{project}/reports", params={"limit": 51}).status_code == 422
    assert client.get("/api/projects/999/reports").status_code == 404
