"""Base class and value conversions shared by the repositories, and the unit of work of the services."""

import functools
import json
import sqlite3
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Concatenate, Protocol

from orylunex.core.db import Database


def inserted_id(cur: sqlite3.Cursor) -> int:
    """The id of the row an INSERT just wrote."""
    if cur.lastrowid is None:
        raise RuntimeError("The statement inserted no row")
    return cur.lastrowid


def scalar_int(rows: list[sqlite3.Row]) -> int:
    """The integer of a one-row, one-column result (COUNT, MAX…)."""
    value = rows[0][0]
    if not isinstance(value, int):
        raise TypeError(f"Expected an integer, got {type(value).__name__}")
    return value


MAX_IDS_PER_QUERY = 500  # well under SQLite's limit of variables in one statement


def id_chunks(ids: Iterable[int]) -> Iterator[tuple[str, tuple[int, ...]]]:
    """The distinct ids in chunks, each with its placeholders: `f"... IN ({marks})"`, chunk as parameters."""
    unique = sorted(set(ids))
    for start in range(0, len(unique), MAX_IDS_PER_QUERY):
        chunk = tuple(unique[start : start + MAX_IDS_PER_QUERY])
        yield ", ".join("?" * len(chunk)), chunk


def dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def dt_required(value: str) -> datetime:
    """A timestamp of a NOT NULL column."""
    return datetime.fromisoformat(value)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def utc_iso(value: datetime) -> str:
    """An instant as stored where SQL compares it, as text, with a cutoff in UTC (core/waiting.py)."""
    return value.astimezone(UTC).isoformat()


NONE_UNREAD: Mapping[int, datetime] = MappingProxyType({})


def since_or_unread(column: str, since: datetime, unread: Mapping[int, datetime]) -> tuple[str, tuple[object, ...]]:
    """What to add to a WHERE clause to keep what happened (`column`) since an instant, or, for the tasks `t` of a
    project of `unread`, since the earlier instant it gives."""
    earlier = "".join(f" OR (t.project_id = ? AND {column} >= ?)" for _ in unread)
    values = tuple(v for p, at in unread.items() for v in (p, utc_iso(at)))
    return f" AND ({column} >= ?{earlier})", (utc_iso(since), *values)


def prefixed(columns: str, alias: str) -> str:
    """'a, b' -> 't.a, t.b'."""
    return ", ".join(f"{alias}.{c.strip()}" for c in columns.split(","))


class Repository:
    def __init__(self, db: Database):
        self._db = db

    def atomic(self) -> AbstractContextManager[sqlite3.Connection]:
        """A (nestable) transaction spanning several repository calls."""
        return self._db.transaction()

    def snapshot(self) -> AbstractContextManager[None]:
        """Several reads, possibly of several repositories, on one state of the database (Database.snapshot)."""
        return self._db.snapshot()

    def on_commit(self, callback: Callable[[], None]) -> None:
        """Run `callback` once the current transaction commits (Database.on_commit)."""
        self._db.on_commit(callback)


class HasUnit(Protocol):
    """A service: `_unit` opens its transaction (the `atomic` of its main repository)."""

    _unit: Callable[[], AbstractContextManager[Any]]


def unit_of_work[S: HasUnit, **P, R](method: Callable[Concatenate[S, P], R]) -> Callable[Concatenate[S, P], R]:
    """Run a public write method of a service in one transaction, its reads and checks included: what it
    checked still holds when it writes. Called inside another unit, it joins it as a savepoint."""

    @functools.wraps(method)
    def run(service: S, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with service._unit():
            return method(service, *args, **kwargs)

    return run


def not_among(ids: Collection[int], column: str) -> tuple[str, tuple[object, ...]]:
    """` AND column NOT IN ids`, as one parameter however many there are; nothing for none."""
    return (f" AND {column} NOT IN (SELECT value FROM json_each(?))", (json.dumps(sorted(ids)),)) if ids else ("", ())
