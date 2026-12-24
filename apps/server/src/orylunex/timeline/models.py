"""The plan of a project, as a timeline shows it: read models, computed by queries.py and never saved."""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from orylunex.tasks.models import PlanTask, time_text


@dataclass(frozen=True, slots=True)
class PlanBar:
    """A dated task of a plan. `slack_days` is None for a finished task, the last three for one that is not in the
    project's baseline."""

    task: PlanTask
    due: date
    duration_days: int
    work_days: int
    blocked_by: list[int]  # its blockers inside the plan
    slack_days: int | None
    critical: bool
    baseline_start: date | None
    baseline_due: date | None
    slip_days: int | None  # working days its due date is later than in the baseline


@dataclass(frozen=True, slots=True)
class Conflict:
    """A task that begins, on `starts`, before one of its unfinished blockers ends."""

    task: PlanTask
    blocker: PlanTask
    starts: date
    starts_time: time | None
    blocker_due: date

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "starts_before_blocker_due",
            "task": {"id": self.task.id, "title": self.task.title},
            "blocker": {"id": self.blocker.id, "title": self.blocker.title},
            "starts": self.starts.isoformat(),
            "starts_time": time_text(self.starts_time),
            "blocker_due": self.blocker_due.isoformat(),
            "blocker_due_time": time_text(self.blocker.due_time),
        }


@dataclass(frozen=True, slots=True)
class BaselineSummary:
    """When the baseline was saved, the last due date then (`end`) and now, and the working days between them."""

    saved_at: datetime
    end: date
    end_now: date | None
    slip_days: int | None


@dataclass(frozen=True, slots=True)
class Plan:
    span: tuple[date, date] | None  # the first and the last day shown, those of the baseline included
    bars: list[PlanBar]  # in date order
    unscheduled: list[PlanTask]  # without a due date
    conflicts: list[Conflict]
    baseline: BaselineSummary | None
    critical_path: list[int]
    critical_path_days: int
    working_days: list[int]
    holidays: dict[date, str]  # around `span`, in date order
