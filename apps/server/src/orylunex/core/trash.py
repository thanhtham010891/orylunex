"""The trash, as tasks and schedules share it: how long an item stays there, and its purge in batches."""

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta

from orylunex.core.busy import PAUSE_S


class Retention:
    """How long an item stays in the trash: the org's setting, read at each call, counted from the clock's now."""

    def __init__(self, days: Callable[[], int], clock: Callable[[], datetime]) -> None:
        self._days = days
        self._clock = clock

    def since(self) -> datetime:
        """Items trashed before this have expired: they are gone from the trash even before the purge deletes them."""
        return self._clock() - timedelta(days=self._days())

    def holds(self, deleted_at: datetime | None) -> bool:
        """Whether an item deleted at `deleted_at` is in the trash: deleted, and not expired."""
        return deleted_at is not None and deleted_at >= self.since()

    def purge_at(self, deleted_at: datetime | None) -> datetime | None:
        """When an item deleted at `deleted_at` is deleted for good, with the current retention."""
        return deleted_at + timedelta(days=self._days()) if deleted_at else None


def purge_in_batches(unit: Callable[[], AbstractContextManager[object]], delete: Callable[[], int]) -> int:
    """Calls `delete`, which deletes a batch of items and says how many, each call in a transaction of its own, until
    nothing is left: a large trash never holds the write lock for seconds, and other writers get it in between. A
    failure keeps the batches before it. Returns how many went."""
    purged = 0
    while True:
        with unit():
            deleted = delete()
        if not deleted:
            return purged
        purged += deleted
        time.sleep(PAUSE_S)  # between two batches, for another process that waits for the write lock (core/busy.py)
