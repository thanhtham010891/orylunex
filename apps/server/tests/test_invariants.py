"""The invariants that the request lock used to protect, each kept now by a transaction or a named lock.
Each test runs two threads against a database file: thread A
stops right after its check, thread B makes the conflicting change, then A goes on. Without the protection the
invariant breaks; with it, B waits for A or does not harm it."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from orylunex.accounts.models import LinkKind
from orylunex.accounts.repository import AccountRepository
from orylunex.actors.models import Access
from orylunex.core.db import Database
from orylunex.dependencies.repository import DependencyRepository
from orylunex.dependencies.service import MAX_BLOCKERS_PER_TASK
from orylunex.schedules.repository import ScheduleRepository
from orylunex.services import build_services
from orylunex.tasks.models import TaskStatus

DAILY_8AM = {
    "trigger": "fixed",
    "frequency": "daily",
    "starts_on": "2026-12-10",
    "time": "08:00",
    "timezone": "Asia/Ho_Chi_Minh",
}


class Pause:
    """The first call of `owner.name` (after it has run) waits until `release` is set; `entered` tells when."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, owner: object, name: str):
        self.entered, self.release = threading.Event(), threading.Event()
        real = getattr(owner, name)
        first, lock = [True], threading.Lock()

        def paused(*args: Any, **kwargs: Any) -> Any:
            result = real(*args, **kwargs)
            with lock:
                stop, first[0] = first[0], False
            if stop:
                self.entered.set()
                self.release.wait(10)
            return result

        monkeypatch.setattr(owner, name, paused)


def race(pause: Pause, first: Callable[[], object], second: Callable[[], object]) -> tuple[dict[str, Any], bool]:
    """Run `first` until it reaches `pause`, then `second` alongside it, then let `first` go on. Returns what each
    returned (or raised) and whether `second` was still waiting while `first` was stopped."""
    results: dict[str, Any] = {}

    def run(name: str, call: Callable[[], object]) -> None:
        try:
            results[name] = call()
        except Exception as exc:  # the outcome is checked by the test
            results[name] = exc

    a = threading.Thread(target=run, args=("first", first))
    a.start()
    assert pause.entered.wait(10), "the first call never reached its pause"
    b = threading.Thread(target=run, args=("second", second))
    b.start()
    b.join(0.3)
    second_waited = b.is_alive()
    pause.release.set()
    a.join(10)
    b.join(10)
    assert not a.is_alive() and not b.is_alive()
    return results, second_waited


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "orylunex.db")
    yield database
    database.close()


@pytest.fixture
def services(db, clock, tmp_path):
    return build_services(db, tmp_path / "files", clock=clock)


def test_the_completion_guard_and_the_write_are_one_step(services, monkeypatch):
    """A task is marked done only if its blockers are done when it is written, not only when they were read: a
    change to a blocker waits until the completion is written."""
    tasks, deps = services.tasks, services.dependencies
    blocker, task = tasks.add("Blocker"), tasks.add("Task")
    deps.add(task.id, blocker.id)
    tasks.complete(blocker.id)

    pause = Pause(monkeypatch, DependencyRepository, "blockers")
    results, waited = race(pause, lambda: tasks.complete(task.id), lambda: tasks.reopen(blocker.id))

    assert waited, "the blocker changed between the completion guard and the write"
    assert results["first"].status == TaskStatus.DONE
    assert results["second"].status == TaskStatus.OPEN  # reopening a blocker leaves a done task done


def test_two_blockers_added_at_once_keep_the_limit(services, db, monkeypatch):
    tasks, deps = services.tasks, services.dependencies
    task = tasks.add("Task")
    for i in range(MAX_BLOCKERS_PER_TASK - 1):
        deps.add(task.id, tasks.add(f"Blocker {i}").id)
    one, two = tasks.add("One"), tasks.add("Two")

    pause = Pause(monkeypatch, DependencyRepository, "count_blockers")
    results, waited = race(pause, lambda: deps.add(task.id, one.id), lambda: deps.add(task.id, two.id))

    assert waited
    assert isinstance(results["second"], ValueError)
    assert DependencyRepository(db).count_blockers(task.id) == MAX_BLOCKERS_PER_TASK


