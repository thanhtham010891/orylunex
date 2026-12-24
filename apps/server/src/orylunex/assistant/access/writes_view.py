"""Barrier 2, the writes: every change a tool makes goes through `MemberWrites`, on things the input guard resolved in
the agent's projects. Refusals that would count or name what is elsewhere are reworded here."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.errors import (
    NO_ROOM,
    ONLY_PM_FINISHES,
    OTHER_TASK,
    PROJECT_QUESTIONS_FULL,
    REPORTS_FULL,
    TOO_MANY_QUESTIONS,
    ToolError,
)
from orylunex.assistant.features import Features
from orylunex.attachments.models import Attachment, StoredFile
from orylunex.attachments.service import StorageFullError
from orylunex.core.status import FINISHED
from orylunex.history.models import TaskEvent
from orylunex.questions.models import Question
from orylunex.questions.service import MAX_WAITING_PER_PROJECT, TooManyForProjectError, TooManyWaitingError
from orylunex.reports.models import MAX_REPORTS_A_DAY, Report
from orylunex.reports.service import TooManyReportsError
from orylunex.tasks.models import ProjectsIn, Task, TaskPatch, TaskStatus, TaskType
from orylunex.timeline.models import Plan


class DoneGate:
    """Only the active PM finishes or reopens a task of a project that has one.
    People are not bound by it."""

    def __init__(self, lookup: Lookup):
        self._lookup = lookup

    def new_category(self, changes: Mapping[str, Any]) -> str | None:
        """The category of the status `changes` move a task to, `done` for `skipped`; None if they keep its status."""
        if changes.get("status_id") is not None:
            return self._lookup.status_categories([changes["status_id"]]).get(changes["status_id"])
        if changes.get("status") is not None:
            status = str(TaskStatus(changes["status"]).value)
            return TaskStatus.DONE.value if status in FINISHED else status
        return None

    def check(self, membership: Membership, task: Task, new: str | None) -> None:
        """Refused when the status changes, the project has an active PM that is not this agent, and the task is
        finished now or would be: finishing, reopening, or moving between two Done statuses. A new task needs no
        check: `create_tasks` takes no status, so it starts unfinished."""
        if new is None or task.project_id is None:
            return
        pm = membership.pm_of(task.project_id)
        if pm is None or pm == membership.agent.id:
            return
        if new == TaskStatus.DONE.value or task.status.value in FINISHED:
            raise ToolError(ONLY_PM_FINISHES.format(code=membership.code_of(task.project_id), id=task.id))


class MemberWrites:
    """Every change first checks that the project it reaches is not paused, whatever the
    input guard checked before."""

    def __init__(self, features: Features, view: MemberView, scope: int | None = None):
        self._f = features
        self._view = view
        self._scope = scope
        self._gate = DoneGate(Lookup(features))

    def _open(self, task_id: int) -> Task:
        """A member task whose project's agents are not paused, and the one task of a session that has one."""
        if self._scope is not None and task_id != self._scope:
            raise ToolError(OTHER_TASK.format(id=self._scope))
        task = self._view.task(task_id)
        self._view.membership.check_not_paused(task.project_id)
        return task

    def add_task(self, project_id: int, assignee_id: int | None, **fields: Any) -> Task:
        """A new task in a member project, assigned to a person or to an agent of that project, if anyone."""
        self._view.membership.check_not_paused(project_id)
        self._view.assignable(project_id, assignee_id)
        if "type" in fields:
            fields["type"] = TaskType(fields["type"])
        return self._f.tasks.add(project_id=project_id, assignee_id=assignee_id, **fields)

    def place_after(self, task: Task, previous: Task) -> None:
        """Shows `task` right below `previous` on the board."""
        self._f.ordering.move(task.stored_id, after=previous.stored_id)

    def update(self, task_id: int, version: int, changes: Mapping[str, Any]) -> Task:
        task = self._open(task_id)
        self._gate.check(self._view.membership, task, self._gate.new_category(changes))
        # The task's own assignee, sent again, stays even when disabled since, as in the web UI (tasks/service.py).
        if "assignee_id" in changes and changes["assignee_id"] != task.assignee_id:
            self._view.assignable(task.project_id or 0, changes["assignee_id"])
        return self._f.tasks.update(task_id, expected_version=version, **changes)

    def release(self, task_id: int, version: int, reason: str) -> Task:
        """Gives back a task assigned to this agent and unfinished: nobody's from now, back to the project's first Open
        status if it was in progress, with `reason` as a comment. One change: refused, none of it is saved."""
        task = self._open(task_id)
        if task.assignee_id != self._view.membership.agent.id:
            raise ToolError(f"Task {task_id} is not assigned to you: only its assignee gives it back")
        if task.status.value in FINISHED:
            raise ToolError(f"Task {task_id} is finished: there is nothing to give back")
        changes: TaskPatch = {"assignee_id": None}
        if task.status == TaskStatus.IN_PROGRESS:
            changes["status"] = TaskStatus.OPEN
        released = self._f.tasks.update(task_id, expected_version=version, **changes)
        self._f.comments.add(task_id, reason)
        return released

    def link(self, task_id: int, blocked_by_id: int) -> None:
        self._open(task_id)
        self._open(blocked_by_id)
        self._f.dependencies.add(task_id, blocked_by_id)

    def unlink(self, task_id: int, blocked_by_id: int) -> None:
        self._open(task_id)
        self._open(blocked_by_id)
        self._f.dependencies.remove(task_id, blocked_by_id)

    def trash(self, task_id: int, version: int) -> None:
        self._open(task_id)
        self._f.tasks.delete(task_id, expected_version=version)

    def _check_moved(self, outcome: dict[str, Any]) -> dict[str, Any]:
        for project_id in dict.fromkeys(t["project_id"] for t in outcome["tasks"]):
            self._view.membership.check_not_paused(project_id)
        return outcome

    def preview_shift(self, task_id: int, old_date: date, new_date: date) -> dict[str, Any]:
        """What moving the followers would do; refused first if one that would move is in another project, then if
        one is in a paused project."""
        self._open(task_id)
        return self._check_moved(self._f.shift.preview(task_id, old_date, new_date, self._view.membership.projects))

    def shift(self, task_id: int, old_date: date, new_date: date, seen: Mapping[int, int], plan: str) -> dict[str, Any]:
        self._open(task_id)
        moved = self._f.shift.shift(task_id, old_date, new_date, seen, plan, self._view.membership.projects)
        return self._check_moved(moved)  # in the call's transaction: refused, nothing moves

    def plan(self, project_id: int) -> Plan:
        """The timeline of a member project, as `create_plan` reads it within its call."""
        return self._f.timeline.build(project_id)

    def comment(self, task_id: int, body: str) -> TaskEvent:
        self._open(task_id)
        return self._f.comments.add(task_id, body)

    def ask(self, task_id: int, question: str) -> tuple[Question, bool]:
        """Asks the PM of the task's project, or the people when it has no active PM or the asker is it. The
        question, and whether it went to the PM."""
        membership = self._view.membership
        project_id = self._open(task_id).project_id
        pm = membership.pm_of(project_id)
        recipient = pm if pm is not None and pm != membership.agent.id else None
        try:
            asked = self._f.questions.ask(task_id, question, ProjectsIn(membership.projects), recipient)
        except TooManyForProjectError:
            code = membership.code_of(project_id) if project_id is not None else ""
            raise ToolError(PROJECT_QUESTIONS_FULL.format(max=MAX_WAITING_PER_PROJECT, code=code)) from None
        except TooManyWaitingError:
            raise ToolError(TOO_MANY_QUESTIONS) from None
        return asked, recipient is not None

    def answer(self, question: Question, text: str) -> Question:
        """Answers, as its PM, a question `MemberView.question_for_me` gave."""
        self._view.membership.check_not_paused(question.project_id)
        return self._f.questions.answer(question.id, text, answered_by=self._view.membership.agent.id)

    def pass_on(self, question: Question) -> Question:
        """Passes on to the people a question `MemberView.question_for_me` gave: it waits for them from now on."""
        self._view.membership.check_not_paused(question.project_id)
        return self._f.questions.pass_on(question.id)

    def report(self, project_id: int, title: str, body: str) -> Report:
        """A report to the people about a member project, which the input guard checked this agent is the PM of."""
        membership = self._view.membership
        membership.check_not_paused(project_id)
        try:
            return self._f.reports.post(project_id, title, body)
        except TooManyReportsError:
            raise ToolError(REPORTS_FULL.format(code=membership.code_of(project_id), max=MAX_REPORTS_A_DAY)) from None

    def attach(self, task_id: int, stored: StoredFile) -> Attachment:
        self._open(task_id)
        try:
            return self._f.attachments.attach(task_id, stored)
        except StorageFullError:
            raise ToolError(NO_ROOM) from None


class FileShelf:
    """Writes the file an agent attaches before the transaction of its call, and deletes it if the call fails.
    Touches no table, so it needs no membership."""

    def __init__(self, features: Features):
        self._f = features

    def store(self, filename: str, content: bytes) -> StoredFile:
        try:
            return self._f.attachments.store(filename, content)
        except StorageFullError:
            raise ToolError(NO_ROOM) from None

    def discard(self, stored: StoredFile) -> None:
        self._f.attachments.discard(stored)
