"""HTTP routes of tasks: CRUD, history, statistics and the trash."""

from collections.abc import Callable, Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from fastapi.params import Depends as DependsParam

from orylunex.core.http import (
    DATE_PATTERN,
    MAX_ID,
    MAX_OFFSET,
    MAX_PAGE_SIZE,
    DueDate,
    Guard,
    Id,
    Omitted,
    PathId,
    ResponseModel,
    StrictBody,
    TimeOfDay,
    VersionedBody,
    allow_query,
    list_of,
    parse_query_date,
    partial_response,
)
from orylunex.history.models import CONVERSATION, EVENT_TYPES, MAX_HISTORY_PAGE, Via
from orylunex.tasks.fields import MAX_TAGS
from orylunex.tasks.inputs import Description, Tag, Tags, Title, UserStatus, UserType
from orylunex.tasks.models import ANY_PROJECT, Page, Priority, ProjectFilter, TaskSearch, TaskType
from orylunex.tasks.queries import TaskQueries
from orylunex.tasks.serializer import ActorRefOut, TaskSerializer
from orylunex.tasks.service import TaskService

MAX_QUERY_LENGTH = 100
PROJECT_FILTER_PATTERN = r"^(none|[1-9][0-9]{0,17})$"
ASSIGNEE_FILTER_PATTERN = r"^([1-9][0-9]{0,17}|[A-Za-z][A-Za-z0-9_.-]{0,39})$"
TYPE_FILTER_PATTERN = r"^(normal|schedule|milestone)(,(normal|schedule|milestone)){0,2}$"

ProjectQuery = Annotated[
    str | None,
    Query(pattern=PROJECT_FILTER_PATTERN, description="Project id, or 'none' for tasks without a project"),
]


def parse_project_filter(value: str | None) -> ProjectFilter:
    if value is None:
        return ANY_PROJECT
    return None if value == "none" else int(value)


class TaskCreate(StrictBody):
    type: UserType = "normal"
    title: Title
    description: Description = ""
    priority: Priority = Priority.MEDIUM
    due: DueDate | None = None
    tags: Tags = []
    project_id: Id | None = None
    start_date: DueDate | None = None
    start_time: TimeOfDay | None = None
    due_time: TimeOfDay | None = None
    assignee_id: Id | None = None


class TaskUpdate(VersionedBody):
    """Only fields sent are changed. `due: null` clears the due date (and its time). `project_id` files a task of
    Home in a project; a task never leaves its project (422). `start_time` and `due_time` ('HH:MM') need their date;
    null means the whole day. `status_id`, a status of the task's project, sets the status and its category; `status`
    alone picks the category's default status. `resume_on`, a day after today, makes a pending task return by itself
    to the status it left on that day; null: it waits. `assignee_id`: an actor (GET /api/actors); null: nobody.
    Refused with 409 if `version` is not the current version."""

    _non_nullable = ("title", "priority", "status", "description", "tags", "status_id")

    title: Title | None = None
    description: Description | None = None
    priority: Priority | None = None
    due: DueDate | None = None
    tags: Tags | None = None
    status: UserStatus | None = None
    status_id: Id | None = None
    project_id: Id | None = None
    start_date: DueDate | None = None
    start_time: TimeOfDay | None = None
    due_time: TimeOfDay | None = None
    resume_on: DueDate | None = None
    assignee_id: Id | None = None


class TaskEventOut(ResponseModel):
    """One entry of a task's activity. `changes` depends on `type` (see history.models.EVENT_TYPES). `actor`: who
    made it; null for Orylunex itself (`via` "scheduler"), or an assistant that did not name itself."""

    id: int
    task_id: int
    type: EVENT_TYPES
    changes: dict[str, Any]
    created_at: str
    via: Via | None
    actor: ActorRefOut | None


class TagOut(ResponseModel):
    """A tag in use, and how many tasks outside the trash have it."""

    name: str
    tasks: int


class StatsOut(ResponseModel):
    """Task counts per status; `by_status` (project status id -> count) only with a project filter."""

    total: int
    open: int
    in_progress: int
    pending: int
    done: int
    missed: int
    skipped: int
    percent_done: int
    by_status: dict[int, int] | Omitted = None
    overdue: int


