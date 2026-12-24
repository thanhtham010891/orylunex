"""HTTP routes of the timeline, and the JSON form of a plan."""

from contextlib import nullcontext
from datetime import date
from threading import Lock
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import Field, StrictBool, model_validator

from orylunex.core.busy import LOCK_WAIT_S, held
from orylunex.core.errors import InvalidError
from orylunex.core.http import (
    DATE_PATTERN,
    DueDate,
    Guard,
    Id,
    PathId,
    ResponseModel,
    StrictBody,
    allow_query,
    parse_query_date,
)
from orylunex.tasks.api import ProjectQuery, parse_project_filter
from orylunex.tasks.models import ANY_PROJECT, Priority, TaskStatus, TaskType, time_text
from orylunex.timeline.models import Plan
from orylunex.timeline.queries import TimelineQueries
from orylunex.timeline.service import TimelineService
from orylunex.timeline.shift import MAX_FOLLOWERS, ShiftService


class DateRangeOut(ResponseModel):
    start: str
    end: str


class TimelineTaskOut(ResponseModel):
    """A dated task: its bar, its blockers inside the timeline and its slack (None for finished tasks)."""

    id: int
    title: str
    type: TaskType
    status: TaskStatus
    status_id: int | None
    priority: Priority
    project_id: int | None
    start_date: str | None
    start_time: str | None
    due: str
    due_time: str | None
    duration_days: int
    work_days: int
    blocked_by: list[int]
    slack_days: int | None
    critical: bool
    baseline_start: str | None = Field(description="Its start date in the project's baseline")
    baseline_due: str | None = Field(description="Its due date in the project's baseline; null: not in it")
    slip_days: int | None = Field(description="Working days its due date is later than in the baseline")


class UnscheduledTaskOut(ResponseModel):
    id: int
    title: str
    type: TaskType
    status: TaskStatus


class TaskRefOut(ResponseModel):
    id: int
    title: str


class TimelineWarningOut(ResponseModel):
    """A task that begins before one of its unfinished blockers ends."""

    type: Literal["starts_before_blocker_due"]
    task: TaskRefOut
    blocker: TaskRefOut
    starts: str
    starts_time: str | None
    blocker_due: str
    blocker_due_time: str | None


class TimelineHolidayOut(ResponseModel):
    date: str
    name: str


class BaselineSummaryOut(ResponseModel):
    """When the project's baseline was saved, its last due date then and now, and the working days between them
    (negative when the plan now ends earlier)."""

    saved_at: str
    end: str
    end_now: str | None
    slip_days: int | None


class TimelineOut(ResponseModel):
    """Dated tasks, undated ones, warnings, the project's baseline, the critical path (in working days) and the days
    off used."""

    range: DateRangeOut | None
    tasks: list[TimelineTaskOut]
    unscheduled: list[UnscheduledTaskOut]
    warnings: list[TimelineWarningOut]
    baseline: BaselineSummaryOut | None
    critical_path: list[int]
    critical_path_days: int
    working_days: list[int]
    holidays: list[TimelineHolidayOut]


class BaselineSavedOut(ResponseModel):
    saved_at: str
    tasks: int


class SeenTask(StrictBody):
    """A task of the preview, at the version the preview showed."""

    id: Id
    version: Id


class ShiftIn(StrictBody):
    """The due date of the task moved from `old_date` to `new_date`: the tasks that follow it move by as many working
    days. With `dry_run`, nothing is saved. Without it, `tasks` lists each task of the preview with its version, and
    `plan` is the preview's: if the tasks to move, one of their versions, or where they land differ, none moves (409
    `followers_changed`)."""

    old_date: DueDate
    new_date: DueDate
    dry_run: StrictBool = False
    tasks: Annotated[list[SeenTask], Field(max_length=MAX_FOLLOWERS)] | None = None
    plan: Annotated[str, Field(min_length=1, max_length=64)] | None = None

    @model_validator(mode="after")
    def _tasks_with_a_move(self) -> "ShiftIn":
        if self.dry_run != (self.tasks is None) or self.dry_run != (self.plan is None):
            raise InvalidError(
                "tasks, plan: send the tasks of the preview with their versions, and its plan, to move them; neither"
                " with dry_run"
            )
        if self.tasks is not None and len({t.id for t in self.tasks}) != len(self.tasks):
            raise InvalidError("tasks: a task is given more than once")
        return self

    def seen(self) -> dict[int, int]:
        return {t.id: t.version for t in self.tasks or []}


class DateChangeOut(ResponseModel):
    from_: str = Field(alias="from")
    to: str


