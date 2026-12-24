"""HTTP routes of reports: the people read them on the project's page; only the PM of its agents posts them."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response

from orylunex.actors.models import ActorKind
from orylunex.core.http import MAX_OFFSET, Guard, PathId, ResponseModel, allow_query
from orylunex.reports.service import ReportService

MAX_REPORTS_PAGE = 50


class ReportAuthorOut(ResponseModel):
    id: int
    name: str
    kind: ActorKind


class ReportOut(ResponseModel):
    """A report about a project, as it was posted; `author` is null for an agent since deleted."""

    id: int
    project_id: int
    author: ReportAuthorOut | None
    title: str
    body: str
    created_at: datetime


def router(reports: ReportService, guarded: Guard) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get(
        "/projects/{project_id}/reports", response_model=list[ReportOut], dependencies=allow_query("limit", "offset")
    )
    def list_reports(
        project_id: PathId,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=MAX_REPORTS_PAGE)] = 10,
        offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    ) -> list[dict[str, Any]]:
        """The reports of a project, the newest first; how many it has in all is in `X-Total-Count`."""

        def run() -> list[dict[str, Any]]:
            found, total = reports.list(project_id, limit, offset)
            response.headers["X-Total-Count"] = str(total)
            return [r.to_dict() for r in found]

        return guarded(run)

    return api
