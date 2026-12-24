"""Input validation rules of the REST API: bodies, query parameters and path parameters."""

import json
from typing import get_args

import pytest

from orylunex.core.http import MAX_ID
from orylunex.projects.api import Color
from orylunex.projects.models import PROJECT_COLORS


@pytest.fixture
def task(client):
    return client.post("/api/tasks", json={"title": "Existing"}).json()


# ---------------- request bodies ----------------


@pytest.mark.parametrize(
    "body",
    [
        {},  # missing title
        {"title": 123},  # not a string
        {"title": "x" * 101},  # too long
        {"title": "ok", "unknown": 1},  # unknown field
        {"title": "ok", "priority": "urgent"},  # bad enum
        {"title": "ok", "priority": None},  # null enum
        {"title": "ok", "due": "31/12/2026"},  # wrong date format
        {"title": "ok", "due": "2026-02-30"},  # impossible date
        {"title": "ok", "due": 1767139200},  # timestamp instead of date string
        {"title": "ok", "due": "2026-12-31T10:00:00"},  # datetime instead of date
        {"title": "ok", "due": "1999-12-31"},  # out of range
        {"title": "ok", "tags": "work"},  # not a list
        {"title": "ok", "tags": ["has space"]},  # invalid tag
        {"title": "ok", "tags": ["a,b"]},  # comma in tag
        {"title": "ok", "tags": [""]},  # empty tag
        {"title": "ok", "tags": [f"t{i}" for i in range(11)]},  # too many tags
        {"title": "ok", "project_id": "1"},  # string id
        {"title": "ok", "project_id": 0},  # id < 1
        {"title": "ok", "project_id": MAX_ID + 1},  # id overflow
        {"title": "ok", "project_id": True},  # bool is not an int
        {"title": "ok", "type": "milestone"},  # milestone without a due date
        {"title": "ok", "type": "milestone", "due": "2026-12-31", "start_date": "2026-12-01"},  # with a span
        {"title": "ok", "type": "schedule"},  # runs are created by their schedule
        {"title": "ok", "status": "done"},  # status is set by an update
        {"title": "ok", "checklist": [{"key": "abcdef", "title": "A"}]},  # no checklist: lists are in the description
    ],
)
def test_create_task_rejects_invalid_body(client, body):
    assert client.post("/api/tasks", json=body).status_code == 422


def test_create_task_rejects_non_json_body(client):
    res = client.post("/api/tasks", content="title=x", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert res.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {},  # nothing to update
        {"title": None},  # null for non-nullable
        {"done": True},  # replaced by status
        {"status": "missed"},  # set by the scheduler only
        {"status": None},
        {"checklist": []},  # not a field
        {"type": "milestone"},  # the type never changes
        {"tags": None},
        {"description": None},
        {"id": 5},  # read-only / unknown
        {"deleted_at": None},  # cannot restore via PATCH
    ],
)
def test_update_task_rejects_invalid_body(client, task, body):
    assert client.patch(f"/api/tasks/{task['id']}", json={**body, "version": task["version"]}).status_code == 422


def test_update_task_allows_clearing_nullable_fields(client, task):
    res = client.patch(f"/api/tasks/{task['id']}", json={"due": None, "project_id": None, "version": task["version"]})
    assert res.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"name": "P", "color": "black"},
        {"name": "P", "color": None},
        {"name": "x" * 51},
        {"name": "P", "owner": "me"},
    ],
)
def test_create_project_rejects_invalid_body(client, body):
    assert client.post("/api/projects", json=body).status_code == 422


def test_update_project_rejects_empty_body(client):
    project = client.post("/api/projects", json={"name": "P"}).json()
    assert client.patch(f"/api/projects/{project['id']}", json={}).status_code == 422
    assert client.patch(f"/api/projects/{project['id']}", json={"version": 1}).status_code == 422


# ---------------- query parameters ----------------


@pytest.mark.parametrize(
    "params",
    [
        {"status": "waiting"},
        {"status": ""},
        {"type": ""},
        {"type": "task"},
        {"type": "normal,"},
        {"type": "normal,,milestone"},
        {"q": "x" * 101},
        {"project": ""},
        {"project": "0"},
        {"project": "-1"},
        {"project": "abc"},
        {"project": "1" * 19},
        {"priority": "urgent"},
        {"priority": ""},
        {"tag": ""},
        {"tag": "a b"},
        {"due_from": "2026-13-01"},
        {"due_from": "tomorrow"},
        {"due_to": "2026-1-1"},
        {"due_from": "2026-12-10", "due_to": "2026-12-01"},
        {"overdue": "late"},
        {"overdue": ""},
        {"sort": "random"},
        {"order": "up"},
        {"limit": "0"},
        {"limit": "201"},
        {"limit": "ten"},
        {"offset": "-1"},
        {"unknown": "1"},
        {"page": "2"},
    ],
)
def test_list_tasks_rejects_invalid_query(client, params):
    res = client.get("/api/tasks", params=params)
    assert res.status_code == 422, res.text


def test_repeated_query_parameter_is_rejected(client):
    res = client.get("/api/tasks?status=all&status=done")
    assert res.status_code == 422
    assert "more than once" in res.json()["detail"]


@pytest.mark.parametrize("url", ["/api/projects?x=1", "/api/trash?force=1", "/api/stats?status=done"])
def test_endpoints_without_params_reject_any_query(client, url):
    assert client.get(url).status_code == 422


