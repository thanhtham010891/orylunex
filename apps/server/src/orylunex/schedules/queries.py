"""Read-only views of schedules: the list, one schedule, its runs and their summary, its history, the trash and
the preview of a rule. Writes go through ScheduleService (schedules/service.py); this module never imports it."""

import builtins
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from orylunex.core.clock import OrgTime
from orylunex.core.errors import InvalidError
from orylunex.core.trash import Retention
from orylunex.history.models import MAX_HISTORY_PAGE, ScheduleEvent
from orylunex.history.repository import EventRepository
from orylunex.schedules.models import Schedule, ScheduleNotFoundError, ScheduleState
from orylunex.schedules.repository import ScheduleRepository
from orylunex.schedules.rules import clean_rule, local_day, preview
from orylunex.tasks.models import ANY_PROJECT, RUN_STATUSES, ProjectFilter, Task

MAX_PREVIEW = 10


def run_summary(found: dict[str, Any] | None) -> dict[str, Any]:
    """Counts per status, completion rate and current streak of a schedule's runs, from
    ScheduleRepository.run_summaries. The streak counts the done runs back from the latest closed run; a missed or
    skipped run ends it. The completion rate counts the closed runs only: done out of done and missed (open runs
    are not finished yet, and skipped ones are left out as in the task statistics)."""
    found = found or {"total": 0, "counts": dict.fromkeys(RUN_STATUSES, 0), "streak": 0, "next_due": None}
    done = found["counts"]["done"]
    counted = done + found["counts"]["missed"]
    return {
        "run_count": found["total"],
        "counts": found["counts"],
        "percent_done": round(done * 100 / counted) if counted else 0,
        "streak": found["streak"],
        "next_due": found["next_due"],
    }


class ScheduleQueries:
    """Read-only views of the schedules. What it returns is for serializing, never for changing."""

    def __init__(
        self,
        schedules: ScheduleRepository,
        events: EventRepository,
        *,
        org_time: OrgTime,
        trash_retention_days: Callable[[], int],
        week_start: Callable[[], int] = lambda: 0,
    ):
        self._schedules = schedules
        self._events = events
        self._trash = Retention(trash_retention_days, org_time.clock)
        self._week_start = week_start
        self._org_time = org_time
        self._clock = org_time.clock

    def list(
        self, project: ProjectFilter = ANY_PROJECT, state: ScheduleState | None = None, limit: int | None = None
    ) -> list[Schedule]:
        """Active schedules (not in the trash), in id order; optionally the first `limit`."""
        return self._schedules.list(project, state, limit)

    def count(self, project: ProjectFilter = ANY_PROJECT, state: ScheduleState | None = None) -> int:
        return self._schedules.count_active(project, state)

    def get(self, schedule_id: int) -> Schedule:
        """An active schedule. Schedules in the trash are treated as not found."""
        schedule = self._schedules.get(schedule_id)
        if schedule is None or schedule.in_trash:
            raise ScheduleNotFoundError(f"Schedule {schedule_id} not found")
        return schedule

    def runs(self, schedule_id: int) -> builtins.list[Task]:
        """Runs of an active schedule, in run order."""
        self.get(schedule_id)
        return self._schedules.runs(schedule_id)

    def run_refs(
        self,
        schedule_id: int,
        due_from: date | None = None,
        due_to: date | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[builtins.list[dict[str, Any]], int]:
        """What the calendar of an active schedule shows of each run (ScheduleRepository.run_refs), newest first,
        optionally one page, and how many runs there are in all."""
        if due_from is not None and due_to is not None and due_from > due_to:
            raise InvalidError("from must be on or before to")
        self.get(schedule_id)
        return (
            self._schedules.run_refs(schedule_id, due_from, due_to, limit, offset),
            self._schedules.run_ref_count(schedule_id, due_from, due_to),
        )

    def open_runs(self, schedule_id: int) -> builtins.list[Task]:
        """The unfinished runs of a schedule, in run order."""
        return self._schedules.runs(schedule_id, open_only=True)

    def summaries(self, schedules: builtins.list[Schedule]) -> dict[int, dict[str, Any]]:
        """The run summary of each schedule (run_summary), from one query per chunk of schedules."""
        found = self._schedules.run_summaries(s.stored_id for s in schedules)
        return {s.stored_id: run_summary(found.get(s.stored_id)) for s in schedules}

    def summary(self, schedule: Schedule) -> dict[str, Any]:
        return self.summaries([schedule])[schedule.stored_id]

    def history(self, schedule_id: int, limit: int = 50, offset: int = 0) -> tuple[builtins.list[ScheduleEvent], int]:
        """Events of an active schedule, newest first, and the total number of events."""
        if not 1 <= limit <= MAX_HISTORY_PAGE or offset < 0:
            raise InvalidError(f"limit must be 1..{MAX_HISTORY_PAGE} and offset >= 0")
        self.get(schedule_id)
        return (
            self._events.list_for_schedule(schedule_id, limit, offset),
            self._events.count_for_schedule(schedule_id),
        )

    def preview(
        self, rule: dict[str, Any], count: int = 5, schedule_id: int | None = None
    ) -> builtins.list[dict[str, Any]]:
        """The next runs a schedule with `rule` would have, computed like the scheduler does: a new one, or the
        active schedule `schedule_id` with its rule changed (after its latest run, counting its runs toward
        `max_runs`)."""
        if not 1 <= count <= MAX_PREVIEW:
            raise InvalidError(f"count must be 1..{MAX_PREVIEW}")
        week_start = self._week_start()
        cleaned = {**clean_rule(rule, week_start), "week_start": week_start}
        now = self._clock().astimezone(UTC)
        if schedule_id is None:
            return preview(cleaned, now, count)
        self.get(schedule_id)
        if cleaned["trigger"] == "fixed":
            today, run_count = local_day(cleaned, now), self._schedules.run_count(schedule_id)
            last, ahead = self._schedules.last_run(schedule_id, today), self._schedules.days_ahead(schedule_id, today)
            return preview(cleaned, now, count, last, run_count, ahead=ahead)
        last, closed = self._schedules.last_run(schedule_id), None
        if not self._schedules.open_run_ids(schedule_id):
            last = self._schedules.latest_run(schedule_id)
            if last is not None:
                closed = (self._org_time.date_at(last[1] or now), self._org_time.date_at(now))
        return preview(cleaned, now, count, last, self._schedules.run_count(schedule_id), closed)

    def run_timezones(self, task_ids: builtins.list[int]) -> dict[int, str]:
        """{task_id: time zone} for those of `task_ids` that are runs at a time of day: their time is shown in it, as
        on the schedule's page."""
        return self._schedules.run_timezones(task_ids)

    # ---------------- trash ----------------

    def trash(self, limit: int | None = None, offset: int = 0) -> builtins.list[Schedule]:
        """Schedules in the trash, most recently deleted first, optionally one page; expired ones left out before
        they are purged."""
        return self._schedules.trash(self._trash.since(), limit, offset)

    def trash_count(self) -> int:
        return self._schedules.trash_count(self._trash.since())

    def purge_at(self, schedule: Schedule) -> datetime | None:
        """When a schedule in the trash is deleted for good, with the org's current retention."""
        return self._trash.purge_at(schedule.deleted_at)
