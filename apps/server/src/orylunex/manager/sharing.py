"""Whether one more session may start, over all projects: those with the same folder of Claude Code use one account, and
each orbit alone knows only what its own sessions were told."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orylunex.core.orbit import QuotaLimits
from orylunex.runner import quota

MOST = 6
"""Sessions of all projects together, those of the PMs too."""


@dataclass
class _Account:
    quota: dict[str, Any] = field(default_factory=dict)
    away: dict[int, float] = field(default_factory=dict)  # by project that was told: until when Claude is not asked


class Sharing:
    def __init__(self, most: int = MOST, clock: Callable[[], float] = time.time):
        self._most, self._clock = most, clock
        self._accounts: dict[str, _Account] = {}
        self._places: dict[int, tuple[str, int]] = {}  # by project: its account, and how many it holds
        self._lock = threading.Lock()

    def ask(self, project: int, account: str, limits: QuotaLimits) -> tuple[bool, str]:
        """A place for one session, or why not now. `limits`: those of the project."""
        with self._lock:
            known, now = self._accounts.setdefault(account, _Account()), self._clock()
            if sum(count for _, count in self._places.values()) >= self._most:
                return False, f"{self._most} sessions work already, in all projects together"
            if max(known.away.values(), default=0) > now:
                return False, "Claude does not answer"
            may = quota.allowance(known.quota, limits, now)
            if not may.start:
                return False, may.why
            others = sum(n for p, (where, n) in self._places.items() if where == account and p != project)
            if may.single and others:
                return False, f"another project works, and {may.why}"
            _, held = self._places.get(project, (account, 0))
            self._places[project] = (account, held + 1)
            return True, ""

    def give_back(self, project: int) -> None:
        with self._lock:
            account, held = self._places.pop(project, ("", 0))
            if held > 1:
                self._places[project] = (account, held - 1)

    def drop(self, project: int) -> None:
        """Its orbit is gone, and all its sessions."""
        with self._lock:
            self._places.pop(project, None)
            for account in self._accounts.values():
                account.away.pop(project, None)

    def note(self, project: int, account: str, said: dict[str, Any]) -> None:
        """What an orbit last heard of its account."""
        windows, away = said.get("quota"), said.get("away")
        with self._lock:
            known = self._accounts.setdefault(account, _Account())
            if isinstance(windows, dict):
                quota.note(known.quota, {k: w for k, w in windows.items() if isinstance(w, dict)})
                known.quota["stopped_until"] = max(windows.get("stopped_until", 0), known.quota.get("stopped_until", 0))
            if isinstance(away, int | float):
                known.away[project] = away
