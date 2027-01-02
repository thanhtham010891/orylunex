"""The tools that read a project as a whole: its plan, and how it goes. Through `MemberView`, as every read."""

from typing import Annotated, Any

from pydantic import Field

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ProjectCode
from orylunex.assistant.toolbox import Tool
from orylunex.assistant.views import baseline_view, compact, last_due, latest
from orylunex.core.http import StrictBody
from orylunex.tasks.models import TaskType

MAX_PLAN_TASKS = 200
MAX_CONFLICTS = 20
MAX_HEALTH_TASKS = 20


class GetPlanInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of one of your projects")]


class ProjectHealthInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of a project where you are the PM")]


class Plans:
    def __init__(self, access: Access):
        self._a = access

    def get_plan(self, data: GetPlanInput) -> dict[str, Any]:
        view = self._a.view
        # The whole project: what is cut below does not change the path or the slack.
        plan, conflicts, conflicts_outside = view.plan(self._a.resolved.project(data.project))
        dated = {bar.task.id: bar for bar in plan.bars}
        in_date_order = [*(bar.task for bar in plan.bars), *plan.unscheduled]
        order = [
            *plan.critical_path,
            *(t.id for t in in_date_order if t.is_open),
            *(t.id for t in in_date_order),
        ]
        ids = [i for i in dict.fromkeys(order) if view.sees(i)]
        path = [i for i in plan.critical_path if view.sees(i)]
        shown = ids[:MAX_PLAN_TASKS]
        rows = {row["id"]: row for row in view.rows(view.tasks(shown))}
        for task_id, row in rows.items():
            row.pop("project", None)
            bar = dated.get(task_id)
            if bar is not None:
                row.update(
                    compact(
                        {
                            "working_days": bar.work_days,
                            "blocked_by": [i for i in bar.blocked_by if view.sees(i)],
                            "critical": bar.critical or None,
                            "slack_days": bar.slack_days,
                            "baseline_due": bar.baseline_due.isoformat() if bar.baseline_due else None,
                            "slip_days": bar.slip_days,
                        }
                    )
                )
        return compact(
            {
                "critical_path": {"working_days": plan.critical_path_days, "task_ids": path},
                "last_due_date": last_due(plan),
                "baseline": baseline_view(plan.baseline, view.timezone()),
                "tasks": [rows[t.id] for t in in_date_order if t.id in rows],
                "tasks_left_out": len(ids) - len(shown) or None,
                "conflicts": [c.to_dict() for c in conflicts[:MAX_CONFLICTS]],
                "conflicts_left_out": max(0, len(conflicts) - MAX_CONFLICTS) or None,
                "conflicts_with_outside": conflicts_outside or None,
            }
        )

    def project_health(self, data: ProjectHealthInput) -> dict[str, Any]:
        view = self._a.view
        project_id = self._a.resolved.project(data.project)
        stats, health = view.health(project_id, MAX_HEALTH_TASKS)
        plan, _, _ = view.plan(project_id)

        def listed(ids: list[int]) -> list[dict[str, Any]]:
            rows = {row["id"]: row for row in view.rows(view.tasks(ids))}
            return [{k: v for k, v in rows[i].items() if k != "project"} for i in ids if i in rows]

        return compact(
            {
                "project": data.project,
                "total": stats["total"],
                "done": stats["done"],
                "overdue": stats.get("overdue", 0),
                "blocked": health.blocked,
                "blocked_by_outside": health.blocked_by_outside or None,
                "critical_path_end": latest(bar.due for bar in plan.bars if bar.critical),
                "latest_milestone_due": latest(bar.due for bar in plan.bars if bar.task.type == TaskType.MILESTONE),
                "stale": listed(health.stale),
                "stale_left_out": health.stale_total - len(health.stale) or None,
                "bouncing": listed(health.bouncing),
                "bouncing_left_out": health.bouncing_total - len(health.bouncing) or None,
            }
        )

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "get_plan",
                "The plan of one of your projects, by its code: its tasks in date order with their dependencies, the"
                " critical path, slack and date conflicts. The critical path is the longest chain of unfinished work,"
                " in working days, from the planned dates: it is not an end date, and it does not know today or"
                " lateness. `last_due_date` is the latest due date of the unfinished tasks. `slack_days` is how many"
                " working days a task can slip without moving the end. Tasks without a due date are not part of it. A"
                " conflict is a task planned to start before the task that blocks it ends; those with a task that you"
                " do not see are only counted (`conflicts_with_outside`). `baseline`, when the project has"
                " one: when its dates were saved, its latest due date then and now (all tasks, finished ones too), and"
                " the working days between; each task kept in it has its `baseline_due` and `slip_days`, the working"
                " days it is due later (negative: earlier).",
                GetPlanInput,
                self.get_plan,
            ),
            Tool(
                "project_health",
                "As the PM of a project, by its code: how it goes. Its tasks done and in all, overdue, blocked (and how"
                " many wait for a task you do not see), when its critical path ends against its latest"
                " milestone's due date, and two warnings, up to 20 tasks each, the most urgent first: `stale`, tasks in"
                " progress assigned to an agent with nothing in their history for 24 hours, and `bouncing`, tasks"
                " whose assignee changed 4 times or more in 7 days. Counted over that project only.",
                ProjectHealthInput,
                self.project_health,
            ),
        ]
