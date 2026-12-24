"""What a timeline shows: the plan of a project, of Home or of the whole org."""

from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import NamedTuple

from orylunex.core.clock import OrgTime, utcnow
from orylunex.dependencies.repository import DependencyRepository
from orylunex.tasks.models import ANY_PROJECT, PlanTask, ProjectFilter
from orylunex.timeline.cpm import ALL_DAYS, critical_path, duration_days, work_days
from orylunex.timeline.models import BaselineSummary, Conflict, Plan, PlanBar
from orylunex.timeline.repository import Baseline, BaselineRepository, PlanRepository
from orylunex.timeline.workdays import WorkCalendar

# Holidays are also listed this many days around the scheduled range, which the chart shows with a margin.
HOLIDAY_MARGIN = timedelta(days=31)
IN_UTC = OrgTime(utcnow, lambda: "UTC")


class Slip(NamedTuple):
    """A task against the baseline: its dates there, and how many working days it is late."""

    start: date | None
    due: date | None
    days: int | None


NOT_IN_BASELINE = Slip(None, None, None)


class PlanRows(NamedTuple):
    """What a plan is computed from."""

    scope: list[PlanTask]
    edges: list[tuple[int, int]]  # (task, its blocker)
    outside: list[PlanTask]  # the blockers that are not in `scope`
    baseline: Baseline | None


def _begins(task: PlanTask) -> datetime | None:
    """When a dated task begins: its start (or due) day, at its start time or else at midnight."""
    day = task.start_date or task.due
    if day is None:
        return None
    at = task.start_time if task.start_date is not None else None
    return datetime.combine(day, at or time())


def _ends(task: PlanTask, due: date) -> datetime:
    """When a task with a due date ends: at its due time, or else at the end of its due day."""
    if task.due_time is not None:
        return datetime.combine(due, task.due_time)
    return datetime.combine(due + timedelta(days=1), time())


def _conflicts(rows: PlanRows) -> list[Conflict]:
    """A task should not begin before an unfinished blocker ends. Without times a task begins at the start of its day
    and ends at the end of its due day, so the same day is a conflict."""
    by_id = {t.id: t for t in [*rows.scope, *rows.outside]}
    # Edges whose blocker is not active were left out in SQL; every id of `edges` is in `by_id`.
    found = []
    for task_id, blocker_id in rows.edges:
        task, blocker = by_id[task_id], by_id[blocker_id]
        if not task.is_open or not blocker.is_open or blocker.due is None:
            continue
        begins = _begins(task)
        if begins is not None and begins < _ends(blocker, blocker.due):
            at = task.start_time if task.start_date else None
            found.append(Conflict(task, blocker, begins.date(), at, blocker.due))
    return found


