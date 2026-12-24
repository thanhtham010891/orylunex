"""Sample data for trying the app (`orylunex sample`): writes the projects, tasks and schedules of sample_data.py.

It is written by the services, under a clock that starts three weeks ago and moves forward, so the history, the runs
of the schedules and the late tasks are what three weeks of use would have left."""

from datetime import date, datetime, timedelta
from pathlib import Path

from orylunex.core.clock import Clock, OrgTime, utcnow
from orylunex.core.db import Database
from orylunex.core.errors import ConflictError
from orylunex.sample_data import INBOX, PROJECT_CODES, PROJECTS, SCHEDULES, Plan
from orylunex.services import Services, build_services
from orylunex.tasks.models import Task, TaskPatch, TaskStatus, TaskType

PAST_DAYS = 21


class NotEmptyError(ConflictError):
    """Sample data is never mixed with someone's own."""


class _Writer:
    """Plays the plans day by day: `now` is the time every service sees."""

    def __init__(self, db: Database, files_dir: Path | str, end: datetime):
        self.now = end - timedelta(days=PAST_DAYS)
        self._end = end
        self.services: Services = build_services(db, files_dir, clock=lambda: self.now)
        self.today: date = OrgTime(lambda: end, self.services.settings.timezone).today()
        self._tasks: dict[str, Task] = {}
        self._plans: list[tuple[Plan, dict[str, int]]] = []

    def day(self, offset: int) -> date:
        return self.today + timedelta(days=offset)

    def add(self, plan: Plan, project_id: int | None, statuses: dict[str, int]) -> None:
        task = self.services.tasks.add(
            plan.title,
            plan.priority,
            due=None if plan.due is None else self.day(plan.due),
            tags=list(plan.tags),
            description=plan.description,
            project_id=project_id,
            start_date=None if plan.start is None else self.day(plan.start),
            type=TaskType.MILESTONE if plan.milestone else TaskType.NORMAL,
            due_time=plan.due_time,
        )
        self._tasks[plan.title] = task
        self._plans.append((plan, statuses))
        for blocker in plan.after:
            self.services.dependencies.add(task.stored_id, self._tasks[blocker].stored_id)

    def play(self) -> None:
        """From the first day to now: the schedules make their runs, and tasks move on the day their plan says."""
        for offset in range(-PAST_DAYS, 1):
            self.now = self._end + timedelta(days=offset)
            self.services.schedules.run_due()
            for plan, _ in self._plans:
                if plan.done == offset:
                    self.services.tasks.complete(self._tasks[plan.title].stored_id)
            self._close_runs(offset)
        for plan, statuses in self._plans:
            if plan.status is not None:
                self._move(plan, statuses[plan.status])

    def _move(self, plan: Plan, status_id: int) -> None:
        changes: TaskPatch = {"status_id": status_id}
        if plan.resume is not None:
            changes["resume_on"] = self.day(plan.resume)
        self.services.tasks.update(self._tasks[plan.title].stored_id, **changes)

    def _close_runs(self, offset: int) -> None:
        """Runs are done the day they come, except on one day a week (today is one): some are then missed or late."""
        for schedule in self.services.schedule_queries.list():
            for run in self.services.schedule_queries.open_runs(schedule.stored_id):
                if run.due is not None and run.due <= self.day(offset) and offset % 7:
                    self.services.tasks.update(run.stored_id, status=TaskStatus.DONE)


def _stored(stored_id: int | None) -> int:
    if stored_id is None:
        raise RuntimeError("The row is not stored yet")
    return stored_id


def _is_empty(services: Services) -> bool:
    return not (
        services.projects.list()
        or services.task_queries.count()
        or services.task_queries.trash_count()
        or services.schedule_queries.list()
        or services.schedule_queries.trash_count()
    )


def add_sample_data(db: Database, files_dir: Path | str, clock: Clock = utcnow) -> dict[str, int]:
    """Fill an empty database, all or nothing. Returns how many projects, tasks (open runs included) and
    schedules it holds. Refused with NotEmptyError when there is anything in it, the trash included."""
    writer = _Writer(db, files_dir, clock())
    services = writer.services
    with db.transaction():
        if not _is_empty(services):
            raise NotEmptyError("This database already has tasks, projects or schedules")
        ids: dict[str, int] = {}
        for sample in PROJECTS:
            project = services.projects.add(
                sample.name, sample.description, sample.color, PROJECT_CODES.get(sample.name)
            )
            project_id = ids[sample.name] = _stored(project.id)
            if sample.statuses:
                kept = [
                    {"id": s.id, "name": s.name, "color": s.color, "category": s.category}
                    for s in services.projects.statuses_of([project_id])
                ]
                added = [{"name": n, "color": color, "category": category} for n, color, category in sample.statuses]
                services.projects.set_statuses(project_id, project.version, kept + added)
            statuses = {s.name: _stored(s.id) for s in services.projects.statuses_of([project_id])}
            for plan in sample.tasks:
                writer.add(plan, project_id, statuses)
        for plan in INBOX:
            writer.add(plan, None, {})
        _add_schedules(writer, ids)
        writer.play()
        return {
            "projects": len(services.projects.list()),
            "tasks": services.task_queries.count(),
            "schedules": len(services.schedule_queries.list()),
        }


def _add_schedules(writer: _Writer, project_ids: dict[str, int]) -> None:
    zone = writer.services.settings.timezone()
    starts_on = writer.day(-PAST_DAYS).isoformat()
    for sample in SCHEDULES:
        rule = {**sample.rule, "starts_on": starts_on}
        if rule["trigger"] == "fixed":
            rule["timezone"] = zone
        writer.services.schedules.add(
            sample.title,
            rule,
            description=sample.description,
            priority=sample.priority,
            project_id=None if sample.project is None else project_ids[sample.project],
        )
