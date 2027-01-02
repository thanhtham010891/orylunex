"""Moving the tasks that follow a task whose due date moved.

Nothing moves on its own: the user is shown what would move, then agrees. The dates are written through TaskService, so
its rules, versions and history apply to each task."""

import hashlib
import json
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, Literal, TypedDict

from orylunex.core.errors import ConflictError, InvalidError
from orylunex.core.http import MAX_DUE, MIN_DUE
from orylunex.core.repository import unit_of_work
from orylunex.tasks.lookup import active_task
from orylunex.tasks.models import ProjectsIn, Task
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.service import TaskService
from orylunex.timeline.repository import FollowerRepository
from orylunex.timeline.workdays import WorkCalendar

MAX_FOLLOWERS = 200
MAX_SHIFT_DAYS = 260  # working days: about a year


class FollowersElsewhereError(InvalidError):
    """Followers that would move are in projects the caller does not reach: they cannot be moved from here, and are
    counted without being named."""

    def __init__(self, count: int):
        super().__init__(f"{count} tasks that wait for it are in other projects: they cannot be moved from here")


class FollowersChangedError(ConflictError):
    """409: the move is not the one the preview showed: other tasks, other versions, or other dates (the working days
    or holidays changed meanwhile)."""

    code = "followers_changed"


class MovedDates(TypedDict, total=False):
    """The fields of TaskPatch that a shift changes: the dates the task has."""

    start_date: date
    due: date


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


