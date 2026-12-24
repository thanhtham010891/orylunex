"""The background scheduler: jobs the features register (services.py), run one after another in each pass, every
`interval` seconds in a thread, and once when the app starts. Each job owns its transactions; a job that fails is
logged and the next one still runs."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from time import perf_counter

log = logging.getLogger("orylunex.scheduler")

Job = Callable[[], object]


class Scheduler:
    def __init__(self, interval: int):
        """`interval`: seconds between passes; 0 runs no pass after the one at start."""
        self.interval = interval
        self._at_start: list[tuple[str, Job]] = []
        self._jobs: list[tuple[str, Job]] = []
        self._loop: asyncio.Task[None] | None = None

    def add(self, name: str, job: Job, *, at_start_only: bool = False) -> None:
        """Run `job` in every pass, in the order added; `at_start_only`: once, before the first pass."""
        (self._at_start if at_start_only else self._jobs).append((name, job))

    def run_pass(self) -> None:
        """Run every job once, in order."""
        for name, job in self._jobs:
            self._run(name, job)

    def _run(self, name: str, job: Job) -> None:
        start = perf_counter()
        try:
            job()
        except Exception:  # the other jobs still run; this one tries again in the next pass
            log.exception("Scheduler job %r failed", name)
        log.info("Scheduler job %r took %.0f ms", name, (perf_counter() - start) * 1000)

    def start(self) -> None:
        """At start: the start-only jobs, then one pass (what came due while the app was stopped), then the
        loop in the background."""
        for name, job in self._at_start:
            self._run(name, job)
        self.run_pass()
        if self.interval:
            self._loop = asyncio.get_running_loop().create_task(self._run_forever())

    async def stop(self) -> None:
        if self._loop is not None:
            self._loop.cancel()
            with suppress(asyncio.CancelledError):
                await self._loop
            self._loop = None

    async def _run_forever(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            await asyncio.to_thread(self.run_pass)