class TrashEmptiedOut(ResponseModel):
    deleted: int


def router(
    tasks: TaskService,
    queries: TaskQueries,
    serializer: TaskSerializer,
    guarded: Guard,
    admin: Sequence[DependsParam],
    after_purge: Callable[[], object] = lambda: None,
) -> APIRouter:
    """`after_purge` runs after tasks are permanently deleted (e.g. to remove files nobody refers to).
    `admin`: the checks of the routes that delete for good.
    Expired items are purged by the scheduler (app.py)."""
    api = APIRouter(prefix="/api")
    serialize_task, serialize_tasks = serializer.one, serializer.many
    # `purge_at` is sent only for tasks in the trash.
    one_task = partial_response(serializer.model)
    many_tasks = partial_response(list_of(serializer.model))

    @api.get(
        "/tasks",
        **many_tasks,
        dependencies=allow_query(
            "status",
            "type",
            "schedule_id",
            "q",
            "project",
            "priority",
            "tag",
            "due_from",
            "due_to",
            "sort",
            "order",
            "limit",
            "offset",
            "status_id",
            "overdue",
            "assignee",
            repeatable=("tag",),
        ),
    )
    def list_tasks(
        response: Response,
        status: Literal["all", "unfinished", "open", "in_progress", "pending", "done", "missed", "skipped"] = "all",
        type: Annotated[
            str | None, Query(pattern=TYPE_FILTER_PATTERN, description="Comma-separated task types")
        ] = None,
        schedule_id: Annotated[int | None, Query(ge=1, le=MAX_ID, description="Only the runs of this schedule")] = None,
        q: Annotated[str, Query(max_length=MAX_QUERY_LENGTH)] = "",
        project: ProjectQuery = None,
        priority: Priority | None = None,
        tag: Annotated[
            list[Tag] | None, Query(max_length=MAX_TAGS, description="Only the tasks with every one of these tags")
        ] = None,
        due_from: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        due_to: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        sort: Literal[
            "default", "created_at", "updated_at", "completed_at", "due", "priority", "title", "manual"
        ] = "default",
        order: Literal["asc", "desc"] = "asc",
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
        status_id: Annotated[
            int | None, Query(ge=1, le=MAX_ID, description="Only tasks in this project status")
        ] = None,
        overdue: Annotated[bool, Query(description="Only unfinished tasks due before the org's date")] = False,
        assignee: Annotated[
            str | None,
            Query(
                pattern=ASSIGNEE_FILTER_PATTERN,
                description="An actor's id or name (any case), 'me' (the signed-in person) or 'none' (nobody's tasks)",
            ),
        ] = None,
    ) -> list[dict[str, Any]]:
        """Filtered, sorted, paginated task list. The total number of matches is in `X-Total-Count`, on the first page
        (`offset` 0) only.
        sort=manual needs `project`: each project, and Home, has its own order.
        status=all leaves out runs that are no longer open, unless `schedule_id` is given; status=unfinished keeps the
        tasks in Open, In progress or Pending."""
        search = TaskSearch(
            status=status,
            q=q,
            types=[TaskType(t) for t in type.split(",")] if type else [],
            schedule_id=schedule_id,
            project=parse_project_filter(project),
            priority=priority,
            tags=tag or [],
            due_from=parse_query_date("due_from", due_from),
            due_to=parse_query_date("due_to", due_to),
            status_id=status_id,
            overdue=overdue,
            assignee=int(assignee) if assignee and assignee.isdigit() else assignee,
        )
        page = Page(sort=sort, order=order, limit=limit, offset=offset)

        def run() -> list[dict[str, Any]]:
            # Counted on the first page only: a list loaded further asks for the next page, and counting a search
            # costs as much as finding a page of it.
            if offset == 0:
                response.headers["X-Total-Count"] = str(queries.count(search))
            return serialize_tasks(queries.query(search, page))

        return guarded(run)

    @api.post("/tasks", status_code=201, **one_task, dependencies=allow_query())
    def create_task(body: TaskCreate) -> dict[str, Any]:
        return guarded(
            lambda: serialize_task(
                tasks.add(
                    body.title,
                    body.priority,
                    body.due,
                    body.tags,
                    body.description,
                    body.project_id,
                    start_date=body.start_date,
                    type=TaskType(body.type),
                    start_time=body.start_time,
                    due_time=body.due_time,
                    assignee_id=body.assignee_id,
                )
            )
        )

    @api.get("/tasks/{task_id}", **one_task, dependencies=allow_query())
    def get_task(task_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serialize_task(queries.get(task_id)))

    @api.patch("/tasks/{task_id}", **one_task, dependencies=allow_query())
    def update_task(task_id: PathId, body: TaskUpdate) -> dict[str, Any]:
        changes = body.changes()
        return guarded(lambda: serialize_task(tasks.update(task_id, expected_version=body.version, **changes)))

    @api.get(
        "/tasks/{task_id}/history",
        response_model=list[TaskEventOut],
        dependencies=allow_query("limit", "offset", "part"),
    )
    def task_history(
        task_id: PathId,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_PAGE)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
        part: Annotated[
            Literal["conversation", "changes", "story"] | None,
            Query(
                description="Only the comments, questions and answers; or only the other events; or `story`: the first,"
                " and when it was made, and changed its status or its assignee"
            ),
        ] = None,
    ) -> list[dict[str, Any]]:
        """Activity of a task, newest first. The total number of events (of the part asked) is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            only = CONVERSATION if part == "conversation" else ()
            without = CONVERSATION if part == "changes" else ()
            events, total = queries.history(task_id, limit, offset, only=only, without=without, story=part == "story")
            response.headers["X-Total-Count"] = str(total)
            return [e.to_dict() for e in events]

        return guarded(run)

    @api.delete("/tasks/{task_id}", **one_task, dependencies=allow_query("version"))
    def delete_task(
        task_id: PathId,
        version: Annotated[int, Query(ge=1, description="The version the deletion is based on: 409 if outdated")],
    ) -> dict[str, Any]:
        """Move a task to the trash. Returns the trashed task (use it to offer undo)."""
        return guarded(lambda: serialize_task(tasks.delete(task_id, expected_version=version)))

    @api.post("/tasks/{task_id}/restore", **one_task, dependencies=allow_query())
    def restore_task(task_id: PathId) -> dict[str, Any]:
        return guarded(lambda: serialize_task(tasks.restore(task_id)))

    @api.get("/stats", response_model=StatsOut, response_model_exclude_unset=True, dependencies=allow_query("project"))
    def stats(project: ProjectQuery = None) -> dict[str, Any]:
        project_filter = parse_project_filter(project)
        return guarded(lambda: queries.stats(today=queries.today(), project=project_filter))

    @api.get("/tags", response_model=list[TagOut], dependencies=allow_query())
    def list_tags() -> list[dict[str, Any]]:
        """The tags of the tasks outside the trash, each with how many tasks have it: most used first, at most 200.
        Offered while typing a tag, so the same one is not written two ways."""
        return guarded(lambda: [{"name": name, "tasks": count} for name, count in queries.tags()])

    # ---------------- trash ----------------

    @api.get("/trash", **many_tasks, dependencies=allow_query("limit", "offset"))
    def list_trash(
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """Tasks in the trash, most recently deleted first, one page; the total is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            # Expired tasks are not listed; the scheduler deletes them (a GET never writes).
            response.headers["X-Total-Count"] = str(queries.trash_count())
            return serialize_tasks(queries.trash(limit, offset))

        return guarded(run)

    @api.delete("/trash/{task_id}", status_code=204, dependencies=[*admin, *allow_query()])
    def purge_task(task_id: PathId) -> Response:
        guarded(lambda: tasks.purge(task_id))
        guarded(after_purge)  # deletes files: after the lock
        return Response(status_code=204)

    @api.delete("/trash", response_model=TrashEmptiedOut, dependencies=[*admin, *allow_query()])
    def empty_trash() -> dict[str, int]:
        try:
            deleted = guarded(tasks.empty_trash)
        finally:  # a failure keeps the batches before it: their files go too
            guarded(after_purge)  # deletes files: after the lock
        return {"deleted": deleted}

    return api