class ShiftService:
    def __init__(
        self,
        tasks: TaskRepository,
        followers: FollowerRepository,
        task_service: TaskService,
        working_days: Callable[[], frozenset[int]],
        holidays: Callable[[date, date], dict[date, str]],
    ):
        self._tasks = tasks
        self._unit = tasks.atomic  # the transaction of each write (unit_of_work)
        self._followers = followers
        self._task_service = task_service
        self._working_days = working_days
        self._holidays = holidays

    def followers(self, task_id: int) -> list[Task]:
        """The unfinished tasks that wait for `task_id`, directly or through other unfinished tasks, nearest first. A
        finished task no longer holds anything up, so what follows it is left out."""
        return self._waiting(task_id, of_agents=False)[0]

    def _waiting(self, task_id: int, *, of_agents: bool) -> tuple[list[Task], list[Task]]:
        """The followers that move, nearest first, and those that stay (FollowerRepository.followers)."""
        links = self._followers.followers(task_id, MAX_FOLLOWERS, of_agents=of_agents)
        if links is None:
            raise InvalidError(f"More than {MAX_FOLLOWERS} tasks wait for this one: move them by hand")
        waiting: dict[int, list[Task]] = defaultdict(list)
        stay: dict[int, Task] = {}
        for blocker_id, task, moves in links:
            if moves:
                waiting[blocker_id].append(task)
            else:
                stay[task.stored_id] = task
        # Breadth first over the links read, each task's followers in the order they were linked.
        found: dict[int, Task] = {}
        todo = deque([task_id])
        while todo:
            for task in waiting[todo.popleft()]:
                if task.stored_id not in found:
                    found[task.stored_id] = task
                    todo.append(task.stored_id)
        return list(found.values()), list(stay.values())

    def _plan(
        self, task_id: int, old_date: date, new_date: date, projects: ProjectsIn | None
    ) -> tuple[int, list[tuple[Task, MovedDates]], list[Task]]:
        """How many working days, what moves, and what stays. With `projects`, followers that would move elsewhere
        refuse the move first, before any other check: those could name or count them."""
        active_task(self._tasks, task_id)
        if projects is not None and old_date != new_date:
            elsewhere = self._followers.followers_elsewhere(task_id, projects)
            if elsewhere:
                raise FollowersElsewhereError(elsewhere)
        calendar = WorkCalendar(self._working_days(), self._holidays)
        days = calendar.between(old_date, new_date)
        if abs(days) > MAX_SHIFT_DAYS:
            raise InvalidError(f"Tasks are moved by at most {MAX_SHIFT_DAYS} working days at once")
        if days == 0:
            return 0, [], []
        moves = []
        followers, stay = self._waiting(task_id, of_agents=projects is not None)
        for task in followers:  # never a run of a schedule: runs have no dependencies
            dates: MovedDates = {}
            if task.start_date is not None:
                dates["start_date"] = calendar.add(task.start_date, days)
            if task.due is not None:
                dates["due"] = calendar.add(task.due, days)
            if any(not MIN_DUE <= value <= MAX_DUE for value in (dates.get("start_date"), dates.get("due")) if value):
                raise InvalidError(f"Task {task.id} would move outside the years {MIN_DUE.year} to {MAX_DUE.year}")
            if dates:
                moves.append((task, dates))
        return days, moves, stay

    @staticmethod
    def _outcome(
        days: int, moves: list[tuple[Task, MovedDates]], stay: list[Task], projects: ProjectsIn | None
    ) -> dict[str, Any]:
        def change(task: Task, dates: MovedDates, name: Literal["start_date", "due"]) -> dict[str, str | None] | None:
            return {"from": _iso(getattr(task, name)), "to": _iso(dates[name])} if name in dates else None

        dues = [(task.due, dates["due"]) for task, dates in moves if "due" in dates and task.due is not None]
        outcome: dict[str, Any] = {
            "days": days,
            "tasks": [
                {
                    "id": task.id,
                    "title": task.title,
                    "project_id": task.project_id,
                    "start_date": change(task, dates, "start_date"),
                    "due": change(task, dates, "due"),
                    "version": task.version,
                }
                for task, dates in moves
            ],
            "last_due": {"from": _iso(max(old for old, _ in dues)), "to": _iso(max(new for _, new in dues))}
            if dues
            else None,
        }
        # What the user agrees to, in one value: the move sends it back, and is refused if it would do anything else.
        digest = hashlib.sha256(json.dumps(outcome, sort_keys=True).encode()).hexdigest()
        if projects is not None:
            named = [{"id": task.id, "title": task.title} for task in stay if projects.has(task)]
            outcome |= {"stay": named, "stay_outside": len(stay) - len(named)}
        return {**outcome, "plan": digest[:32]}

    def preview(
        self, task_id: int, old_date: date, new_date: date, projects: ProjectsIn | None = None
    ) -> dict[str, Any]:
        """What `shift` would do, saving nothing: the number of working days between the two dates, and each task
        that would move, with its dates before and after and the version the plan is based on. With `projects`, an agent
        asks: the tasks of people stay where they are, with what waits for them (`stay`; those the agent does not see
        are counted), and it is refused if a task that would move is in another project."""
        return self._outcome(*self._plan(task_id, old_date, new_date, projects), projects)

    @unit_of_work
    def shift(
        self,
        task_id: int,
        old_date: date,
        new_date: date,
        seen: Mapping[int, int],
        plan: str,
        projects: ProjectsIn | None = None,
    ) -> dict[str, Any]:
        """Move the start and due dates of every task that follows `task_id` by as many working days as there are from
        `old_date` to `new_date`, keeping their times. All of them move, or none. Returns what `preview` returns.

        `seen` is what the user agreed to: {id: version} of each task of the preview, and `plan` the preview's plan. If
        the tasks to move, or one of their versions, differ (someone edited one meanwhile, or the same move is sent
        twice), or they would land on other dates (the working days or holidays changed), none moves."""
        days, moves, stay = self._plan(task_id, old_date, new_date, projects)
        planned = {task.stored_id: task.version for task, _ in moves}
        if planned.keys() != seen.keys():
            raise FollowersChangedError("The tasks that follow changed since the preview: nothing moved")
        for moved_id, version in planned.items():
            if seen[moved_id] != version:
                raise FollowersChangedError(f"Task {moved_id} changed since the preview: nothing moved")
        outcome = self._outcome(days, moves, stay, projects)
        if outcome["plan"] != plan:
            raise FollowersChangedError(
                "The move differs from the preview (the working days or holidays changed): nothing moved"
            )
        for task, dates in moves:
            try:
                self._task_service.update(task.stored_id, expected_version=seen[task.stored_id], **dates)
            except InvalidError as exc:
                raise InvalidError(f"Task {task.id}: {exc}") from exc
        return outcome
