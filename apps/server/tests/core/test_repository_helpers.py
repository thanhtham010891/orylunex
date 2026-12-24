"""Helpers shared by the repositories."""

import sqlite3
from collections.abc import Iterator

import pytest

from orylunex.core.repository import inserted_id, scalar_int


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


def test_inserted_id_is_the_new_row(conn):
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    assert inserted_id(conn.execute("INSERT INTO t (v) VALUES ('a')")) == 1


def test_inserted_id_refuses_a_cursor_without_an_insert(conn):
    with pytest.raises(RuntimeError):
        inserted_id(conn.cursor())


def test_scalar_int(conn):
    assert scalar_int(conn.execute("SELECT COUNT(*)").fetchall()) == 1
    with pytest.raises(TypeError):
        scalar_int(conn.execute("SELECT 'one'").fetchall())