class TimelineQueries:
    def __init__(
        self,
        plans: PlanRepository,
        dependencies: DependencyRepository,
        working_days: Callable[[], frozenset[int]] = lambda: ALL_DAYS,
        holidays: Callable[[date, date], dict[date, str]] = lambda start, end: {},
        baselines: BaselineRepository | None = None,
        org_time: OrgTime = IN_UTC,
    ):
        """`working_days` returns the org's working days, `holidays` its holidays between two dates (date -> name),
        `org_time` its time zone; all come from its settings, wired in services.py. Without `baselines`, projects have
        none."""
        self._plans = plans
        self._dependencies = dependencies
        self._working_days = working_days
        self._holidays = holidays
        self._baselines = baselines
        self._org_time = org_time

    def build(self, project: ProjectFilter = ANY_PROJECT, done_since: date | None = None) -> Plan:
        """The timeline of `project`. With `done_since`, the finished tasks due before that day (or, without a due
        date, finished before it began in the org's time zone) are left out: the unfinished ones, which the critical
        path and the date conflicts read, all stay."""
        window = None
        if done_since is not None:
            window = (done_since, self._org_time.start_of(done_since).isoformat())
        # One state for every read: a blocker trashed between the read of the links and that of the tasks they name
        # would be named by a link and missing from the tasks. The plan is computed after it: a snapshot holds one of
        # the few read connections, which every other request waits for. The calendar is read after it too, from the
        # settings as they are then: nothing in it is looked up by what the tasks name.
        with self._plans.snapshot():
            rows = self._read(project, window)
        return self._plan(rows)

    def _read(self, project: ProjectFilter, window: tuple[date, str] | None) -> PlanRows:
        """The tasks of the plan (runs that are no longer open belong to their schedule's history), the links that
        block them, and their blockers outside the plan (another project), which the conflicts name."""
        scope = self._plans.plan(project, window)
        in_scope = {t.id for t in scope}
        if project is ANY_PROJECT:  # the whole org: one query, not one per chunk of ids
            edges = [(a, b) for a, b in self._dependencies.active_edges() if a in in_scope]
        else:
            edges = self._dependencies.active_edges_of(in_scope)
        outside = self._plans.plan_of({blocker_id for _, blocker_id in edges} - in_scope)
        baseline = self._baselines.get(project) if self._baselines and isinstance(project, int) else None
        return PlanRows(scope, edges, outside, baseline)

    def _plan(self, rows: PlanRows) -> Plan:
        scheduled = sorted(
            ((t, t.due) for t in rows.scope if t.due is not None),
            key=lambda dated: (dated[0].start_date or dated[1], dated[1], dated[0].id),
        )
        working = self._working_days()
        slips = self._slips(rows.baseline, scheduled)
        dates = [d for t, due in scheduled for d in (t.start_date or due, due)]
        dates += [d for slip in slips.values() for d in (slip.start, slip.due) if d]
        span = (min(dates), max(dates)) if dates else None
        holidays = self._holidays(span[0] - HOLIDAY_MARGIN, span[1] + HOLIDAY_MARGIN) if span else {}
        days_off = frozenset(holidays)
        in_scope = {t.id for t in rows.scope}
        inside = [(task_id, blocker_id) for task_id, blocker_id in rows.edges if blocker_id in in_scope]
        cpm = critical_path([t for t, _ in scheduled if t.is_open], inside, working, days_off)
        on_path, durations = set(cpm["path"]), cpm["work_days"]
        blockers: dict[int, list[int]] = defaultdict(list)
        for task_id, blocker_id in inside:
            blockers[task_id].append(blocker_id)
        bars = []
        for t, due in scheduled:
            slip = slips.get(t.id, NOT_IN_BASELINE)
            bars.append(
                PlanBar(
                    task=t,
                    due=due,
                    duration_days=duration_days(t),
                    work_days=durations[t.id] if t.id in durations else work_days(t, working, days_off),
                    blocked_by=blockers.get(t.id, []),
                    slack_days=cpm["slack"].get(t.id),
                    critical=t.id in on_path,
                    baseline_start=slip.start,
                    baseline_due=slip.due,
                    slip_days=slip.days,
                )
            )
        return Plan(
            span=span,
            bars=bars,
            unscheduled=[t for t in rows.scope if t.due is None],
            conflicts=_conflicts(rows),
            baseline=self._summary(rows.baseline, [due for _, due in scheduled]),
            critical_path=cpm["path"],
            critical_path_days=cpm["days"],
            working_days=sorted(working),
            holidays=holidays,
        )

    def _slips(self, baseline: Baseline | None, scheduled: list[tuple[PlanTask, date]]) -> dict[int, Slip]:
        """The scheduled tasks that are in `baseline`, against it."""
        if baseline is None:
            return {}
        calendar = WorkCalendar(self._working_days(), self._holidays)
        slips = {}
        for t, due in scheduled:
            kept = baseline.tasks.get(t.id)
            if kept is not None:
                slips[t.id] = Slip(kept[0], kept[1], calendar.between(kept[1], due))
        return slips

    def _summary(self, baseline: Baseline | None, dues: list[date]) -> BaselineSummary | None:
        if baseline is None:
            return None
        then = max(due for _, due in baseline.tasks.values())
        now = max(dues, default=None)
        calendar = WorkCalendar(self._working_days(), self._holidays)
        return BaselineSummary(baseline.saved_at, then, now, calendar.between(then, now) if now else None)
