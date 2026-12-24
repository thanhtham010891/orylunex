"""Business rules of schedules: their template versions, edits, pause and resume, time zone moves and trash. The
runs and the scheduler are in schedules/runs.py; the reads (list, runs, summaries, history, trash list) in
schedules/queries.py."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Unpack, get_type_hints

from orylunex.core.clock import OrgTime
from orylunex.core.errors import ConflictError, InvalidError
from orylunex.core.patch import check_fields, expect_version
from orylunex.core.repository import unit_of_work
from orylunex.core.text import clean_optional, clean_required
from orylunex.core.trash import Retention, purge_in_batches
from orylunex.history.repository import EventRepository
from orylunex.projects.models import project_ref
from orylunex.projects.repository import ProjectRepository
from orylunex.schedules.models import Schedule, ScheduleNotFoundError, SchedulePatch, ScheduleState, is_fixed
from orylunex.schedules.queries import ScheduleQueries
from orylunex.schedules.repository import ScheduleRepository
from orylunex.schedules.rules import clean_rule, clean_timezone, first_instant
from orylunex.schedules.runs import ScheduleRuns
from orylunex.tasks.fields import (
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
    check_stays_in_project,
    clean_tags,
)
from orylunex.tasks.models import Priority, Task
from orylunex.tasks.repository import TaskRepository

MAX_SCHEDULES = 200
# Deleted for good in one transaction (core/trash.py): at most PURGE_BATCH schedules, with at most PURGE_RUNS runs
# together. One with more goes alone: a schedule goes with all its runs.
PURGE_BATCH = 20
PURGE_RUNS = 100
SCHEDULE_UPDATABLE_FIELDS = frozenset(get_type_hints(SchedulePatch))
TEMPLATE_FIELDS = ("title", "description", "tags")

__all__ = ["ScheduleLimitError", "ScheduleNotFoundError", "ScheduleService"]


class ScheduleLimitError(ConflictError):
    code = "schedule_limit"


class ScheduleService:
    """Schedules of the user. Runs are tasks of type `schedule`, created by ScheduleRuns (`run_due` and
    `on_run_closed` hand over to it); TaskService handles their status."""

    def __init__(
        self,
        schedules: ScheduleRepository,
        tasks: TaskRepository,
        projects: ProjectRepository,
        events: EventRepository,
        queries: ScheduleQueries,
        *,
        org_time: OrgTime,
        trash_retention_days: Callable[[], int],
        week_start: Callable[[], int] = lambda: 0,
    ):
        self._schedules = schedules
        self._unit = schedules.atomic  # the transaction of each write (unit_of_work)
        self._tasks = tasks
        self._projects = projects
        self._events = events
        self._clock = org_time.clock
        self._trash = Retention(trash_retention_days, org_time.clock)
        self._week_start = week_start
        self._queries = queries
        self._runs = ScheduleRuns(schedules, tasks, projects, events, org_time=org_time, week_start=week_start)

    def get(self, schedule_id: int) -> Schedule:
        """An active schedule. Schedules in the trash are treated as not found."""
        return self._queries.get(schedule_id)

    def run_due(self, now: datetime | None = None) -> int:
        """The scheduler's pass: see ScheduleRuns.run_due."""
        return self._runs.run_due(now)

    def on_run_closed(self, task: Task, now: datetime) -> None:
        """Completion hook of TaskService: see ScheduleRuns.on_run_closed."""
        self._runs.on_run_closed(task, now)

    def on_week_start_changed(self, week_start: int, now: datetime) -> None:
        """Hook of SettingsService: see ScheduleRuns.week_moved."""
        self._runs.week_moved(week_start, now)

    def _check_project(self, project_id: int | None) -> int | None:
        if project_id is not None and self._projects.get(project_id) is None:
            raise InvalidError(f"Project {project_id} not found")
        return project_id

    # ---------------- writing ----------------

    @unit_of_work
    def add(
        self,
        title: str,
        rule: dict[str, Any],
        description: str = "",
        tags: list[str] | None = None,
        priority: Priority = Priority.MEDIUM,
        project_id: int | None = None,
    ) -> Schedule:
        """Create a schedule. after_completion: its first run is created at once, due on the first date of
        the rule from `starts_on`. fixed: the first run is created when its time comes (at once when that
        is now, e.g. a date-only rule due today)."""
        if self._schedules.count() >= MAX_SCHEDULES:
            raise ScheduleLimitError(f"A database can hold at most {MAX_SCHEDULES} schedules")
        now = self._clock()
        cleaned_rule = clean_rule(rule, self._week_start())
        if (
            cleaned_rule["trigger"] == "fixed"
            and first_instant({**cleaned_rule, "week_start": self._week_start()}, now) is None
        ):
            raise InvalidError("until must be on or after the first run: this rule has no run left")
        schedule = Schedule(
            id=None,
            title=clean_required(title, "Title", MAX_TITLE_LENGTH),
            description=clean_optional(description, "Description", MAX_DESCRIPTION_LENGTH),
            tags=clean_tags(tags or []),
            priority=Priority(priority),
            project_id=self._check_project(project_id),
            rule=cleaned_rule,
            created_at=now,
            updated_at=now,
        )
        with self._schedules.atomic():
            saved = self._schedules.add(schedule)
            self._events.add_for_schedule(saved.stored_id, "created", {"title": saved.title}, now)
            return self._runs.start(saved, date.fromisoformat(cleaned_rule["starts_on"]), now)

    @unit_of_work
    def update(
        self, /, schedule_id: int, expected_version: int | None = None, **changes: Unpack[SchedulePatch]
    ) -> Schedule:
        """Partially update a schedule.

        A content change makes a new template version; open runs that were not edited on their own move to
        it, past runs keep theirs. Priority and project are copied to the open runs. A rule change applies
        from the next run on (open runs keep their dates; a fixed rule's next time is computed again), and
        makes an ended schedule active again (with a run, if the rule allows one).
        An update that changes nothing is a no-op."""
        check_fields(changes, SCHEDULE_UPDATABLE_FIELDS)
        schedule = self.get(schedule_id)
        expect_version(schedule, expected_version, f"Schedule {schedule_id}")

        cleaned = changes.copy()
        if "title" in cleaned:
            cleaned["title"] = clean_required(cleaned["title"], "Title", MAX_TITLE_LENGTH)
        if "description" in cleaned:
            cleaned["description"] = clean_optional(cleaned["description"], "Description", MAX_DESCRIPTION_LENGTH)
        if "tags" in cleaned:
            cleaned["tags"] = clean_tags(cleaned["tags"] or [])
        if "priority" in cleaned:
            cleaned["priority"] = Priority(cleaned["priority"])
        if "project_id" in cleaned:
            cleaned["project_id"] = self._check_project(cleaned["project_id"])
            check_stays_in_project(schedule.project_id, cleaned["project_id"], "schedule")
        if "rule" in cleaned:
            cleaned["rule"] = clean_rule(cleaned["rule"], self._week_start())
        updated = replace(schedule, **cleaned)

        diff: dict[str, Any] = {}
        template_changed = any(getattr(schedule, f) != getattr(updated, f) for f in TEMPLATE_FIELDS)
        if template_changed:
            diff["template"] = True
        if schedule.priority != updated.priority:
            diff["priority"] = {"from": schedule.priority.value, "to": updated.priority.value}
        if schedule.project_id != updated.project_id:
            diff["project"] = {
                "from": project_ref(self._projects.get(schedule.project_id) if schedule.project_id else None),
                "to": project_ref(self._projects.get(updated.project_id) if updated.project_id else None),
            }
        if schedule.rule != updated.rule:
            diff["rule"] = {"from": schedule.rule, "to": updated.rule}
        if not diff:
            return schedule

        now = self._clock()
        updated = replace(updated, updated_at=now)
        restart = "rule" in diff and schedule.state != ScheduleState.PAUSED
        if restart:
            # The next time is computed again from the new rule.
            updated = replace(updated, state=ScheduleState.ACTIVE, next_run_at=None)
        with self._schedules.atomic():
            saved = self._runs.save(schedule, updated, [("updated", diff)], template_changed=template_changed)
            if restart:
                saved = self._runs.start(saved, self._runs.org_date(now), now)
        return saved

    @unit_of_work
    def move_timezone(self, old: str, new: str) -> int:
        """Change the zone of every fixed schedule, active or paused and not in the trash, whose rule uses `old`
        to `new`, each as a rule change: an `updated` event with the rule diff, the next
        time computed again, open runs keep their dates. All or nothing. Returns the number of schedules changed.
        Ended schedules are left alone: a rule change would start them again."""
        old, new = clean_timezone(old), clean_timezone(new)
        if old == new:
            return 0
        moving = [
            s
            for s in self._queries.list()
            if is_fixed(s) and s.state != ScheduleState.ENDED and s.rule.get("timezone") == old
        ]
        with self._schedules.atomic():
            for schedule in moving:
                self.update(schedule.stored_id, rule={**schedule.rule, "timezone": new})
        return len(moving)

    @unit_of_work
    def pause(self, schedule_id: int) -> Schedule:
        """Stop creating runs. The open run stays open. Pausing a paused schedule changes nothing."""
        schedule = self.get(schedule_id)
        if schedule.state == ScheduleState.PAUSED:
            return schedule
        if schedule.state == ScheduleState.ENDED:
            raise InvalidError("An ended schedule cannot be paused; edit its rule to continue it")
        now = self._clock()
        paused = replace(schedule, state=ScheduleState.PAUSED, next_run_at=None, updated_at=now)
        return self._runs.save(schedule, paused, [("paused", {})])

    @unit_of_work
    def resume(self, schedule_id: int) -> Schedule:
        """Create runs again. after_completion: without an open run, one is created at once, due on or after
        today. fixed: the next run is the first one after now; times that passed while paused are skipped."""
        schedule = self.get(schedule_id)
        if schedule.state == ScheduleState.ACTIVE:
            return schedule
        if schedule.state == ScheduleState.ENDED:
            raise InvalidError("An ended schedule cannot be resumed; edit its rule to continue it")
        now = self._clock()
        with self._schedules.atomic():
            resumed = self._runs.save(
                schedule, replace(schedule, state=ScheduleState.ACTIVE, updated_at=now), [("resumed", {})]
            )
            return self._runs.start(resumed, self._runs.org_date(now), now)

    # ---------------- trash ----------------

    @unit_of_work
    def delete(self, schedule_id: int) -> Schedule:
        """Move a schedule and all its runs to the trash. It creates no runs there."""
        schedule = self.get(schedule_id)
        now = self._clock()
        with self._schedules.atomic():
            trashed = self._runs.save(
                schedule, replace(schedule, deleted_at=now, next_run_at=None, updated_at=now), [("trashed", {})]
            )
            self._schedules.trash_runs(schedule_id, now, now)
        return trashed

    def _get_trashed(self, schedule_id: int) -> Schedule:
        schedule = self._schedules.get(schedule_id)
        if schedule is None or not self._trash.holds(schedule.deleted_at):
            raise ScheduleNotFoundError(f"Schedule {schedule_id} is not in the trash")
        return schedule

    @unit_of_work
    def restore(self, schedule_id: int) -> Schedule:
        """Bring a schedule back from the trash, with its runs. Like resume, times that passed while it was
        in the trash are skipped."""
        schedule = self._get_trashed(schedule_id)
        now = self._clock()
        with self._schedules.atomic():
            restored = self._runs.save(schedule, replace(schedule, deleted_at=None, updated_at=now), [("restored", {})])
            self._schedules.trash_runs(schedule_id, None, now)
            return self._runs.start(restored, self._runs.org_date(now), now)

    @unit_of_work
    def purge(self, schedule_id: int) -> None:
        """Permanently delete a schedule in the trash, with its runs."""
        self._get_trashed(schedule_id)
        self._schedules.delete(schedule_id)

    def empty_trash(self, before: datetime) -> int:
        """Permanently delete the schedules trashed before `before`, with their runs, in batches."""
        return purge_in_batches(self._unit, lambda: self._schedules.delete_trashed(before, PURGE_BATCH, PURGE_RUNS))

    def purge_expired(self) -> int:
        """Permanently delete schedules that have been in the trash longer than the retention period, with
        their runs."""
        return self.empty_trash(self._trash.since())
