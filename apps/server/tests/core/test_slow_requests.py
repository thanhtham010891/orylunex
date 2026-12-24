"""The slow-request log: route, status, duration and SQLite work,
never user content."""

import logging

import pytest
from signing import make_app, signed_in

from orylunex import config
from orylunex.core.db import Database
from orylunex.core.sqlfuncs import count_queries


@pytest.fixture
def client(tmp_path, static_dir, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_SLOW_REQUEST_MS", "0")
    with signed_in(make_app(tmp_path / "orylunex.db", static_dir=static_dir)) as test_client:
        yield test_client


def test_a_request_over_the_threshold_is_logged_without_user_content(client, caplog):
    secret = "Confidential merger plan"
    client.post("/api/tasks", json={"title": secret, "description": secret})
    task_id = client.get("/api/tasks", params={"q": secret}).json()[0]["id"]
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="orylunex.slow"):
        client.get(f"/api/tasks/{task_id}")
        client.get("/api/tasks", params={"q": secret})
    lines = [r.getMessage() for r in caplog.records if r.name == "orylunex.slow"]
    assert len(lines) == 2
    assert lines[0].startswith("GET /api/tasks/{task_id} 200 in ")
    assert lines[1].startswith("GET /api/tasks 200 in ")
    assert all(" statements, " in line and line.endswith(" rows") for line in lines)
    assert not any(secret.split()[0] in line for line in lines)


def test_statements_and_rows_are_counted(client, caplog):
    client.post("/api/tasks", json={"title": "A"})
    with caplog.at_level(logging.WARNING, logger="orylunex.slow"):
        client.get("/api/tasks")
    line = [r.getMessage() for r in caplog.records if r.name == "orylunex.slow"][-1]
    statements = int(line.split(": ")[1].split(" statements")[0])
    assert statements > 0


def test_a_fast_request_is_not_logged(tmp_path, static_dir, monkeypatch, caplog):
    monkeypatch.setenv("ORYLUNEX_SLOW_REQUEST_MS", "60000")
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir)
    with signed_in(app) as client, caplog.at_level(logging.WARNING, logger="orylunex.slow"):
        client.get("/api/tasks")
    assert not [r for r in caplog.records if r.name == "orylunex.slow"]


def test_count_queries_counts_statements_and_rows():
    db = Database(":memory:")
    with count_queries() as count:
        db.query("SELECT 1 UNION ALL SELECT 2")
        with db.transaction() as conn:
            conn.execute("SELECT 1")
    assert count.rows == 2
    assert count.statements == 4  # the query, BEGIN, the select, COMMIT
    db.query("SELECT 1")  # outside the block: not counted
    assert count.rows == 2
    db.close()


@pytest.mark.parametrize(("value", "expected"), [("", 200), ("0", 0), ("1500", 1500)])
def test_slow_request_setting(monkeypatch, value, expected):
    monkeypatch.setenv("ORYLUNEX_SLOW_REQUEST_MS", value)
    assert config.slow_request_ms() == expected


@pytest.mark.parametrize("value", ["-1", "abc", "1.5"])
def test_slow_request_setting_rejects_bad_values(monkeypatch, value):
    monkeypatch.setenv("ORYLUNEX_SLOW_REQUEST_MS", value)
    with pytest.raises(ValueError):
        config.slow_request_ms()


def test_a_path_no_route_matches_is_not_logged(client, caplog):
    """The path of a request no route matches is the client's text (`%0A` is a new line): a constant stands for it."""
    with caplog.at_level(logging.WARNING, logger="orylunex.slow"):
        client.get("/api/nothing%0AWARNING forged line")
    lines = [r.getMessage() for r in caplog.records if r.name == "orylunex.slow"]
    assert len(lines) == 1
    assert lines[0].startswith("GET <unmatched> 404 in ")
    assert "forged" not in lines[0]
