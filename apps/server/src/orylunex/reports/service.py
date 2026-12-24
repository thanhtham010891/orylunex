"""Reports of a project to the people: posted by the PM of its agents, at most 20 an org day, kept as they were
posted."""

from collections.abc import Callable
from datetime import datetime

from orylunex.core.clock import OrgTime
from orylunex.core.errors import NotFoundError
from orylunex.core.repository import unit_of_work, utc_iso
from orylunex.core.text import clean_required
from orylunex.history.repository import EventRepository
from orylunex.reports.models import MAX_BODY_LENGTH, MAX_REPORTS_A_DAY, MAX_TITLE_LENGTH, Report
from orylunex.reports.repository import ReportRepository


class TooManyReportsError(Exception):
    """The project had its reports of the day: the agent posts again tomorrow."""


class ReportService:
    def __init__(
        self,
        reports: ReportRepository,
        events: EventRepository,
        *,
        project_exists: Callable[[int], bool],
        org_time: OrgTime,
    ):
        self._reports = reports
        self._events = events
        self._project_exists = project_exists
        self._org_time = org_time
        self._unit = reports.atomic
        self._clock = org_time.clock

    def _start_of_today(self, now: datetime) -> str:
        """The start of the org's day, as an instant in UTC like the stored ones."""
        return self._org_time.start_of(self._org_time.date_at(now)).isoformat()

    def _project(self, project_id: int) -> None:
        if not self._project_exists(project_id):
            raise NotFoundError(f"Project {project_id} not found")

    @unit_of_work
    def post(self, project_id: int, title: str, body: str) -> Report:
        """A report about a project, by whoever the services were built for; refused past 20 in the org's day."""
        self._project(project_id)
        title = clean_required(title, "A report's title", MAX_TITLE_LENGTH)
        body = clean_required(body, "A report", MAX_BODY_LENGTH)
        now = self._clock()
        if self._reports.count(project_id, self._start_of_today(now)) >= MAX_REPORTS_A_DAY:
            raise TooManyReportsError(f"The project has had {MAX_REPORTS_A_DAY} reports today: post again tomorrow")
        return self.get(self._reports.add(project_id, self._events.actor_id, title, body, utc_iso(now)))

    def get(self, report_id: int) -> Report:
        found = self._reports.get(report_id)
        if found is None:
            raise NotFoundError(f"Report {report_id} not found")
        return found

    def list(self, project_id: int, limit: int, offset: int = 0) -> tuple[list[Report], int]:
        """The reports of a project, the newest first, and how many it has."""
        self._project(project_id)
        return self._reports.list(project_id, limit, offset), self._reports.count(project_id)
