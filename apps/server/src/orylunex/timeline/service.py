"""The baseline of a project: the dates of its plan, kept to compare the plan with later."""

from typing import Any

from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import InvalidError, NotFoundError
from orylunex.core.repository import unit_of_work
from orylunex.timeline.repository import Baseline, BaselineRepository, PlanRepository


class TimelineService:
    def __init__(self, plans: PlanRepository, baselines: BaselineRepository, clock: Clock = utcnow):
        self._plans = plans
        self._baselines = baselines
        self._unit = baselines.atomic  # the transaction of each write (unit_of_work)
        self._clock = clock

    def _check_project(self, project_id: int) -> None:
        if not self._baselines.project_exists(project_id):
            raise NotFoundError(f"Project {project_id} not found")

    @unit_of_work
    def save_baseline(self, project_id: int) -> dict[str, Any]:
        """Keep the start and due dates of the project's tasks that have a due date, in place of the baseline before."""
        self._check_project(project_id)
        tasks = {t.id: (t.start_date, t.due) for t in self._plans.plan(project_id) if t.due is not None}
        if not tasks:
            raise InvalidError("No task of this project has a due date yet: there is nothing to keep")
        saved = Baseline(project_id, self._clock(), tasks)
        self._baselines.save(saved)
        return {"saved_at": saved.saved_at.isoformat(), "tasks": len(tasks)}

    @unit_of_work
    def clear_baseline(self, project_id: int) -> None:
        self._check_project(project_id)
        if not self._baselines.delete(project_id):
            raise NotFoundError(f"Project {project_id} has no baseline")
