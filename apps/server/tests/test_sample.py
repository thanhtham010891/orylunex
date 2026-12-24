"""The sample data of `orylunex sample`: it goes through the services, so these check that it stays valid on any day
and shows each part of the app."""

from datetime import UTC, datetime, timedelta

import pytest

from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.sample import NotEmptyError, add_sample_data
from orylunex.sample_data import INBOX, PROJECTS, SCHEDULES
from orylunex.services import build_services
from orylunex.tasks.models import TaskType

NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)


@pytest.mark.parametrize("days", [*range(7), 77, 440])  # every weekday, a month's end, a leap year
def test_it_can_be_added_on_any_day(db, tmp_path, days):
    made = add_sample_data(db, tmp_path / "files", clock=lambda: NOW + timedelta(days=days))
    assert made["projects"] == len(PROJECTS)
    assert made["schedules"] == len(SCHEDULES)
    planned = len(INBOX) + sum(len(p.tasks) for p in PROJECTS)
    assert made["tasks"] > planned  # with the open runs of the schedules


def test_it_shows_each_part_of_the_app(db, tmp_path):
    add_sample_data(db, tmp_path / "files", clock=lambda: NOW)
    services = build_services(db, tmp_path / "files", clock=lambda: NOW)
    stats = services.task_queries.stats(today=NOW.date())
    assert all(stats[key] for key in ("open", "in_progress", "pending", "done", "overdue"))
    tasks = services.task_queries.query()
    assert {t.type for t in tasks} == set(TaskType)
    assert any(t.resume_on for t in tasks)
    assert max(t.created_at for t in tasks) <= NOW

    timeline = services.timeline_queries.build()
    assert timeline.critical_path_days > 0
    runs = [r for s in services.schedule_queries.list() for r in services.schedule_queries.runs(s.id)]
    assert {"done", "missed"} <= {r.status.value for r in runs}


MARKS = ("**", "*", "`", "](", "\n- ", "\n1. ", "> ", "|---", "- [ ]", "~~", "https://")


def test_its_descriptions_are_markdown():
    """Each description shows some markdown, and together they show each mark the app renders."""
    texts = [p.description for sample in PROJECTS for p in sample.tasks] + [p.description for p in INBOX]
    texts = [t for t in texts if t] + [s.description for s in SCHEDULES]
    assert len(texts) >= 30
    assert all(any(mark in t for mark in MARKS) for t in texts)
    assert all(any(mark in t for t in texts) for mark in MARKS)
    assert "```" in "".join(texts)


def test_it_is_never_added_to_a_database_in_use(db, tmp_path):
    """A task in the trash is enough: it can still be restored."""
    services = build_services(db, tmp_path / "files")
    services.tasks.delete(services.tasks.add("Mine").id)
    with pytest.raises(NotEmptyError):
        add_sample_data(db, tmp_path / "files")
    assert services.projects.list() == []
    assert services.task_queries.count() == 0


def test_a_failure_leaves_the_database_empty(db, tmp_path, monkeypatch):
    def fail(*_args):
        raise RuntimeError("stopped half way")

    monkeypatch.setattr("orylunex.sample._add_schedules", fail)
    with pytest.raises(RuntimeError):
        add_sample_data(db, tmp_path / "files")
    assert build_services(db, tmp_path / "files").projects.list() == []


def test_the_command_fills_a_new_file_once(tmp_path, capsys):
    path = tmp_path / "sample.db"
    assert main(["--db", str(path), "sample"]) == 0
    assert f"Added {len(PROJECTS)} projects" in capsys.readouterr().out
    before = Database(path)
    count = build_services(before, tmp_path / "files").task_queries.count()
    before.close()

    assert main(["--db", str(path), "sample"]) == 1
    assert "Nothing was added" in capsys.readouterr().err
    after = Database(path)
    assert build_services(after, tmp_path / "files").task_queries.count() == count
    after.close()
