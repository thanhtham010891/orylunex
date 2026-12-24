"""HTTP routes of schedules: CRUD, pause/resume, runs, history and the trash."""

from collections.abc import Callable, Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictInt, StrictStr

from orylunex.core.http import (
    DATE_PATTERN,
    MAX_OFFSET,
    MAX_PAGE_SIZE,
    DueDate,
    Guard,
    Id,
    PathId,
    ResponseModel,
    StrictBody,
    VersionedBody,
    allow_query,
    list_of,
    parse_query_date,
    partial_response,
)
from orylunex.history.models import MAX_HISTORY_PAGE, SCHEDULE_EVENT_TYPES, Via
from orylunex.schedules.models import ScheduleState
from orylunex.schedules.queries import MAX_PREVIEW, ScheduleQueries
from orylunex.schedules.rules import (
    MAX_CRON_LENGTH,
    MAX_INTERVAL,
    MAX_RUNS,
    MAX_SPAN_DAYS,
    MAX_TIMEZONE_LENGTH,
    TIME_PATTERN,
)
from orylunex.schedules.serializer import ScheduleSerializer
from orylunex.schedules.service import ScheduleService
from orylunex.tasks.api import ProjectQuery, parse_project_filter
from orylunex.tasks.inputs import Description, Tags, Title
from orylunex.tasks.models import Priority, TaskStatus
from orylunex.tasks.serializer import ActorRefOut

Weekday = Annotated[StrictInt, Field(ge=0, le=6)]
MAX_RUNS_PAGE = 50  # runs of a schedule in one answer when `limit` is not given


class RuleIn(StrictBody):
    """When runs are created.

    `fixed`: each run is created when its time comes; needs `timezone`, takes `time` (null: date only) and
    `missed` (skip: an open run becomes missed when the next one is due; stack: it stays open).
    `after_completion`: the next run is created when the current one is done or skipped; takes `basis`.
    kind `cron` (fixed only): `expr` (minute hour day-of-month month day-of-week, runs at least 15 minutes
    apart) replaces frequency, interval, weekdays and time.
    A field of the other trigger or kind is refused (422)."""

    trigger: Literal["fixed", "after_completion"]
    kind: Literal["rule", "cron"] = "rule"
    frequency: Literal["daily", "weekly", "monthly", "yearly"] | None = None
    interval: Annotated[StrictInt, Field(ge=1, le=MAX_INTERVAL)] = 1
    weekdays: Annotated[list[Weekday], Field(max_length=7)] = []
    starts_on: DueDate
    until: DueDate | None = None
    max_runs: Annotated[StrictInt, Field(ge=1, le=MAX_RUNS)] | None = None
    span_days: Annotated[StrictInt, Field(ge=0, le=MAX_SPAN_DAYS)] = 0
    basis: Literal["due", "completion"] | None = None
    time: Annotated[StrictStr, Field(pattern=TIME_PATTERN)] | None = None
    timezone: Annotated[StrictStr, Field(max_length=MAX_TIMEZONE_LENGTH)] | None = None
    missed: Literal["skip", "stack"] | None = None
    expr: Annotated[StrictStr, Field(max_length=MAX_CRON_LENGTH)] | None = None

    def to_rule(self) -> dict[str, Any]:
        """The rule for the service: fields not sent (or null) take their default there."""
        return self.model_dump(exclude_unset=True, exclude_none=True)


class PreviewIn(StrictBody):
    """`schedule_id`: the schedule being edited; its next runs go on after its latest run."""

    rule: RuleIn
    count: Annotated[StrictInt, Field(ge=1, le=MAX_PREVIEW)] = 5
    schedule_id: Id | None = None


class TimezoneMove(StrictBody):
    """Move fixed schedules from one IANA zone to another (after the org's zone changed)."""

    from_: Annotated[StrictStr, Field(alias="from", min_length=1, max_length=MAX_TIMEZONE_LENGTH)]
    to: Annotated[StrictStr, Field(min_length=1, max_length=MAX_TIMEZONE_LENGTH)]


class ScheduleCreate(StrictBody):
    title: Title
    description: Description = ""
    tags: Tags = []
    priority: Priority = Priority.MEDIUM
    project_id: Id | None = None
    rule: RuleIn


