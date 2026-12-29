"""HTTP route of the daily backups: how they go. Nothing here makes, reads or deletes one."""

from collections.abc import Sequence

from fastapi import APIRouter
from fastapi.params import Depends as DependsParam

from orylunex.backups.service import BackupService
from orylunex.core.http import ResponseModel, allow_query


class BackupsOut(ResponseModel):
    """`kept`: how many daily backups are kept, 0 when none is made. `latest`: the day of the newest, null when none is
    known. `missing_files`: the attached files it names and does not have. `problem`: why today has none."""

    kept: int
    folder: str
    latest: str | None
    missing_files: int
    problem: str | None


def router(backups: BackupService, admin: Sequence[DependsParam]) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/backups", response_model=BackupsOut, dependencies=[*admin, *allow_query()])
    def get_backups() -> dict[str, object]:
        now = backups.status
        return {
            "kept": now.kept,
            "folder": str(now.folder),
            "latest": now.latest.isoformat() if now.latest else None,
            "missing_files": now.missing_files,
            "problem": now.problem,
        }

    return api
