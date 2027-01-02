"""HTTP routes of projects."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictInt, StrictStr

from orylunex.core.http import (
    MAX_ID,
    MAX_OFFSET,
    Guard,
    PathId,
    ResponseModel,
    StrictBody,
    VersionedBody,
    allow_query,
)
from orylunex.core.status import StatusCategory
from orylunex.history.models import MAX_HISTORY_PAGE, PROJECT_EVENT_TYPES, BriefTexts, Via
from orylunex.projects.models import (
    MAX_CODE_LENGTH,
    MAX_PROJECT_STATUSES,
    MAX_STATUS_NAME_LENGTH,
    Project,
    ProjectStatus,
)
from orylunex.projects.service import MAX_PROJECT_DESCRIPTION_LENGTH, MAX_PROJECT_NAME_LENGTH, ProjectService

Color = Literal["slate", "red", "orange", "amber", "green", "teal", "blue", "indigo", "violet", "pink"]


# Any case: it is stored in upper case. A code of the wrong form is refused by the service, with its rule.
Code = Annotated[StrictStr, Field(max_length=MAX_CODE_LENGTH)]


class ProjectCreate(StrictBody):
    """`code`: how agents name the project, unique in any case; left out, it is made from the name."""

    name: Annotated[StrictStr, Field(max_length=MAX_PROJECT_NAME_LENGTH)]
    description: Annotated[StrictStr, Field(max_length=MAX_PROJECT_DESCRIPTION_LENGTH)] = ""
    color: Color = "indigo"
    code: Code | None = None


class ProjectUpdate(VersionedBody):
    _non_nullable = ("name", "description", "color", "code")

    name: Annotated[StrictStr, Field(max_length=MAX_PROJECT_NAME_LENGTH)] | None = None
    description: Annotated[StrictStr, Field(max_length=MAX_PROJECT_DESCRIPTION_LENGTH)] | None = None
    color: Color | None = None
    code: Code | None = None


class StatusIn(StrictBody):
    """One status of a project. Without `id` it is added; the category of an existing status never changes."""

    id: Annotated[StrictInt, Field(ge=1, le=MAX_ID)] | None = None
    name: Annotated[StrictStr, Field(max_length=MAX_STATUS_NAME_LENGTH)]
    color: Color
    category: Literal["open", "in_progress", "pending", "done"]


class StatusesUpdate(StrictBody):
    """The whole list of a project's statuses, in the order to show inside each category. Statuses left out
    are deleted; their tasks move to the first remaining status of the same category. Refused with 409 if
    `version` is not the project's current version."""

    version: Annotated[StrictInt, Field(ge=1)]
    statuses: Annotated[list[StatusIn], Field(min_length=1, max_length=MAX_PROJECT_STATUSES)]


class PauseIn(StrictBody):
    """Refused with 409 if `version` is not the project's current version."""

    version: Annotated[StrictInt, Field(ge=1)]


class ProjectStatusOut(ResponseModel):
    id: int
    name: str
    color: Color
    category: StatusCategory
    position: int


class ProjectSummaryOut(ResponseModel):
    id: int
    name: str
    color: Color


class ProjectOut(ResponseModel):
    """A project with its task counts (active tasks) and its statuses in display order."""

    id: int
    code: str
    name: str
    description: str
    color: Color
    created_at: str
    updated_at: str
    description_updated_at: str | None
    agents_paused_at: str | None
    version: int
    task_count: int
    unfinished_count: int
    statuses: list[ProjectStatusOut]


class EventActorOut(ResponseModel):
    """Who made a change: a person or an agent."""

    id: int
    name: str
    kind: Literal["human", "agent"]


class ProjectEventOut(ResponseModel):
    """One entry of a project's own history. `changes` depends on `type` (see history.models.PROJECT_EVENT_TYPES).
    `actor`: who made it; null for a change recorded without one. `text_kept`: the description this change replaced
    can be read at `/history/{event_id}`."""

    id: int
    project_id: int
    type: PROJECT_EVENT_TYPES
    changes: dict[str, Any]
    created_at: str
    via: Via | None
    actor: EventActorOut | None
    text_kept: bool


class BriefTextsOut(ResponseModel):
    """A project's description before and after one change of it. `after`: null when that text was not kept."""

    before: str
    after: str | None


NO_TASKS = {"task_count": 0, "unfinished_count": 0}


def project_summary(project: Project | None) -> dict[str, Any] | None:
    return {"id": project.id, "name": project.name, "color": project.color} if project else None