class ScheduleUpdate(VersionedBody):
    """Only fields sent are changed; `project_id: null` moves to Home. Refused with 409 if `version`
    is not the current version."""

    _non_nullable = ("title", "description", "tags", "priority", "rule")

    title: Title | None = None
    description: Description | None = None
    tags: Tags | None = None
    priority: Priority | None = None
    project_id: Id | None = None
    rule: RuleIn | None = None


class RunPreviewOut(ResponseModel):
    """One upcoming run of a rule: `at` (UTC) and `local` for fixed rules only."""

    due: str
    at: str | None
    local: str | None


class TimezoneMovedOut(ResponseModel):
    changed: int


class RunRefOut(ResponseModel):
    id: int
    run_no: int
    due: str
    due_at: str | None
    timezone: str | None = Field(description="Of a run at a time of day: the time zone `due_at` is shown in.")
    status: TaskStatus
    completed_at: str | None


class ScheduleEventOut(ResponseModel):
    """One entry of a schedule's history. `changes` depends on `type` (see history.models.SCHEDULE_EVENT_TYPES)."""

    id: int
    schedule_id: int
    type: SCHEDULE_EVENT_TYPES
    changes: dict[str, Any]
    created_at: str
    via: Via | None
    actor: ActorRefOut | None


def run_ref(run: dict[str, Any]) -> dict[str, Any]:
    """A run as listed by GET /api/schedules/{id}/runs (the calendar of a schedule), from ScheduleQueries.run_refs."""
    return {
        **run,
        "due": run["due"].isoformat() if run["due"] else None,
        "due_at": run["due_at"].isoformat() if run["due_at"] else None,
        "status": run["status"].value,
        "completed_at": run["completed_at"].isoformat() if run["completed_at"] else None,
    }


