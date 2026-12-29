"""Shared fixtures."""

import os
from datetime import UTC, date, datetime

import pytest
from signing import SCRIPT_HEADERS, make_app, signed_in

from orylunex.core.db import Database
from orylunex.dependencies.repository import DependencyRepository
from orylunex.history.repository import EventRepository
from orylunex.projects.repository import ProjectRepository
from orylunex.projects.service import ProjectService
from orylunex.services import build_services
from orylunex.tasks.models import Priority
from orylunex.tasks.repository import TaskRepository
from orylunex.timeline.repository import PlanRepository


class FakeClock:
    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


@pytest.fixture
def repo(db):
    return TaskRepository(db)


@pytest.fixture
def plans(db):
    """What a timeline reads of the tasks."""
    return PlanRepository(db)


@pytest.fixture
def project_repo(db):
    return ProjectRepository(db)


@pytest.fixture
def event_repo(db):
    return EventRepository(db)


@pytest.fixture
def dependency_repo(db):
    return DependencyRepository(db)


@pytest.fixture
def clock():
    return FakeClock(datetime(2026, 12, 10, 9, 0, tzinfo=UTC))


@pytest.fixture(autouse=True)
def fixed_app_clock(monkeypatch, clock):
    """Every app a test builds sees the same fixed time as the services of the `clock` fixture, unless it is given
    a clock: a test never depends on the time of day or the date it runs."""
    monkeypatch.setattr("orylunex.app.utcnow", clock)


@pytest.fixture
def services(db, clock, tmp_path):
    """All services, wired as in the app, over an in-memory SQLite database."""
    return build_services(db, tmp_path / "files", clock=clock)


@pytest.fixture
def service(services):
    """An empty task service (blockers and repeat rules apply on completion)."""
    return services.tasks


@pytest.fixture
def queries(services):
    """The read-only views of the tasks (lists, counts, statistics) over the same database as `service`."""
    return services.task_queries


@pytest.fixture
def schedule_queries(services):
    """The read-only views of the schedules (list, runs, summaries, history, trash) over the same database."""
    return services.schedule_queries


@pytest.fixture
def project_service(project_repo, event_repo, clock):
    return ProjectService(project_repo, event_repo, clock=clock)


@pytest.fixture
def filled_service(service):
    """A service with 3 tasks of different priorities."""
    service.add("Write report", Priority.LOW)
    service.add("Fix prod bug", Priority.HIGH, due=date(2026, 1, 1))
    service.add("Review PR", Priority.MEDIUM, tags=["work"])
    return service


@pytest.fixture(autouse=True)
def environment_put_back():
    """A command fills the environment with its settings (config_file.py): they must not reach the next test."""
    before = dict(os.environ)
    yield
    for name in [name for name in os.environ if name.startswith("ORYLUNEX_")]:
        if name not in before:
            del os.environ[name]
    os.environ.update({name: text for name, text in before.items() if name.startswith("ORYLUNEX_")})


@pytest.fixture(autouse=True)
def test_client_host(environment_put_back, monkeypatch):
    """FastAPI's TestClient sends `Host: testserver`: the tests' server answers to that name besides the local ones
    (tests/core/test_same_origin.py checks the names a real server answers to)."""
    monkeypatch.setenv("ORYLUNEX_ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("ORYLUNEX_BACKUPS_KEPT", "0")  # no thread writes beside a test's database (tests/backups)
    for name in ("ORYLUNEX_HOST", "ORYLUNEX_PORT", "ORYLUNEX_MCP_HOST", "ORYLUNEX_MCP_PORT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def static_dir(tmp_path):
    """A stand-in for the built web UI, so API tests do not depend on the frontend build."""
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!DOCTYPE html><html><head><title>Orylunex</title></head></html>")
    (root / "assets" / "app.js").write_text("console.log('ok')")
    return root


@pytest.fixture
def files_dir(tmp_path):
    return tmp_path / "files"


@pytest.fixture
def client(tmp_path, static_dir, files_dir, clock):
    """The app over a new database file, with the stand-in web UI and the `clock` of the services. Like a script, it
    sends `X-Requested-With`."""
    app = make_app(tmp_path / "orylunex.db", static_dir=static_dir, files_dir=files_dir, clock=clock)
    with signed_in(app, headers=SCRIPT_HEADERS) as test_client:
        yield test_client


@pytest.fixture
def add_task():
    """Creates a task through the API of the given client and returns it."""

    def add(client, title="Task", **fields):
        res = client.post("/api/tasks", json={"title": title, **fields})
        assert res.status_code == 201, res.text
        return res.json()

    return add
