"""The runs of schedules: when each is created (the scheduler for fixed rules, the closing of a run for
after_completion ones), and the end of a schedule whose rule allows no more."""

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from orylunex.core.busy import Turns
from orylunex.core.clock import OrgTime
from orylunex.core.errors import VersionConflictError
from orylunex.core.patch import changed_by_someone
from orylunex.history.repository import EventRepository
from orylunex.projects.repository import ProjectRepository
from orylunex.schedules.models import Schedule, ScheduleState, is_fixed
from orylunex.schedules.repository import ScheduleRepository
from orylunex.schedules.rules import (
    due_after,
    first_due,
    first_instant_after,
    has_time,
    latest_passed,
    local_day,
    next_due,
    next_instant,
    run_day,
    start_of,
)
from orylunex.tasks.models import Task, TaskType
from orylunex.tasks.repository import TaskRepository

MAX_OPEN_RUNS = 50  # open runs of one schedule ("stack"); past it the oldest becomes missed
MAX_RUNS_PER_PASS = 50  # runs one scheduler pass creates for one schedule
SCHEDULER_BATCH = 100  # schedules read per query by run_due

log = logging.getLogger(__name__)


class ScheduleRuns:
    """Creates the runs of schedules and ends them. Runs are tasks of type `schedule`: TaskService handles their
    status. Used by ScheduleService, which owns the schedules themselves.

    after_completion: `on_run_closed` (a completion hook of TaskService) creates the next run when one is
    done or skipped. fixed: `run_due` (the scheduler) creates each run when its time comes; `next_run_at`
    is the instant of the next one."""

    def __init__(
        self,
        schedules: ScheduleRepository,
        tasks: TaskRepository,
        projects: ProjectRepository,
        events: EventRepository,
        *,
        org_time: OrgTime,
        week_start: Callable[[], int] = lambda: 0,
    ):
        self._schedules = schedules
        self._tasks = tasks
        self._projects = projects
        self._events = events
        self._org_time = org_time
        self._week_start = week_start
        self._clock = org_time.clock

    def rule_of(self, schedule: Schedule) -> dict[str, Any]:
        """The schedule's rule as the rule functions read it: with the org's first day of the week."""
        return {**schedule.rule, "week_start": self._week_start()}

    def org_date(self, now: datetime) -> date:
        """The org's date at `now`: the day an after_completion run is counted from."""
        return self._org_time.date_at(now)

    def save(
        self,
        before: Schedule,
        after: Schedule,
        events: list[tuple[str, dict[str, Any]]],
        template_changed: bool = False,
    ) -> Schedule:
        """Persist `after` if `before` is still the stored version, make the open runs follow, record the events."""
        if after.updated_at is None:
            raise RuntimeError("A schedule is saved with its updated_at")
        with self._schedules.atomic():
            saved = self._schedules.update(after, before.version, template_changed)
            if saved is None:
                raise changed_by_someone(f"Schedule {before.id}", self._schedules.get(before.stored_id))
            self._schedules.follow_schedule(before, saved)
            for event, changes in events:
                self._events.add_for_schedule(before.stored_id, event, changes, after.updated_at)
        return saved

    def _limit_reached(self, schedule: Schedule) -> bool:
        max_runs = schedule.rule.get("max_runs")
        return max_runs is not None and self._schedules.run_count(schedule.stored_id) >= max_runs

    def _end(self, schedule: Schedule, reason: str, now: datetime) -> Schedule:
        ended = replace(schedule, state=ScheduleState.ENDED, next_run_at=None, updated_at=now)
        return self.save(schedule, ended, [("ended", {"reason": reason})])

    def _create_run(self, schedule: Schedule, due: date, now: datetime, due_at: datetime | None = None) -> Task:
        """A new open run. It shares the current template version: no text is copied, no event is written."""
        return self._tasks.add(
            Task(
                id=None,
                type=TaskType.SCHEDULE,
                title=schedule.title,
                description=schedule.description,
                tags=list(schedule.tags),
                content_id=schedule.content_id,
                priority=schedule.priority,
                project_id=schedule.project_id,
                status_id=self._projects.default_status_id(schedule.project_id, "open")
                if schedule.project_id
                else None,
                due=due,
                due_at=due_at,
                start_date=start_of(schedule.rule, due),
                schedule_id=schedule.id,
                run_no=self._schedules.last_run_no(schedule.stored_id) + 1,
                created_at=now,
                updated_at=now,
            )
        )

    def _first_after(self, rule: dict[str, Any], schedule: Schedule, now: datetime) -> datetime | None:
        """The first time of the fixed `rule` that has not passed and has no run of the schedule yet."""
        today, runs = local_day(rule, now), self._schedules
        last, ahead = runs.last_run(schedule.stored_id, today), runs.days_ahead(schedule.stored_id, today)
        return first_instant_after(rule, now, last, ahead)

    def start(self, schedule: Schedule, on_or_after: date, now: datetime) -> Schedule:
        """Make an active schedule create runs again (after creation, resume or a rule change).

        after_completion: a run is created when none is open, due on or after `on_or_after`.
        fixed: `next_run_at` moves to the first run that has not passed and comes after the latest run;
        times that passed are not caught up. A run that is due now is created at once."""
        if schedule.state != ScheduleState.ACTIVE:
            return schedule
        if not is_fixed(schedule):
            return self._ensure_open_run(schedule, on_or_after, now)
        if self._limit_reached(schedule):
            return self._end(schedule, "max_runs", now)
        at = self._first_after(self.rule_of(schedule), schedule, now)
        if at is None:
            return self._end(schedule, "until", now)
        armed = self.save(schedule, replace(schedule, next_run_at=at, updated_at=now), [])
        return self._run_schedule(armed, now)

    def week_moved(self, week_start: int, now: datetime) -> None:
        """The org's first day of the week becomes `week_start`: the next time of each active schedule that counts
        weeks by it is computed again. One whose time has come keeps it, and the scheduler's next pass makes that run.
        A rule that can no longer be read is left as it is, as by the scheduler."""
        for schedule in self._schedules.list(state=ScheduleState.ACTIVE):
            rule = {**schedule.rule, "week_start": week_start}
            if rule.get("frequency") != "weekly" or rule["interval"] == 1:
                continue
            if schedule.next_run_at is None or schedule.next_run_at <= now:  # None: after_completion
                continue
            try:
                at = self._first_after(rule, schedule, now)
            except (LookupError, ValueError):
                log.exception("Schedule %s keeps its next time", schedule.id)
                continue
            if at is None:
                self._end(schedule, "until", now)
            elif at != schedule.next_run_at:
                self.save(schedule, replace(schedule, next_run_at=at, updated_at=now), [])

    def _plan(self, schedule: Schedule, now: datetime) -> tuple[list[datetime], datetime | None]:
        """The runs a due fixed schedule creates at `now` and the instant of the one after them (pure date logic).

        Runs whose time passed while the app was down are not all created: with `skip`, only the latest one,
        found without stepping through the others; with `stack`, each of them (at most MAX_RUNS_PER_PASS per
        pass; the next pass goes on)."""
        rule = self.rule_of(schedule)
        first = schedule.next_run_at
        if first is None:
            return [], None
        if rule["missed"] == "skip":
            latest, following = latest_passed(rule, first, now)
            return [latest], following
        due: list[datetime] = []
        at: datetime | None = first
        while at is not None and at <= now and len(due) < MAX_RUNS_PER_PASS:
            due.append(at)
            at = next_instant(rule, at)
        return due, at

    def _run_schedule(self, schedule: Schedule, now: datetime) -> Schedule:
        """One scheduler step for a fixed schedule whose next run is due at `now`:
        create the runs of _plan, at most as many as `max_runs` leaves. Before each new run,
        `skip` marks the open runs missed; `stack` keeps them open, up to MAX_OPEN_RUNS (past it the oldest
        becomes missed)."""
        if schedule.state != ScheduleState.ACTIVE or schedule.next_run_at is None or schedule.next_run_at > now:
            return schedule
        rule = schedule.rule
        due, at = self._plan(schedule, now)
        if due:  # a day whose run was made long ahead has it already
            taken = self._schedules.days_ahead(schedule.stored_id, run_day(rule, due[0]) - timedelta(days=1))
            due = [run_at for run_at in due if run_day(rule, run_at) not in taken]
        max_runs = rule.get("max_runs")
        if max_runs:
            due = due[: max(0, max_runs - self._schedules.run_count(schedule.stored_id))]
        skip = rule["missed"] == "skip"
        with self._schedules.atomic():
            for run_at in due:
                open_ids = self._schedules.open_run_ids(schedule.stored_id, until=run_day(rule, run_at))
                if skip:
                    self._schedules.mark_missed(open_ids, now)
                elif len(open_ids) >= MAX_OPEN_RUNS:
                    self._schedules.mark_missed(open_ids[: len(open_ids) - MAX_OPEN_RUNS + 1], now)
                self._create_run(schedule, run_day(rule, run_at), now, due_at=run_at if has_time(rule) else None)
            if self._limit_reached(schedule):
                return self._end(schedule, "max_runs", now)
            if at is None:
                return self._end(schedule, "until", now)
            return self.save(schedule, replace(schedule, next_run_at=at, updated_at=now), [])

    def run_due(self, now: datetime | None = None) -> int:
        """Create the runs of every fixed schedule that are due at `now` (default: the clock), one transaction
        per schedule. A schedule that fails is rolled back, logged and tried again on the next
        pass, and the others go on: e.g. another process created the same run first (the unique index on
        (schedule_id, run_no) refuses it), or its rule can no longer be read. Returns the number of schedules
        handled."""
        now = (now or self._clock()).astimezone(UTC)
        handled, after_id, turns = 0, 0, Turns()
        while ids := self._schedules.due_ids(now, after_id, SCHEDULER_BATCH):
            for schedule_id in ids:
                after_id = schedule_id
                try:
                    with self._schedules.atomic():
                        schedule = self._schedules.get(schedule_id)
                        if schedule is not None:
                            self._run_schedule(schedule, now)
                    handled += 1
                except (sqlite3.IntegrityError, VersionConflictError) as exc:
                    log.warning("Schedule %s skipped by the scheduler: %s", schedule_id, type(exc).__name__)
                except Exception:  # one schedule must not stop the others: its transaction was rolled back
                    log.exception("Schedule %s failed in the scheduler", schedule_id)
                turns.rest()
        return handled

    def _ensure_open_run(self, schedule: Schedule, on_or_after: date, now: datetime) -> Schedule:
        """Give an active schedule without an open run its next run, after the one it made last and due on or after
        `on_or_after`; end it when its rule allows no more runs."""
        if schedule.state != ScheduleState.ACTIVE or self._schedules.open_run_ids(schedule.stored_id):
            return schedule
        if self._limit_reached(schedule):
            return self._end(schedule, "max_runs", now)
        rule, latest = self.rule_of(schedule), self._schedules.latest_run(schedule.stored_id)
        if latest is None:
            due = first_due(rule, on_or_after)
        else:
            last_due, closed_at = latest
            due = due_after(rule, last_due, self.org_date(closed_at or now), on_or_after)
        if due is None:
            return self._end(schedule, "until", now)
        self._create_run(schedule, due, now)
        return schedule

    def on_run_closed(self, task: Task, now: datetime) -> None:
        """Completion hook of TaskService: when a run of an after_completion schedule is done or skipped,
        create the next one, or end the schedule when its rule allows no more. Nothing happens for a paused or trashed
        schedule, nor when a
        later run already exists (the run was reopened and closed again)."""
        if task.type != TaskType.SCHEDULE or task.schedule_id is None or task.run_no is None or task.due is None:
            return
        schedule = self._schedules.get(task.schedule_id)
        if schedule is None or is_fixed(schedule) or schedule.in_trash or schedule.state != ScheduleState.ACTIVE:
            return
        if self._schedules.last_run_no(schedule.stored_id) > task.run_no:
            return
        if self._limit_reached(schedule):
            self._end(schedule, "max_runs", now)
            return
        due = next_due(self.rule_of(schedule), task.due, self.org_date(now))
        if due is None:
            self._end(schedule, "until", now)
        else:
            self._create_run(schedule, due, now)
