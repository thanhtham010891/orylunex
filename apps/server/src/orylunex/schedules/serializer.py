"""The JSON form of schedules, and what they add to the tasks that are their runs."""

from typing import Annotated, Any, Literal

from pydantic import Field, create_model

from orylunex.core.http import Omitted, ResponseModel, list_of
from orylunex.projects.api import ProjectSummaryOut, project_summary
from orylunex.projects.service import ProjectService
from orylunex.schedules.models import Schedule, ScheduleState
from orylunex.schedules.queries import ScheduleQueries
from orylunex.tasks.models import Priority
from orylunex.tasks.serializer import TaskFields, TaskSerializer


class PatternRuleOut(ResponseModel):
    """A rule of kind `rule` (schedules.rules). `basis` only with trigger after_completion; `time`, `timezone`
    and `missed` only with trigger fixed."""

    trigger: Literal["fixed", "after_completion"]
    kind: Literal["rule"]
    frequency: Literal["daily", "weekly", "monthly", "yearly"]
    interval: int
    weekdays: list[int]
    starts_on: str
    until: str | None
    max_runs: int | None
    span_days: int
    basis: Literal["due", "completion"] | Omitted = None
    time: str | None = None
    timezone: str | Omitted = None
    missed: Literal["skip", "stack"] | Omitted = None


class CronRuleOut(ResponseModel):
    """A rule of kind `cron` (fixed trigger only)."""

    trigger: Literal["fixed"]
    kind: Literal["cron"]
    expr: str
    starts_on: str
    until: str | None
    max_runs: int | None
    span_days: int
    timezone: str
    missed: Literal["skip", "stack"]


class RunCountsOut(ResponseModel):
    """Runs per status (a run is never pending)."""

    open: int
    in_progress: int
    done: int
    missed: int
    skipped: int


class ScheduleBaseOut(ResponseModel):
    """The fields of every schedule; ScheduleSerializer.model adds `purge_at` and `open_runs`."""

    id: int
    title: str
    description: str
    tags: list[str]
    priority: Priority
    project_id: int | None
    rule: Annotated[PatternRuleOut | CronRuleOut, Field(discriminator="kind")]
    state: ScheduleState
    next_run_at: str | None
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int
    project: ProjectSummaryOut | None
    run_count: int
    counts: RunCountsOut
    percent_done: int
    streak: int
    next_due: str | None


class ScheduleTaskFields(ResponseModel):
    schedule_timezone: str | None = Field(
        description="For a run at a time of day: its schedule's time zone when it was made, in which `due_at` is shown."
    )


def task_fields(queries: ScheduleQueries) -> TaskFields:
    """`schedule_timezone`: the time zone of the schedule of each serialized run that has a time."""

    def fields(ids: list[int]) -> dict[int, dict[str, Any]]:
        zones = queries.run_timezones(ids)
        return {i: {"schedule_timezone": zones.get(i)} for i in ids}

    return TaskFields(ScheduleTaskFields, fields)


class ScheduleSerializer:
    """The JSON form of schedules: stored fields, `project`, the run summary (counts, streak, next due)
    and, for schedules in the trash, `purge_at`. `one` adds the open runs, serialized as tasks."""

    def __init__(self, schedules: ScheduleQueries, projects: ProjectService, tasks: TaskSerializer):
        self._schedules = schedules
        self._projects = projects
        self._tasks = tasks
        # ScheduleOut, the response model of one schedule: `purge_at` in the trash only, `open_runs` from `one` only.
        # `open_runs` goes through a dict: its type is built at run time, which type checkers refuse as a field type.
        open_runs: dict[str, Any] = {"open_runs": (list_of(tasks.model) | Omitted, None)}
        self.model = create_model(
            "ScheduleOut",
            __base__=ScheduleBaseOut,
            __doc__="A schedule as the API returns it.",
            purge_at=(str | Omitted, None),
            **open_runs,
        )

    def many(self, items: list[Schedule]) -> list[dict[str, Any]]:
        by_id = {p.id: p for p in self._projects.many({s.project_id for s in items if s.project_id is not None})}
        summaries = self._schedules.summaries(items)
        result = []
        for s in items:
            data = {**s.to_dict(), "project": project_summary(by_id.get(s.project_id)), **summaries[s.stored_id]}
            if s.in_trash and (purge_at := self._schedules.purge_at(s)) is not None:
                data["purge_at"] = purge_at.isoformat()
            result.append(data)
        return result

    def one(self, schedule: Schedule) -> dict[str, Any]:
        data = self.many([schedule])[0]
        if not schedule.in_trash:
            data["open_runs"] = self._tasks.many(self._schedules.open_runs(schedule.stored_id))
        return data
