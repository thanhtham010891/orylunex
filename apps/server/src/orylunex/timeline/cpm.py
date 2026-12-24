"""Timeline of a set of tasks: dated bars, schedule warnings and the critical path.

A task is *scheduled* when it has a due date; it spans `start_date`..`due` (or just its due day).
A milestone is a point in time: its duration is 0, so it orders work without adding to it.
Its duration in days is used for the critical path method (CPM) over the dependency graph of the
unfinished scheduled tasks in scope:

    earliest start = max(earliest finish of its blockers), earliest finish = earliest start + duration
    latest finish  = min(latest start of the tasks it blocks), slack = latest start - earliest start

Tasks with zero slack are critical; the critical path is the longest chain of critical tasks.
Durations, not calendar dates, drive the CPM: it answers "how many days of work remain at minimum".
Durations count the org's working days that are not holidays; with every day working
and no holidays, they are calendar days.
"""

import heapq
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, Protocol

from orylunex.tasks.models import TaskType


class Dated(Protocol):
    """What the critical path reads of a task (a Task or a PlanTask)."""

    @property
    def id(self) -> int | None: ...
    @property
    def type(self) -> TaskType: ...
    @property
    def start_date(self) -> date | None: ...
    @property
    def due(self) -> date | None: ...


ALL_DAYS = frozenset(range(7))  # weekdays, 0 Monday … 6 Sunday


def duration_days(task: Dated) -> int:
    """Calendar days of the task's span, as its bar shows them; 0 for a milestone."""
    due = task.due
    if due is None or task.type == TaskType.MILESTONE:
        return 0
    return (due - (task.start_date or due)).days + 1


NO_HOLIDAYS: frozenset[date] = frozenset()


@lru_cache(maxsize=8)
def _holidays_on_working_days(working: frozenset[int], holidays: frozenset[date]) -> tuple[date, ...]:
    """Sorted once per timeline, so each task counts its holidays by bisection."""
    return tuple(sorted(h for h in holidays if h.weekday() in working))


def work_days(task: Dated, working: frozenset[int] = ALL_DAYS, holidays: frozenset[date] = NO_HOLIDAYS) -> int:
    """Working days in task.start_date..task.due (both included) that are not holidays; 0 for a milestone; at least 1
    otherwise, since a task placed only on days off is still work someone does."""
    total = duration_days(task)
    due = task.due
    if total == 0 or due is None or (working == ALL_DAYS and not holidays):
        return total
    start = task.start_date or due
    weeks, rest = divmod(total, 7)
    count = weeks * len(working) + sum(1 for i in range(rest) if (start + timedelta(days=i)).weekday() in working)
    off = _holidays_on_working_days(working, holidays)
    count -= bisect_right(off, due) - bisect_left(off, start)
    return max(count, 1)


def critical_path(
    tasks: Sequence[Dated],
    edges: list[tuple[int, int]],
    working: frozenset[int] = ALL_DAYS,
    holidays: frozenset[date] = NO_HOLIDAYS,
) -> dict[str, Any]:
    """CPM over `tasks` (id -> duration in working days) with `edges` (task_id, blocked_by_id) between them.

    Returns {"slack": {id: days}, "path": [ids in order], "days": total, "work_days": {id: duration}}. Edges must
    form a DAG (dependency links are kept acyclic by the dependency service)."""
    duration = {t.id: work_days(t, working, holidays) for t in tasks if t.id is not None}
    preds: dict[int, list[int]] = defaultdict(list)
    succs: dict[int, list[int]] = defaultdict(list)
    for task_id, blocker_id in edges:
        if task_id in duration and blocker_id in duration:
            preds[task_id].append(blocker_id)
            succs[blocker_id].append(task_id)

    # Kahn's algorithm, ties broken by id for a stable result.
    indegree = {n: len(preds[n]) for n in duration}
    ready = sorted(n for n, d in indegree.items() if d == 0)  # a sorted list is a heap
    order: list[int] = []
    while ready:
        n = heapq.heappop(ready)
        order.append(n)
        for s in succs[n]:
            indegree[s] -= 1
            if indegree[s] == 0:
                heapq.heappush(ready, s)
    if len(order) != len(duration):
        raise ValueError("dependency graph has a cycle")

    es: dict[int, int] = {}
    ef: dict[int, int] = {}
    for n in order:
        es[n] = max((ef[p] for p in preds[n]), default=0)
        ef[n] = es[n] + duration[n]
    total = max(ef.values(), default=0)
    lf: dict[int, int] = {}
    ls: dict[int, int] = {}
    for n in reversed(order):
        lf[n] = min((ls[s] for s in succs[n]), default=total)
        ls[n] = lf[n] - duration[n]
    slack = {n: ls[n] - es[n] for n in order}

    # Longest chain of critical tasks: follow critical blockers that finish exactly when n starts.
    best: dict[int, int] = {}
    back: dict[int, int | None] = {}
    for n in order:
        if slack[n] != 0:
            continue
        chain = [p for p in preds[n] if slack[p] == 0 and ef[p] == es[n]]
        prev = max(chain, key=lambda p: (best[p], -p), default=None)
        back[n] = prev
        best[n] = duration[n] + (best[prev] if prev is not None else 0)
    path: list[int] = []
    ends = [n for n in best if ef[n] == total]
    if ends and total > 0:
        node: int | None = max(ends, key=lambda n: (best[n], -n))
        while node is not None:
            path.append(node)
            node = back[node]
        path.reverse()
    return {"slack": slack, "path": path, "days": total, "work_days": duration}