class ShiftedTaskOut(ResponseModel):
    """A task that moves, and how its dates change (null: it has no such date)."""

    id: int
    title: str
    project_id: int | None
    start_date: DateChangeOut | None
    due: DateChangeOut | None
    version: int


class ShiftOut(ResponseModel):
    """`days`: working days between the two dates, negative when earlier; `last_due`: the latest due date of the
    tasks that move, before and after; `plan`: this move, to send back to make it."""

    days: int
    tasks: list[ShiftedTaskOut]
    last_due: DateChangeOut | None
    plan: str


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def to_json(plan: Plan) -> dict[str, Any]:
    """A plan as TimelineOut."""
    baseline = plan.baseline
    return {
        "range": {"start": plan.span[0].isoformat(), "end": plan.span[1].isoformat()} if plan.span else None,
        "tasks": [
            {
                "id": bar.task.id,
                "title": bar.task.title,
                "type": bar.task.type.value,
                "status": bar.task.status.value,
                "status_id": bar.task.status_id,
                "priority": bar.task.priority.value,
                "project_id": bar.task.project_id,
                "start_date": _iso(bar.task.start_date),
                "start_time": time_text(bar.task.start_time),
                "due": bar.due.isoformat(),
                "due_time": time_text(bar.task.due_time),
                "duration_days": bar.duration_days,
                "work_days": bar.work_days,
                "blocked_by": bar.blocked_by,
                "slack_days": bar.slack_days,
                "critical": bar.critical,
                "baseline_start": _iso(bar.baseline_start),
                "baseline_due": _iso(bar.baseline_due),
                "slip_days": bar.slip_days,
            }
            for bar in plan.bars
        ],
        "unscheduled": [
            {"id": t.id, "title": t.title, "type": t.type.value, "status": t.status.value} for t in plan.unscheduled
        ],
        "warnings": [conflict.to_dict() for conflict in plan.conflicts],
        "baseline": {
            "saved_at": baseline.saved_at.isoformat(),
            "end": baseline.end.isoformat(),
            "end_now": _iso(baseline.end_now),
            "slip_days": baseline.slip_days,
        }
        if baseline
        else None,
        "critical_path": plan.critical_path,
        "critical_path_days": plan.critical_path_days,
        "working_days": plan.working_days,
        "holidays": [{"date": day.isoformat(), "name": name} for day, name in plan.holidays.items()],
    }


def router(queries: TimelineQueries, timeline: TimelineService, shift: ShiftService, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")
    whole = Lock()

    @api.get("/timeline", response_model=TimelineOut, dependencies=allow_query("project", "done_since"))
    def get_timeline(
        project: ProjectQuery = None,
        done_since: Annotated[
            str | None,
            Query(
                pattern=DATE_PATTERN,
                description="Leave out the finished tasks due before this day (without a due date: finished before"
                " it); every unfinished task stays",
            ),
        ] = None,
    ) -> Response:
        """Scheduled tasks with their dependencies, schedule warnings and the critical path."""
        project_filter = parse_project_filter(project)
        since = parse_query_date("done_since", done_since)

        def built() -> str:
            # The timeline of all tasks costs much processor time: one at a time, or a few would slow all else down.
            with held(whole, LOCK_WAIT_S) if project_filter is ANY_PROJECT else nullcontext():
                return TimelineOut.model_validate(to_json(queries.build(project_filter, since))).model_dump_json()

        return Response(guarded(built), media_type="application/json")

    @api.post("/projects/{project_id}/baseline", response_model=BaselineSavedOut, dependencies=allow_query())
    def save_baseline(project_id: PathId) -> dict[str, Any]:
        """Keep the start and due dates of the project's dated tasks as its baseline, in place of the one before."""
        return guarded(lambda: timeline.save_baseline(project_id))

    @api.delete("/projects/{project_id}/baseline", status_code=204, dependencies=allow_query())
    def clear_baseline(project_id: PathId) -> Response:
        guarded(lambda: timeline.clear_baseline(project_id))
        return Response(status_code=204)

    @api.post(
        "/tasks/{task_id}/followers/shift",
        response_model=ShiftOut,
        response_model_by_alias=True,
        dependencies=allow_query(),
    )
    def shift_followers(task_id: PathId, body: ShiftIn) -> dict[str, Any]:
        """Move the unfinished tasks that wait for this one, directly or not, as its due date moved. Finished tasks,
        and what follows them, stay. All or none: one refused task refuses all."""
        if body.dry_run:
            return guarded(lambda: shift.preview(task_id, body.old_date, body.new_date))
        plan = body.plan or ""
        return guarded(lambda: shift.shift(task_id, body.old_date, body.new_date, body.seen(), plan))

    return api
