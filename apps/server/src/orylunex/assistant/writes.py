"""The tools that write: a plan, tasks, changes, dependencies, the trash. The toolbox runs each call in one
transaction, so any error raised here undoes all of it. Each changes the agent's projects only, through
`MemberWrites`, on things the input guard checked."""

from typing import Any

from orylunex.assistant.access.binding import Access
from orylunex.assistant.errors import OTHER_MEMBER_PROJECT
from orylunex.assistant.inputs import (
    CreatePlanInput,
    CreateTasksInput,
    LinkTasksInput,
    NewTask,
    PlannedTask,
    ShiftFollowersInput,
    TrashTasksInput,
    UpdateTasksInput,
    repeated,
)
from orylunex.assistant.plans import MAX_CONFLICTS
from orylunex.assistant.toolbox import RolledBack, Tool, ToolError, about
from orylunex.assistant.views import compact, last_due
from orylunex.tasks.models import Task, TaskStatus

MANY_TIMES_BACK = 3
BACK_AGAIN = (
    "Task {id} has now gone back {times} times between the same two. Find what keeps it from settling: its text may"
    " have to say more, someone else may do it better, or it takes an answer (`ask_human`)."
)


def find_loop(blockers: dict[str, list[str]]) -> list[str] | None:
    """A loop of names, each blocked by the next one and the first repeated at the end, or None."""
    finished: set[str] = set()
    for start in blockers:
        path: list[str] = []
        on_path: set[str] = set()
        todo = [(start, False)]
        while todo:  # depth first, without recursion
            name, leaving = todo.pop()
            if leaving:
                path.pop()
                on_path.discard(name)
                finished.add(name)
            elif name in on_path:
                return [*path[path.index(name) :], name]
            elif name not in finished:
                path.append(name)
                on_path.add(name)
                todo.append((name, True))
                todo.extend((blocker, False) for blocker in blockers[name])
    return None


def check_links(tasks: list[PlannedTask]) -> None:
    """Every name is known and given once, and no task waits for itself, directly or not."""
    refs = {task.ref for task in tasks}
    for task in tasks:
        unknown = [name for name in task.blocked_by if isinstance(name, str) and name not in refs]
        if unknown:
            raise ToolError(f"task '{task.ref}': no task of this call has the ref '{unknown[0]}'")
        twice = repeated(task.blocked_by)
        if twice:
            raise ToolError(f"task '{task.ref}': blocked_by names '{twice[0]}' more than once")
    loop = find_loop({task.ref: [name for name in task.blocked_by if isinstance(name, str)] for task in tasks})
    if loop:
        raise ToolError(f"The tasks wait for each other: {' → '.join(loop)} (each one is blocked by the next)")


