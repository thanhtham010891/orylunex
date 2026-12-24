"""HTTP routes of the org's settings."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from fastapi.params import Depends as DependsParam
from pydantic import Field, StrictBool, StrictInt, StrictStr

from orylunex.core.http import DueDate, Guard, Id, ResponseModel, StrictBody, VersionedBody, allow_query
from orylunex.core.status import StatusCategory
from orylunex.schedules.rules import MAX_TIMEZONE_LENGTH
from orylunex.settings.models import (
    MAX_HOLIDAY_NAME,
    MAX_HOLIDAYS,
    MAX_TRASH_RETENTION_DAYS,
    MIN_TRASH_RETENTION_DAYS,
    OrgSettings,
)
from orylunex.settings.service import SettingsService


class SettingsUpdate(VersionedBody):
    """Only fields sent are changed; saving confirms the settings. Refused with 409 if `version` is not the
    current version, 422 for an unknown time zone or a value out of range."""

    _non_nullable = ("timezone", "week_start", "trash_retention_days", "working_days")

    timezone: Annotated[StrictStr, Field(min_length=1, max_length=MAX_TIMEZONE_LENGTH)] | None = None
    week_start: Annotated[StrictInt, Field(description="0 Monday, 6 Sunday")] | None = None
    trash_retention_days: (
        Annotated[StrictInt, Field(ge=MIN_TRASH_RETENTION_DAYS, le=MAX_TRASH_RETENTION_DAYS)] | None
    ) = None
    working_days: (
        Annotated[
            list[Annotated[StrictInt, Field(ge=0, le=6)]],
            Field(min_length=1, max_length=7, description="Distinct weekdays, 0 Monday … 6 Sunday"),
        ]
        | None
    ) = None


class HolidayIn(StrictBody):
    date: DueDate
    name: Annotated[StrictStr, Field(min_length=1, max_length=MAX_HOLIDAY_NAME)]
    yearly: StrictBool = False


# A project's limits (projects.models), repeated here since settings does not import projects; the service checks
# them again with the projects' rules.
class DefaultStatusIn(StrictBody):
    name: Annotated[StrictStr, Field(max_length=30)]
    color: StrictStr
    category: Literal["open", "in_progress", "pending", "done"]


class DefaultStatusesUpdate(StrictBody):
    """The whole list of the statuses new projects start with, in the order to show inside each category; the
    rules of a project's statuses. Existing projects keep theirs."""

    version: Id
    statuses: Annotated[list[DefaultStatusIn], Field(min_length=1, max_length=12)]


class HolidaysUpdate(StrictBody):
    """The whole list of the org's holidays. Two holidays never fall on the same day."""

    version: Id
    holidays: Annotated[list[HolidayIn], Field(max_length=MAX_HOLIDAYS)]


class HolidayOut(ResponseModel):
    date: str
    name: str
    yearly: bool


class DefaultStatusOut(ResponseModel):
    """A status new projects start with. `color` is a project color (projects.models.PROJECT_COLORS)."""

    name: str
    color: str
    category: StatusCategory
    position: int


class OrgSettingsOut(ResponseModel):
    """The settings, the holidays, the default statuses and `today`, the org's date when the response was built."""

    timezone: str
    week_start: Literal[0, 6]
    trash_retention_days: int
    working_days: list[int]
    confirmed: bool
    version: int
    updated_at: str
    holidays: list[HolidayOut]
    default_statuses: list[DefaultStatusOut]
    today: str


def serialize_settings(settings: OrgSettings, service: SettingsService) -> dict[str, Any]:
    """The settings, the holidays and `today`, the org's date when the response was built."""
    return {
        **settings.to_dict(),
        "holidays": [h.to_dict() for h in service.holidays()],
        "default_statuses": service.default_statuses(),
        "today": service.today().isoformat(),
    }


def router(settings: SettingsService, guarded: Guard, admin: Sequence[DependsParam]) -> APIRouter:
    """`admin`: the checks of the routes that change the settings; everyone reads them."""
    api = APIRouter(prefix="/api")

    @api.get("/settings", response_model=OrgSettingsOut, dependencies=allow_query())
    def get_settings() -> dict[str, Any]:
        return guarded(lambda: serialize_settings(settings.get(), settings))

    @api.patch("/settings", response_model=OrgSettingsOut, dependencies=[*admin, *allow_query()])
    def update_settings(body: SettingsUpdate) -> dict[str, Any]:
        changes = body.changes()
        return guarded(lambda: serialize_settings(settings.update(expected_version=body.version, **changes), settings))

    @api.put("/settings/holidays", response_model=OrgSettingsOut, dependencies=[*admin, *allow_query()])
    def set_holidays(body: HolidaysUpdate) -> dict[str, Any]:
        """Replace the org's holidays: days off the critical path skips, besides the weekdays off."""
        items = [h.model_dump() for h in body.holidays]

        def run() -> dict[str, Any]:
            settings.set_holidays(items, expected_version=body.version)
            return serialize_settings(settings.get(), settings)

        return guarded(run)

    @api.put("/settings/default-statuses", response_model=OrgSettingsOut, dependencies=[*admin, *allow_query()])
    def set_default_statuses(body: DefaultStatusesUpdate) -> dict[str, Any]:
        """Replace the statuses new projects start with. Each category needs at least one."""
        items = [s.model_dump() for s in body.statuses]

        def run() -> dict[str, Any]:
            settings.set_default_statuses(items, expected_version=body.version)
            return serialize_settings(settings.get(), settings)

        return guarded(run)

    return api