def router(
    schedules: ScheduleService,
    queries: ScheduleQueries,
    serializer: ScheduleSerializer,
    guarded: Guard,
    admin: Sequence[DependsParam],
    after_purge: Callable[[], object] = lambda: None,
) -> APIRouter:
    """`after_purge` runs after schedules are permanently deleted (e.g. to remove files of their runs). `admin`: the
    checks of the routes that delete for good, or move every schedule at once."""
    api = APIRouter(prefix="/api")
    one_schedule = partial_response(serializer.model)
    many_schedules = partial_response(list_of(serializer.model))

    @api.get("/schedules", **many_schedules, dependencies=allow_query("project", "state", "limit"))
    def list_schedules(
        response: Response,
        project: ProjectQuery = None,
        state: ScheduleState | None = None,
        limit: Annotated[int | None, Query(ge=1, le=MAX_PAGE_SIZE)] = None,
    ) -> list[dict[str, Any]]:
        """Active schedules, all of them or the first `limit`; how many there are in all is in `X-Total-Count`."""
        project_filter = parse_project_filter(project)

        def run() -> list[dict[str, Any]]:
            response.headers["X-Total-Count"] = str(queries.count(project_filter, state))
            return serializer.many(queries.list(project_filter, state, limit))

        return guarded(run)

    @api.post("/schedules", status_code=201, **one_schedule, dependencies=allow_query())
    def create_schedule(body: ScheduleCreate) -> dict[str, Any]:
        return guarded(
            lambda: serializer.one(
                schedules.add(
                    body.title,
                    body.rule.to_rule(),
                    description=body.description,
                    tags=body.tags,
                    priority=body.priority,
                    project_id=body.project_id,
                )
            )
        )

    @api.post("/schedules/preview", response_model=list[RunPreviewOut], dependencies=allow_query())
    def preview_schedule(body: PreviewIn) -> list[dict[str, Any]]:
        """The next runs a schedule with this rule would have, computed by the scheduler's own code:
        `[{due, at, local}]` (`at` in UTC and `local` in the rule's time zone, for fixed rules only). With
        `schedule_id`, they go on after the runs that schedule already has."""
        return guarded(lambda: queries.preview(body.rule.to_rule(), body.count, body.schedule_id))

    @api.post("/schedules/timezone", response_model=TimezoneMovedOut, dependencies=[*admin, *allow_query()])
    def move_schedule_timezone(body: TimezoneMove) -> dict[str, int]:
        """Every fixed schedule (active or paused, not in the trash) whose rule uses `from` gets `to`, each as a
        rule change; all or nothing. Schedules in other zones are left alone. Returns `{changed}`."""
        return guarded(lambda: {"changed": schedules.move_timezone(body.from_, body.to)})

    @api.get("/schedules/{schedule_id}", **one_schedule, dependencies=allow_query())
    def get_schedule(schedule_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serializer.one(queries.get(schedule_id)))

    @api.patch("/schedules/{schedule_id}", **one_schedule, dependencies=allow_query())
    def update_schedule(schedule_id: PathId, body: ScheduleUpdate) -> dict[str, Any]:
        changes = body.changes()
        if body.rule is not None:
            changes["rule"] = body.rule.to_rule()
        return guarded(lambda: serializer.one(schedules.update(schedule_id, expected_version=body.version, **changes)))

    @api.post("/schedules/{schedule_id}/pause", **one_schedule, dependencies=allow_query())
    def pause_schedule(schedule_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serializer.one(schedules.pause(schedule_id)))

    @api.post("/schedules/{schedule_id}/resume", **one_schedule, dependencies=allow_query())
    def resume_schedule(schedule_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serializer.one(schedules.resume(schedule_id)))

    @api.get(
        "/schedules/{schedule_id}/runs",
        response_model=list[RunRefOut],
        dependencies=allow_query("from", "to", "limit", "offset"),
    )
    def schedule_runs(
        schedule_id: PathId,
        response: Response,
        due_from: Annotated[str | None, Query(alias="from", pattern=DATE_PATTERN)] = None,
        due_to: Annotated[str | None, Query(alias="to", pattern=DATE_PATTERN)] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = MAX_RUNS_PAGE,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """Runs of a schedule, newest first, one page, optionally with a due date in [from, to]. How many there are
        in all is in `X-Total-Count`."""
        start, end = parse_query_date("from", due_from), parse_query_date("to", due_to)

        def run() -> list[dict[str, Any]]:
            runs, total = queries.run_refs(schedule_id, start, end, limit, offset)
            response.headers["X-Total-Count"] = str(total)
            return [run_ref(r) for r in runs]

        return guarded(run)

    @api.get(
        "/schedules/{schedule_id}/history",
        response_model=list[ScheduleEventOut],
        dependencies=allow_query("limit", "offset"),
    )
    def schedule_history(
        schedule_id: PathId,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_PAGE)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """Events of a schedule, newest first. The total number of events is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            events, total = queries.history(schedule_id, limit, offset)
            response.headers["X-Total-Count"] = str(total)
            return [e.to_dict() for e in events]

        return guarded(run)

    @api.delete("/schedules/{schedule_id}", **one_schedule, dependencies=allow_query())
    def delete_schedule(schedule_id: PathId) -> dict[str, Any]:
        """Move a schedule and all its runs to the trash. Returns the trashed schedule (to offer undo)."""
        return guarded(lambda: serializer.one(schedules.delete(schedule_id)))

    @api.post("/schedules/{schedule_id}/restore", **one_schedule, dependencies=allow_query())
    def restore_schedule(schedule_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serializer.one(schedules.restore(schedule_id)))

    # ---------------- trash ----------------

    @api.get("/trash/schedules", **many_schedules, dependencies=allow_query("limit", "offset"))
    def list_trashed_schedules(
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """Schedules in the trash, most recently deleted first, one page; the total is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            # Expired schedules are not listed; the scheduler deletes them (a GET never writes).
            response.headers["X-Total-Count"] = str(queries.trash_count())
            return serializer.many(queries.trash(limit, offset))

        return guarded(run)

    @api.delete("/trash/schedules/{schedule_id}", status_code=204, dependencies=[*admin, *allow_query()])
    def purge_schedule(schedule_id: PathId) -> Response:
        guarded(lambda: schedules.purge(schedule_id))
        guarded(after_purge)  # deletes files: after the lock
        return Response(status_code=204)

    return api