class Writes:
    def __init__(self, access: Access):
        self._a = access

    def _check_neighbours(self, project_id: int, name: str, ids: list[int]) -> None:
        for task_id in ids:
            project = self._a.resolved.task_project(task_id)
            if project != project_id:
                other = self._a.membership.code_of(project)
                raise ToolError(f"{name}: " + OTHER_MEMBER_PROJECT.format(id=task_id, code=other))

    def _create(self, project_id: int, tasks: list[tuple[str, NewTask]]) -> list[Task]:
        """The tasks, each with the name errors call it by, and what waits for them: in the same call, or a runner could
        start one before it has its milestone. The board shows them in this order, above the others."""
        for name, new in tasks:
            self._check_neighbours(project_id, name, new.blocks)
            twice = repeated(new.blocks)
            if twice:
                raise ToolError(f"{name}: blocks names {twice[0]} more than once")
        created: list[Task] = []
        for name, new in tasks:
            with about(name):
                task = self._a.writes.add_task(
                    project_id,
                    new.assignee_id,
                    title=new.title,
                    priority=new.priority,
                    due=new.due,
                    tags=new.tags,
                    description=new.description,
                    start_date=new.start_date,
                    type=new.type,
                    start_time=new.start_time,
                    due_time=new.due_time,
                )
            if created:  # a new task goes on top
                self._a.writes.place_after(task, created[-1])
            created.append(task)
        for (name, new), task in zip(tasks, created, strict=True):
            for waiting in new.blocks:
                with about(name):
                    self._a.writes.link(waiting, task.stored_id)
        return created

    def create_plan(self, data: CreatePlanInput) -> dict[str, Any]:
        """In one existing project, where the agent is a project manager (the input guard checked it): agents never
        make projects."""
        check_links(data.tasks)
        project_id = self._a.resolved.project(data.project)
        code = self._a.membership.code_of(project_id)
        for new in data.tasks:
            self._check_neighbours(project_id, f"task '{new.ref}'", [b for b in new.blocked_by if isinstance(b, int)])
        created = self._create(project_id, [(f"task '{t.ref}'", t) for t in data.tasks])
        ids = {new.ref: task.stored_id for new, task in zip(data.tasks, created, strict=True)}
        for new in data.tasks:
            for blocker in new.blocked_by:
                with about(f"task '{new.ref}'"):
                    self._a.writes.link(ids[new.ref], blocker if isinstance(blocker, int) else ids[blocker])

        outcome = self._outcome(project_id, data.tasks, ids)
        if data.dry_run:
            raise RolledBack({"saved": False, **outcome})
        made = [{"ref": ref, "id": task.id, "version": task.version} for ref, task in zip(ids, created, strict=True)]
        project = {"code": code, "name": next(p.name for p in self._a.view.projects() if p.id == project_id)}
        return {"saved": True, "project": project, "tasks": made, **outcome}

    def _outcome(self, project_id: int, tasks: list[PlannedTask], ids: dict[str, int]) -> dict[str, Any]:
        """What the plan of the whole project looks like, naming the new tasks by their ref (a trial has no ids that
        last) and the others by their id. Conflicts with a task the agent does not see are counted."""
        names: dict[int, str] = {task_id: ref for ref, task_id in ids.items()}
        plan = self._a.writes.plan(project_id)
        inside, outside = self._a.view.split_conflicts(
            [c for c in plan.conflicts if c.task.id in names or c.blocker.id in names]
        )
        conflicts = [
            {
                "task": names.get(c.task.id, c.task.id),
                "starts": c.starts.isoformat(),
                "blocker": names.get(c.blocker.id, c.blocker.id),
                "blocker_due": c.blocker_due.isoformat(),
            }
            for c in inside
        ]
        return compact(
            {
                "critical_path": {
                    "working_days": plan.critical_path_days,
                    "tasks": [names.get(i, i) for i in plan.critical_path if self._a.view.sees(i)],
                },
                "last_due_date": last_due(plan),
                "conflicts": conflicts[:MAX_CONFLICTS],
                "conflicts_left_out": max(0, len(conflicts) - MAX_CONFLICTS) or None,
                "conflicts_with_outside": outside or None,
                "without_due_date": [t.ref for t in tasks if t.due is None],
            }
        )

    def create_tasks(self, data: CreateTasksInput) -> dict[str, Any]:
        project_id = self._a.resolved.project(data.project)
        created = self._create(project_id, [(f"tasks.{i} ('{t.title}')", t) for i, t in enumerate(data.tasks)])
        return {"tasks": [{"id": t.id, "version": t.version, "title": t.title} for t in created]}

    def update_tasks(self, data: UpdateTasksInput) -> dict[str, Any]:
        me = self._a.membership.agent.id
        before = {t.stored_id: t for t in self._a.view.tasks([change.id for change in data.tasks])}
        updated = []
        for change in data.tasks:
            with about(f"task {change.id}"):
                updated.append(self._a.writes.update(change.id, change.version, change.changes()))
        warnings = [
            f"Task {t.id} is still yours: nobody else was woken."
            for t in updated
            if t.assignee_id == me
            and t.is_open
            and before[t.stored_id].status == TaskStatus.IN_PROGRESS
            and before[t.stored_id].status_id != t.status_id
        ]
        for t in updated:
            if t.is_open and t.assignee_id not in (None, before[t.stored_id].assignee_id):
                times = self._a.view.times_back(t.stored_id)
                if times >= MANY_TIMES_BACK:
                    warnings.append(BACK_AGAIN.format(id=t.id, times=times))
        return {"tasks": self._a.view.rows(updated)} | ({"warnings": warnings} if warnings else {})

    def link_tasks(self, data: LinkTasksInput) -> dict[str, Any]:
        for link in data.remove:  # first, so that one call can turn a dependency around
            with about(f"remove {link.task} blocked by {link.blocked_by}"):
                self._a.writes.unlink(link.task, link.blocked_by)
        for link in data.add:
            with about(f"add {link.task} blocked by {link.blocked_by}"):
                self._a.writes.link(link.task, link.blocked_by)
        return {"added": len(data.add), "removed": len(data.remove)}

    def trash_tasks(self, data: TrashTasksInput) -> dict[str, Any]:
        for task in data.tasks:
            with about(f"task {task.id}"):
                self._a.writes.trash(task.id, task.version)
        return {"trashed": len(data.tasks), "can_be_restored_for_days": self._a.view.trash_retention_days()}

    def shift_followers(self, data: ShiftFollowersInput) -> dict[str, Any]:
        """Refused first if a follower that would move is in a project the agent is not in, then if it is not a
        project manager where one moves: a dry run never shows what could not be saved."""
        writes, membership = self._a.writes, self._a.membership
        preview = writes.preview_shift(data.task, data.old_date, data.new_date)
        for project_id in dict.fromkeys(t["project_id"] for t in preview["tasks"]):
            membership.check_role("shift_followers", True, project_id)
        if data.dry_run:
            return {"saved": False, **_without_project_ids(preview)}
        seen = {t.id: t.version for t in data.tasks or []}
        moved = writes.shift(data.task, data.old_date, data.new_date, seen, data.plan or "")
        return {"saved": True, **_without_project_ids(moved)}

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "create_plan",
                "Create a whole plan at once: tasks and milestones with dates and dependencies, in one of your projects"
                " where you are a pm (by its code). `dry_run` shows the outcome first: the critical"
                " path in working days, the last due date, conflicts (a task that starts before the one that blocks it"
                " ends: a due day counts whole, so what waits, a milestone too, comes on a later day) and tasks without"
                " a due date, which the timeline leaves out. A task without an assignee is yours. Give dates on working"
                " days (see `overview`). The outcome is about the whole project: tasks that existed before are shown by"
                ' their id. A task of another project is linked with `link_tasks`. Say in each task what "done" means.'
                " Work that changes code is merged by milestone: such a task blocks exactly one milestone, directly"
                " (one already in the project by its id, in `blocks`), and is blocked by the tasks"
                " whose code it builds on, as tasks that do not wait for each other are worked on"
                " at the same time without each other's code. A milestone blocks no task, and has at most 20.",
                CreatePlanInput,
                self.create_plan,
                writes=True,
                changes=lambda data: len(data.tasks) + sum(len(t.blocked_by) + len(t.blocks) for t in data.tasks),
            ),
            Tool(
                "create_tasks",
                "Add up to 50 tasks to one of your projects, by its code. If they wait for each other or for another"
                " task, use `create_plan`. One without an assignee is yours. Give a task that changes code its"
                " milestone here, in `blocks`: work on it may start as soon as it is saved, without the code of a"
                " milestone it is not in yet.",
                CreateTasksInput,
                self.create_tasks,
                writes=True,
                changes=lambda data: len(data.tasks) + sum(len(t.blocks) for t in data.tasks),
            ),
            Tool(
                "update_tasks",
                "Change fields or the status of up to 50 tasks, in the order given. A field left out does not change;"
                " null clears a date or a time. A task cannot be done while a task that blocks it is not. In a project"
                " with a PM, only the PM finishes or reopens a task. Whoever a task is assigned to is started and"
                " remembers nothing: say on the task first what was done and what is left (`add_comment`). Returns the"
                " tasks with their new versions.",
                UpdateTasksInput,
                self.update_tasks,
                writes=True,
                destructive=True,
                changes=lambda data: len(data.tasks),
            ),
            Tool(
                "link_tasks",
                "Add or remove dependencies, 50 in total: a task that is blocked by another one cannot be done before"
                " it. Removals are done first. Runs of schedules have no dependencies. A"
                " task of yours may wait for any that you see; a person's waits for yours when they called you there,"
                " or when it is a milestone.",
                LinkTasksInput,
                self.link_tasks,
                writes=True,
                destructive=True,
                changes=lambda data: len(data.add) + len(data.remove),
            ),
            Tool(
                "shift_followers",
                "After the due date of a task moved (change it first with `update_tasks`), move the unfinished tasks"
                " that wait for it, directly or not, by as many working days, in every one of your projects (refused"
                " if one is in a project you are not in, or where you are not a pm). Finished tasks, and what follows"
                " them, stay. So do the tasks"
                " of people, with what waits for them: `stay` names those you see, to tell them. The task"
                " itself is not moved again. `dry_run` shows first what would move; save with"
                " `tasks` and `plan` from its answer. All move, or none: if a task, the"
                " working days or the holidays changed since the dry run, none moves; run it again. The moved tasks"
                " get new versions: read them again before changing them.",
                ShiftFollowersInput,
                self.shift_followers,
                writes=True,
                destructive=True,
                changes=lambda data: len(data.tasks or []),
            ),
            Tool(
                "trash_tasks",
                "Move up to 50 tasks to the trash. People can restore them there, until the number of days in the"
                " answer has passed. A run of a schedule cannot go to the trash alone: set it to skipped instead.",
                TrashTasksInput,
                self.trash_tasks,
                writes=True,
                destructive=True,
                changes=lambda data: len(data.tasks),
            ),
        ]


def _without_project_ids(outcome: dict[str, Any]) -> dict[str, Any]:
    """A shift's outcome without the project ids of its tasks: no tool takes a project id."""
    return {**outcome, "tasks": [{k: v for k, v in t.items() if k != "project_id"} for t in outcome["tasks"]]}
