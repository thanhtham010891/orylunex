"""The background scheduler (core/scheduler.py) and the jobs the features register (services.py)."""

import asyncio
import logging
import os
import time
from datetime import timedelta

from orylunex.core.db import Database
from orylunex.core.scheduler import Scheduler
from orylunex.services import build_services, register_jobs


def test_a_pass_runs_every_job_in_order_and_survives_a_failing_one(caplog):
    done: list[str] = []
    scheduler = Scheduler(interval=0)
    scheduler.add("first", lambda: done.append("first"))

    def broken() -> None:
        raise RuntimeError("disk full")

    scheduler.add("broken", broken)
    scheduler.add("last", lambda: done.append("last"))
    scheduler.add("at start", lambda: done.append("at start"), at_start_only=True)

    with caplog.at_level(logging.INFO, logger="orylunex.scheduler"):
        scheduler.run_pass()
    assert done == ["first", "last"]
    assert "Scheduler job 'broken' failed" in caplog.text
    assert [r.args[0] for r in caplog.records if r.msg.endswith("took %.0f ms")] == ["first", "broken", "last"]


def test_start_runs_the_start_jobs_then_a_pass_then_the_loop():
    done: list[str] = []
    scheduler = Scheduler(interval=0)
    scheduler.add("pass", lambda: done.append("pass"))
    scheduler.add("at start", lambda: done.append("at start"), at_start_only=True)

    async def main() -> None:
        scheduler.start()
        await scheduler.stop()

    asyncio.run(main())
    assert done == ["at start", "pass"]

    looping = Scheduler(interval=1)
    looping.add("pass", lambda: done.append("loop"))

    async def with_loop() -> None:
        looping.start()
        assert looping._loop is not None and not looping._loop.done()
        await looping.stop()
        assert looping._loop is None

    asyncio.run(with_loop())
    assert done[-1] == "loop"  # the pass at start; the loop was stopped before its first sleep ended


def test_one_pass_of_the_feature_jobs_on_a_database_file(tmp_path, clock):
    """A fixed schedule gets its due run, a pending task returns, the expired trash goes with its files."""
    db = Database(tmp_path / "orylunex.db")
    try:
        services = build_services(db, tmp_path / "files", clock=clock)
        rule = {"trigger": "fixed", "frequency": "daily", "starts_on": "2026-12-10", "time": "08:00", "timezone": "UTC"}
        schedule = services.schedules.add("Report", rule)
        waiting = services.tasks.add("Waiting")
        services.tasks.update(waiting.id, status="pending", resume_on=(clock.now + timedelta(days=1)).date())
        gone = services.tasks.add("Gone")
        services.attachments.add(gone.id, "a.txt", b"x")
        services.tasks.delete(gone.id)
        old = time.time() - 60 * 86400  # the file is as old as its task in the trash
        for path in (tmp_path / "files").iterdir():
            os.utime(path, (old, old))

        clock.now += timedelta(days=31)
        scheduler = Scheduler(interval=0)
        register_jobs(scheduler, services)
        scheduler.run_pass()

        assert [r.status.value for r in services.schedule_queries.runs(schedule.id)][-1] == "open"
        assert services.tasks.get(waiting.id).status.value == "open"
        assert db.query("SELECT COUNT(*) FROM tasks WHERE id = ?", (gone.id,))[0][0] == 0
        assert list((tmp_path / "files").iterdir()) == []
    finally:
        db.close()


def test_the_loop_goes_on_after_a_failed_pass(monkeypatch):
    """Passes follow each other every `interval` seconds, here without waiting, and a failing pass stops none."""
    calls: list[int] = []
    waits: list[float] = []
    real_sleep = asyncio.sleep

    def run_due() -> None:
        calls.append(len(calls))
        if len(calls) == 2:
            raise RuntimeError("database is locked")

    async def no_wait(seconds: float) -> None:
        waits.append(seconds)
        await real_sleep(0)

    scheduler = Scheduler(interval=60)
    scheduler.add("schedule runs", run_due)
    monkeypatch.setattr("orylunex.core.scheduler.asyncio.sleep", no_wait)

    async def main() -> None:
        scheduler.start()
        async with asyncio.timeout(10):
            while len(calls) < 4:
                await real_sleep(0.001)
        await scheduler.stop()

    asyncio.run(main())
    assert len(calls) >= 4  # at start, a failing pass, then the loop went on
    assert set(waits) == {60}