def serialize_project(
    project: Project, counts: dict[int, dict[str, int]], statuses: list[ProjectStatus]
) -> dict[str, Any]:
    return {
        **project.to_dict(),
        **(counts.get(project.id, NO_TASKS) if project.id is not None else NO_TASKS),
        "statuses": [s.to_dict() for s in statuses if s.project_id == project.id],
    }


def serialize_one(projects: ProjectService, project: Project) -> dict[str, Any]:
    """A project with its own counts and statuses only: as cheap in a large org as in a small one."""
    ids = [project.id] if project.id is not None else []
    return serialize_project(project, projects.task_counts(project.id), projects.statuses_of(ids))


def router(projects: ProjectService, guarded: Guard, admin: Sequence[DependsParam]) -> APIRouter:
    """`admin`: the checks of the route that deletes a project."""
    api = APIRouter(prefix="/api")

    @api.get("/projects", response_model=list[ProjectOut], dependencies=allow_query())
    def list_projects() -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            counts, statuses = projects.task_counts(), projects.statuses()
            return [serialize_project(p, counts, statuses) for p in projects.list()]

        return guarded(run)

    def one(project: Project) -> dict[str, Any]:
        return serialize_one(projects, project)

    @api.post("/projects", status_code=201, response_model=ProjectOut, dependencies=allow_query())
    def create_project(body: ProjectCreate) -> dict[str, Any]:
        return guarded(lambda: one(projects.add(body.name, body.description, body.color, body.code)))

    @api.get("/projects/{project_id}", response_model=ProjectOut, dependencies=allow_query())
    def get_project(project_id: PathId) -> dict[str, Any]:
        return guarded(lambda: one(projects.get(project_id)))

    @api.patch("/projects/{project_id}", response_model=ProjectOut, dependencies=allow_query())
    def update_project(project_id: PathId, body: ProjectUpdate) -> dict[str, Any]:
        changes = body.changes()
        return guarded(lambda: one(projects.update(project_id, expected_version=body.version, **changes)))

    @api.post("/projects/{project_id}/pause", response_model=ProjectOut, dependencies=allow_query())
    def pause_agents(project_id: PathId, body: PauseIn) -> dict[str, Any]:
        """Pause the project's agents: every change they would make there is refused until it is resumed; they still
        read it."""
        return guarded(lambda: one(projects.set_agents_paused(project_id, True, body.version)))

    @api.post("/projects/{project_id}/resume", response_model=ProjectOut, dependencies=allow_query())
    def resume_agents(project_id: PathId, body: PauseIn) -> dict[str, Any]:
        """Let the project's agents change it again."""
        return guarded(lambda: one(projects.set_agents_paused(project_id, False, body.version)))

    @api.put("/projects/{project_id}/statuses", response_model=ProjectOut, dependencies=allow_query())
    def set_statuses(project_id: PathId, body: StatusesUpdate) -> dict[str, Any]:
        """Replace the project's statuses. Each category needs at least one."""
        items = [s.model_dump() for s in body.statuses]
        return guarded(lambda: one(projects.set_statuses(project_id, body.version, items)))

    @api.get("/projects/{project_id}/statuses/usage", response_model=dict[int, int], dependencies=allow_query())
    def status_usage(project_id: PathId) -> dict[int, int]:
        """{status_id: number of tasks}, trash included, for the statuses that have tasks."""
        return guarded(lambda: projects.status_usage(project_id))

    @api.get(
        "/projects/{project_id}/history",
        response_model=list[ProjectEventOut],
        dependencies=allow_query("limit", "offset"),
    )
    def project_history(
        project_id: PathId,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_PAGE)] = 50,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """Who changed the project's description or the configuration of its orbit, paused its agents or resumed them,
        and when, newest first. The total is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            events, total = projects.history(project_id, limit, offset)
            response.headers["X-Total-Count"] = str(total)
            return [e.to_dict() for e in events]

        return guarded(run)

    @api.get("/projects/{project_id}/history/{event_id}", response_model=BriefTextsOut, dependencies=allow_query())
    def old_description(project_id: PathId, event_id: PathId) -> BriefTexts:
        """The description before and after one change of it. 404 when the text before it was not kept: only the newest
        50 of a project are, and none from before version 0.2.2."""
        return guarded(lambda: projects.brief_texts(project_id, event_id))

    @api.delete("/projects/{project_id}", status_code=204, dependencies=[*admin, *allow_query()])
    def delete_project(project_id: PathId) -> Response:
        """Delete a project. Its tasks and schedules move to the trash (a task never leaves its project);
        restored, they land in Home. So do the pages of its wiki, which are restored to a project."""
        guarded(lambda: projects.delete(project_id))
        return Response(status_code=204)

    return api
