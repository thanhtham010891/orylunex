"""CHECK constraints of the `tasks` table: the rules of each type hold whatever code writes the row."""

import sqlite3

import pytest

NOW = "2026-12-10T09:00:00+00:00"


@pytest.fixture
def insert(db):
    db.query("INSERT INTO contents (id, kind, title, created_at) VALUES ('c1', 'task', 'T', ?)", (NOW,))
    db.query("INSERT INTO contents (id, kind, title, created_at) VALUES ('t1', 'template', 'T', ?)", (NOW,))
    db.query("INSERT INTO schedules (content_id, rule, created_at, updated_at) VALUES ('t1', '{}', ?, ?)", (NOW, NOW))

    def run(**fields):
        row = {"type": "normal", "content_id": "c1", "status": "open", "created_at": NOW, "updated_at": NOW, **fields}
        columns = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        with db.transaction() as conn:
            conn.execute(f"INSERT INTO tasks ({columns}) VALUES ({marks})", tuple(row.values()))

    return run


RUN = {"type": "schedule", "content_id": "t1", "schedule_id": 1, "run_no": 1, "due": "2026-12-14"}


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"status": "done", "completed_at": NOW},
        {"type": "milestone", "due": "2026-12-31"},
        RUN,
        {**RUN, "status": "missed", "completed_at": NOW},
        {**RUN, "status": "skipped", "completed_at": NOW},
        {**RUN, "due_at": "2026-12-14T01:00:00+00:00"},
        {"start_date": "2026-12-01", "due": "2026-12-01"},
    ],
)
def test_valid_rows(insert, fields):
    insert(**fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"type": "task"},  # unknown type
        {"status": "done"},  # done without completed_at
        {"completed_at": NOW},  # open with completed_at
        {"status": "missed", "completed_at": NOW},  # only runs can be missed
        {"status": "skipped", "completed_at": NOW},  # or skipped
        {"schedule_id": 1, "run_no": 1, "due": "2026-12-14"},  # a normal task in a series
        {"due_at": "2026-12-14T01:00:00+00:00"},  # a time on a normal task
        {"type": "milestone"},  # milestone without a date
        {"type": "milestone", "due": "2026-12-31", "start_date": "2026-12-01"},  # milestone with a span
        {**RUN, "schedule_id": None},  # run without its schedule
        {**RUN, "run_no": None},
        {**RUN, "due": None},
        {"start_date": "2026-12-02", "due": "2026-12-01"},  # starts after it is due
        {"content_id": "missing"},  # unknown content
    ],
)
def test_invalid_rows_are_refused(insert, fields):
    with pytest.raises(sqlite3.IntegrityError):
        insert(**fields)


def test_run_numbers_are_unique_per_schedule(insert):
    insert(**RUN)
    with pytest.raises(sqlite3.IntegrityError):
        insert(**RUN)
