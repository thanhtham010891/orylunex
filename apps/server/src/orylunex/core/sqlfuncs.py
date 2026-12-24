"""What every connection of the app adds to SQLite: the text functions its statements use, and the count of the
statements run and the rows read."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from orylunex.core.text import mentioned_ids, name_key, search_key


def _search_key(value: str | None) -> str | None:
    return search_key(value) if isinstance(value, str) else value


def _mentions_json(value: str | None) -> str:
    return json.dumps(mentioned_ids(value) if isinstance(value, str) else [])


def _casefold(value: str | None) -> str | None:
    return value.casefold() if isinstance(value, str) else value


def _name_key(value: str | None) -> str | None:
    return name_key(value) if isinstance(value, str) else value


@dataclass
class QueryCount:
    """What one unit of work (a request, a test) asked of SQLite: statements run and rows read into Python."""

    statements: int = 0
    rows: int = 0


_query_count: ContextVar[QueryCount | None] = ContextVar("orylunex_query_count", default=None)


@contextmanager
def count_queries() -> Iterator[QueryCount]:
    """Count the statements and rows of the code run inside the block, in this context and in the threads it
    starts with a copy of it (FastAPI runs sync routes that way)."""
    count = QueryCount()
    token = _query_count.set(count)
    try:
        yield count
    finally:
        _query_count.reset(token)


def _count_statement(_sql: str) -> None:
    count = _query_count.get()
    if count is not None:
        count.statements += 1


def count_rows(rows: int) -> None:
    count = _query_count.get()
    if count is not None:
        count.rows += rows


def add_functions(conn: sqlite3.Connection) -> None:
    """What every connection of the app has: statement counting, and SQLite's lower() only folds ASCII, so searches
    and title sorting use Python's rules (Đ → đ)."""
    conn.set_trace_callback(_count_statement)
    conn.create_function("search_key", 1, _search_key, deterministic=True)
    conn.create_function("casefold", 1, _casefold, deterministic=True)
    conn.create_function("name_key", 1, _name_key, deterministic=True)
    conn.create_function("mentions_json", 1, _mentions_json, deterministic=True)
