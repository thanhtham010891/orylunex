"""HTTP building blocks: strict request bodies, response models, id and date types, query checks and error mapping."""

import re
import sqlite3
from collections.abc import Callable, Mapping
from datetime import date, time
from types import GenericAlias
from typing import Annotated, Any, TypedDict, TypeVar

from fastapi import Depends, HTTPException, Path, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator
from pydantic.json_schema import SkipJsonSchema
from starlette.responses import JSONResponse

from orylunex.core.busy import is_busy
from orylunex.core.errors import BusyError, DomainError, InvalidError, VersionConflictError

MAX_ID = 2**63 - 1  # SQLite INTEGER range; larger values would overflow
MAX_OFFSET = 100_000
MAX_PAGE_SIZE = 200  # the most items of a list in one answer (`limit`)
MIN_DUE = date(2000, 1, 1)
MAX_DUE = date(2100, 12, 31)
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"

T = TypeVar("T")


def parse_date(value: Any) -> date:
    """Accept only 'YYYY-MM-DD' strings (no timestamps, no datetime strings) within the allowed range."""
    if isinstance(value, date):
        parsed = value
    elif isinstance(value, str) and len(value) == 10:
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise InvalidError("must be a valid date in YYYY-MM-DD format") from None
    else:
        raise InvalidError("must be a date string in YYYY-MM-DD format")
    if not MIN_DUE <= parsed <= MAX_DUE:
        raise InvalidError(f"must be between {MIN_DUE} and {MAX_DUE}")
    return parsed


def parse_time(value: Any) -> time:
    """Accept only 'HH:MM' strings (24-hour clock, no seconds, no time zone)."""
    if isinstance(value, time):
        return value
    if isinstance(value, str) and re.fullmatch(TIME_PATTERN, value):
        return time.fromisoformat(value)
    raise InvalidError("must be a time of day in HH:MM format (00:00 to 23:59)")


Id = Annotated[StrictInt, Field(ge=1, le=MAX_ID)]
DueDate = Annotated[date, BeforeValidator(parse_date)]
TimeOfDay = Annotated[time, BeforeValidator(parse_time)]
PathId = Annotated[int, Path(ge=1, le=MAX_ID)]


class StrictBody(BaseModel):
    """Rejects unknown fields."""

    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    """A response body (`<Thing>Out`). Unknown keys are refused: a key the code returns but the model does not
    declare fails the request (500) instead of being dropped. Dates and times are declared `str`: they are sent
    as the code formats them."""

    model_config = ConfigDict(extra="forbid")


Omitted = SkipJsonSchema[None]
"""A key that only some objects have (e.g. `purge_at` of a task in the trash): declare it `name: T | Omitted = None`
and set `response_model_exclude_unset=True` on its routes, so the key stays absent when the code leaves it out."""


class PartialResponse(TypedDict):
    """Options of a route (`@api.get(path, **options)`) whose response model has `Omitted` keys."""

    response_model: Any
    response_model_exclude_unset: bool


def partial_response(model: type[BaseModel] | GenericAlias) -> PartialResponse:
    """`model` as the response model, the keys the code leaves out absent (see Omitted)."""
    return {"response_model": model, "response_model_exclude_unset": True}


def list_of(model: type[BaseModel]) -> GenericAlias:
    """`list[model]` for a model built at run time (create_model): type checkers accept only static types inside
    `list[...]`."""
    return GenericAlias(list, (model,))


class PartialBody(StrictBody):
    """PATCH body: at least one field, and `_non_nullable` fields may be omitted but not null."""

    _non_nullable: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check_fields(self) -> "PartialBody":
        if not self.changes():
            raise InvalidError("At least one field must be provided")
        for name in self._non_nullable:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise InvalidError(f"{name} must not be null")
        return self

    def changes(self) -> dict[str, Any]:
        """The fields the client sent, without the `version` precondition."""
        return self.model_dump(include=self.model_fields_set - {"version"})


class VersionedBody(PartialBody):
    """PATCH body of a versioned resource: `version` is the version the client edited (optimistic locking)."""

    version: Id


def allow_query(*allowed: str, repeatable: tuple[str, ...] = ()) -> list[Any]:
    """Reject query parameters that the endpoint does not declare, and repeated parameters other than `repeatable`
    (a list, as `tag=a&tag=b`)."""

    def check(request: Request) -> None:
        params = request.query_params
        unknown = sorted(set(params.keys()) - set(allowed))
        if unknown:
            raise HTTPException(status_code=422, detail=f"Unknown query parameter(s): {', '.join(unknown)}")
        repeated = sorted(k for k in set(params.keys()) - set(repeatable) if len(params.getlist(k)) > 1)
        if repeated:
            raise HTTPException(
                status_code=422, detail=f"Query parameter(s) given more than once: {', '.join(repeated)}"
            )

    return [Depends(check)]


def parse_query_date(name: str, value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return parse_date(value)
    except InvalidError as exc:
        raise HTTPException(status_code=422, detail=f"{name} {exc}") from None


def refused(exc: DomainError) -> JSONResponse:
    """The answer to a refusal, wherever it was raised."""
    return JSONResponse(exc.body(), status_code=exc.status, headers=exc.headers)


class Guard:
    """Runs a service call of a route, and completes the errors that need more than the service knows: a version
    conflict carries `current`, the latest stored object as the API shows it, and a database that stayed busy is
    BusyError. Every DomainError goes on to the handler of the app, which answers it. It holds no lock: each write of a
    service is one transaction (its unit of work, core/repository.py), which also orders writers."""

    def __init__(self, serializers: Mapping[type, Callable[[Any], dict[str, Any]]]):
        """`serializers`: for each type of object that has a version, how the API shows one."""
        self._serializers = serializers

    def __call__(self, action: Callable[[], T]) -> T:
        try:
            return action()
        except VersionConflictError as exc:
            serialize = self._serializers.get(type(exc.current))
            if serialize is None:  # a bug: app.py registers every type that has a version
                raise RuntimeError(
                    f"A version conflict on a {type(exc.current).__name__}: it has no serializer"
                ) from exc
            exc.data = {**exc.data, "current": serialize(exc.current)}
            raise
        except sqlite3.OperationalError as exc:
            if not is_busy(exc):
                raise
            raise BusyError from exc