def test_two_links_added_at_once_never_make_a_cycle(services, db, monkeypatch):
    tasks, deps = services.tasks, services.dependencies
    a, b = tasks.add("A"), tasks.add("B")

    pause = Pause(monkeypatch, DependencyRepository, "reaches")
    results, waited = race(pause, lambda: deps.add(a.id, b.id), lambda: deps.add(b.id, a.id))

    assert waited
    assert type(results["second"]).__name__ == "DependencyCycleError"
    assert [tuple(r) for r in db.query("SELECT task_id, blocked_by_id FROM task_dependencies")] == [(a.id, b.id)]


def test_a_schedule_deleted_while_the_scheduler_runs_it_takes_the_new_run_along(services, db, monkeypatch):
    schedules = services.schedules
    schedule = schedules.add("Report", DAILY_8AM)
    due = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)  # 09:00 in the schedule's zone, after the 08:00 run

    pause = Pause(monkeypatch, ScheduleRepository, "get")
    results, waited = race(pause, lambda: schedules.run_due(due), lambda: schedules.delete(schedule.id))

    assert waited, "the schedule was deleted while the scheduler was creating its run"
    assert results["first"] == 1
    stray = db.query(
        "SELECT COUNT(*) FROM tasks t JOIN schedules s ON s.id = t.schedule_id"
        " WHERE s.deleted_at IS NOT NULL AND t.deleted_at IS NULL"
    )[0][0]
    assert stray == 0, "a run of a schedule in the trash is still active"
    assert db.query("SELECT COUNT(*) FROM tasks WHERE schedule_id = ?", (schedule.id,))[0][0] == 1


def test_a_settings_write_that_rolls_back_leaves_the_cache_as_it_was(services, db):
    """The cache changes when the outermost transaction commits, not when the write returns."""
    settings = services.settings
    before = settings.trash_retention_days()
    with pytest.raises(RuntimeError), db.transaction():
        settings.update(trash_retention_days=before - 1)
        raise RuntimeError("a later step of the same request fails")
    assert settings.trash_retention_days() == before
    assert settings.update(trash_retention_days=before - 1).trash_retention_days == before - 1
    assert settings.trash_retention_days() == before - 1


def test_two_admins_demoted_at_once_leave_one(services, db, monkeypatch):
    """That another active admin is left is checked in the transaction that writes."""
    accounts = services.accounts
    other = accounts.make_admin(accounts.person(AccountRepository(db).add_member("bob", services.clock())).name)
    pause = Pause(monkeypatch, AccountRepository, "other_active_admins")
    results, waited = race(
        pause,
        lambda: accounts.update_person(1, 1, access=Access.MEMBER),
        lambda: accounts.update_person(other.id, other.version, disabled=True),
    )

    assert waited, "the second admin was disabled between the first one's check and write"
    assert results["first"].access == Access.MEMBER
    assert type(results["second"]).__name__ == "LastAdminError"
    assert accounts.person(other.id).disabled_at is None


def test_a_link_opened_twice_at_once_makes_one_member(services, db, monkeypatch):
    """The link is read again in the transaction that uses it."""
    accounts = services.accounts
    _, secret = accounts.make_link(accounts.first_admin(), LinkKind.INVITE)
    pause = Pause(monkeypatch, AccountRepository, "count_actors")
    results, waited = race(
        pause,
        lambda: accounts.join(secret, "bob", "correct horse battery"),
        lambda: accounts.join(secret, "carol", "correct horse battery"),
    )

    assert waited
    assert results["first"].person.name == "bob"
    assert type(results["second"]).__name__ == "LinkGoneError"
    assert [r[0] for r in db.query("SELECT name FROM actors ORDER BY id")] == ["Me", "bob"]