def test_delete_project_rejects_unknown_policy(client):
    project = client.post("/api/projects", json={"name": "P"}).json()
    assert client.delete(f"/api/projects/{project['id']}?tasks=archive").status_code == 422


def test_pagination_and_total_header(client):
    for i in range(5):
        client.post("/api/tasks", json={"title": f"T{i}"})
    assert client.get("/api/tasks", params={"limit": 2}).headers["X-Total-Count"] == "5"
    res = client.get("/api/tasks", params={"sort": "title", "limit": 2, "offset": 1})
    assert res.status_code == 200
    assert "X-Total-Count" not in res.headers  # counted on the first page only
    assert [t["title"] for t in res.json()] == ["T1", "T2"]


def test_valid_filters_are_accepted(client):
    params = {
        "status": "open",
        "type": "normal,milestone",
        "q": "x",
        "project": "none",
        "priority": "high",
        "tag": "work",
        "due_from": "2026-01-01",
        "due_to": "2026-12-31",
        "overdue": "true",
        "sort": "due",
        "order": "desc",
        "limit": "50",
        "offset": "0",
    }
    assert client.get("/api/tasks", params=params).status_code == 200


# ---------------- path parameters ----------------


@pytest.mark.parametrize("task_id", ["0", "-1", "abc", "1.5", str(MAX_ID + 1), "99999999999999999999999"])
def test_invalid_task_id_in_path(client, task_id):
    assert client.get(f"/api/tasks/{task_id}").status_code == 422


def test_max_id_is_valid_but_not_found(client):
    assert client.get(f"/api/tasks/{MAX_ID}").status_code == 404


def test_color_schema_matches_model_colors():
    assert get_args(Color) == PROJECT_COLORS


def test_a_busy_database_answers_503_and_any_other_database_error_is_left_alone():
    """A write held the lock past the wait: nothing was done, and the same request may work in a moment."""
    import sqlite3

    from orylunex.core.errors import BusyError
    from orylunex.core.http import Guard, refused

    guard = Guard({})

    def fail(message):
        def run():
            raise sqlite3.OperationalError(message)

        return run

    with pytest.raises(BusyError) as busy:
        guard(fail("database is locked"))
    answer = refused(busy.value)
    assert (answer.status_code, answer.headers["Retry-After"]) == (503, "1")
    assert json.loads(answer.body) == {"detail": "Orylunex is busy. Try again in a moment.", "code": "busy"}
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        guard(fail("no such table: x"))


def test_a_version_conflict_on_a_type_without_a_serializer_says_which():
    from orylunex.core.errors import VersionConflictError
    from orylunex.core.http import Guard

    def conflict():
        raise VersionConflictError("It was changed by someone else", current=None)

    with pytest.raises(RuntimeError, match="NoneType"):
        Guard({})(conflict)


def test_only_a_rules_refusal_answers_422_with_its_text():
    """Any other ValueError is a bug: it fails the request (500, logged), and its text, which may tell of the code, is
    not sent."""
    from orylunex.core.errors import InvalidError
    from orylunex.core.http import Guard, refused

    guard = Guard({})

    def refuse():
        raise InvalidError("The resume date must be after today")

    with pytest.raises(InvalidError) as invalid:
        guard(refuse)
    answer = refused(invalid.value)
    assert (answer.status_code, json.loads(answer.body)) == (422, {"detail": "The resume date must be after today"})
    with pytest.raises(ValueError, match="invalid literal"):
        guard(lambda: int("x"))


def test_a_busy_database_answers_503_at_the_gate_and_on_a_route_without_the_guard(client, monkeypatch):
    """Every request checks its session first, outside any Guard: a busy database answers busy there too."""
    import sqlite3

    def busy(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    def route_without_the_guard():
        busy()

    client.app.add_api_route("/api/test-busy", route_without_the_guard)
    res = client.get("/api/test-busy")
    assert (res.status_code, res.json()["code"], res.headers["retry-after"]) == (503, "busy", "1")
    from orylunex.accounts.service import AccountService

    monkeypatch.setattr(AccountService, "session", busy)
    res = client.get("/api/tasks")
    assert (res.status_code, res.json()["code"], res.headers["retry-after"]) == (503, "busy", "1")


# ---------------- what cannot be sent back ----------------


@pytest.mark.parametrize(
    "body",
    [
        r'{"title": "\ud800"}',
        '{"title": NaN}',
        '{"title": -Infinity}',
        r'{"title": "ok", "\ud800": 1}',
        '{"title": "ok", "due": NaN}',
    ],
)
def test_a_value_that_json_cannot_carry_is_refused_not_an_error(client, body):
    res = client.post("/api/tasks", content=body, headers={"Content-Type": "application/json"})
    assert res.status_code == 422
    assert res.json()["detail"]
    assert all(set(error) == {"loc", "msg", "type"} for error in res.json()["detail"])


@pytest.mark.parametrize("value", [r'"\ud800"', "NaN"])
def test_a_rule_that_json_cannot_carry_is_refused_not_an_error(client, value):
    rule = '{"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "timezone": ' + value + "}"
    for path, body in (("", '{"title": "S", "rule": %s}'), ("/preview", '{"rule": %s}')):
        res = client.post(f"/api/schedules{path}", content=body % rule, headers={"Content-Type": "application/json"})
        assert res.status_code == 422, res.text
