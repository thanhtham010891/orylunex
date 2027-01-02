"""Barrier 2, the writes: every change a tool makes goes through `MemberWrites`, on things the input guard resolved in
the agent's projects. Refusals that would count or name what is elsewhere are reworded here."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from orylunex.actors.models import ActorKind, Role
from orylunex.actors.roster import TeamChange, Wanted
from orylunex.assistant.access.effects import Effects
from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.page_writes import PageWrites
from orylunex.assistant.access.rights import Right
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.errors import (
    A_PERSONS,
    AGENTS_ONLY,
    EMPTY_BRIEF,
    NO_ROOM,
    NOT_YOURS_TO_LINK,
    ONLY_TALK,
    ONLY_THE_PM_TALKS,
    OTHER_TASK,
    PROJECT_QUESTIONS_FULL,
    REPORTS_FULL,
    SAME_BRIEF,
    SAY_FIRST,
    TAKE_FIRST,
    TAKEN,
    TEAMMATE_CLOSES,
    TEAMMATE_FIELDS,
    TEAMMATE_FINISHED,
    TEAMMATE_MILESTONE,
    TOO_MANY_QUESTIONS,
    PersonsTaskError,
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
from orylunex.tasks.models import Task, TaskStatus, TaskType
from orylunex.timeline.models import Plan


def new_category(lookup: Lookup, changes: Mapping[str, Any]) -> str | None:
    """The category of the status `changes` move a task to, `done` for `skipped`; None if they keep its status."""
    if changes.get("status_id") is not None:
        return lookup.status_categories([changes["status_id"]]).get(changes["status_id"])
    if changes.get("status") is not None:
        status = str(TaskStatus(changes["status"]).value)
        return TaskStatus.DONE.value if status in FINISHED else status
    return None


class MemberWrites:
    """Every change first checks that the project it reaches is not paused, whatever the
    input guard checked before."""

    def __init__(
        self,
        features: Features,
        view: MemberView,
        scope: int | None = None,
        *,
        replaying: bool = False,
        since: datetime | None = None,
    ):
        """`since`: when the calling session on one task began, if it is one. `replaying`: the call of a proposal
        runs. The versions it gave are old by now: what it changes is compared with what was proposed instead
        (assistant/executor.py)."""
        self._f = features
        self._view = view
        self._scope = scope
        self._replaying = replaying
        self._since = since
        self.effects = Effects()
        """What the call changes: every method below notes it, or the gate refuses the call."""
        self.pages = PageWrites(features, view, self.effects, replaying=replaying)

    def _open(self, task_id: int, need: Right = Right.WORK) -> Task:
        """A member task whose project's agents are not paused, where the agent has the right it needs, and the one
        task of a session that has one."""
        if self._scope is not None and task_id != self._scope:
            raise ToolError(OTHER_TASK.format(id=self._scope))
        task = self._view.task(task_id)
        self._view.membership.check_not_paused(task.project_id)
        if self._as_teammate(task) and not task.is_open:
            raise ToolError(TEAMMATE_FINISHED.format(id=task_id))
        self._check_right(task, need)
        return task

    def _check_right(self, task: Task, need: Right) -> None:
        right = self._view.rights.of(task)
        if right >= need:
            return
        if self._as_teammate(task):
            raise PersonsTaskError(TAKEN, task.stored_id)
        if right == Right.TAKE:
            raise PersonsTaskError(TAKE_FIRST, task.stored_id)
        raise PersonsTaskError(ONLY_TALK if right == Right.TALK else A_PERSONS, task.stored_id)

    def _last_word(self, task: Task) -> bool:
        """Whether the session of a teammate says what it did on its task, which was taken from it meanwhile: once."""
        if self._scope != task.id or not self._as_teammate(task) or self._view.rights.of(task) != Right.READ:
            return False
        return not self._f.whose.said_since_it_went(self._view.membership.agent.id, task.stored_id)

    def _check_assignee(self, project_id: int, assignee_id: int | None) -> None:
        """An agent gives work to agents only: what it needs of a person it asks."""
        self._view.assignable(project_id, assignee_id)
        actor = None if assignee_id is None else self._view.actor(assignee_id)
        if actor is None or actor.kind != ActorKind.AGENT:
            raise ToolError(AGENTS_ONLY)

    def _as_teammate(self, task: Task) -> bool:
        return self._view.membership.role(task.project_id) == Role.TEAMMATE.value

    def _expected(self, version: int) -> int | None:
        return None if self._replaying else version

    def add_task(self, project_id: int, assignee_id: int | None, **fields: Any) -> Task:
        """A new task in a member project, assigned to an agent of that project: its PM, who makes it, when no other is
        named."""
        self._view.membership.check_not_paused(project_id)
        if assignee_id is None:
            assignee_id = self._view.membership.agent.id
        self._check_assignee(project_id, assignee_id)
        if "type" in fields:
            fields["type"] = TaskType(fields["type"])
        task = self._f.tasks.add(project_id=project_id, assignee_id=assignee_id, **fields)
        self.effects.made(task)
        return task

    def place_after(self, task: Task, previous: Task) -> None:
        """Shows `task` right below `previous` on the board."""
        self._f.ordering.move(task.stored_id, after=previous.stored_id)

    def update(self, task_id: int, version: int, changes: Mapping[str, Any]) -> Task:
        task, membership = self._open(task_id, Right.TAKE), self._view.membership
        assigns = "assignee_id" in changes and changes["assignee_id"] != task.assignee_id
        if not assigns:  # a task of a person that nobody has: in the same call, somebody gets it
            self._check_right(task, Right.WORK)
        persons = "description" in changes and not self._f.queries.text_writers([task_id]).get(task_id, (False,))[0]
        if self._as_teammate(task):
            self._check_teammate(task, changes, new_category(self._view.lookup, changes), persons)
        # The task's own assignee, sent again, stays even when disabled since, as in the web UI (tasks/service.py).
        if assigns:
            self._check_assignee(task.project_id or 0, changes["assignee_id"])
            if self._since is not None and not self._f.comments.said(task_id, membership.agent.id, self._since):
                raise ToolError(SAY_FIRST.format(id=task_id))  # whoever has it next remembers nothing
        after = self._f.tasks.update(task_id, expected_version=self._expected(version), **changes)
        if task.is_open and after.description != task.description:
            self._f.work.text_changes(task, by_a_person_before=persons)
        self.effects.changed(task, after, persons_text=persons and after.description != task.description)
        return after

    @staticmethod
    def _check_teammate(task: Task, changes: Mapping[str, Any], category: str | None, persons_text: bool) -> None:
        """A teammate writes the status and the assignee of its task, and its text unless a person wrote it last; of a
        milestone nothing."""
        if task.type == TaskType.MILESTONE:
            raise ToolError(TEAMMATE_MILESTONE.format(id=task.id))
        if category == TaskStatus.DONE.value:
            raise ToolError(TEAMMATE_CLOSES.format(id=task.id))
        free = {"status", "status_id", "resume_on", "assignee_id"} | (set() if persons_text else {"description"})
        fields = [name for name in changes if name not in free]
        if fields:
            raise ToolError(TEAMMATE_FIELDS.format(id=task.id, fields=", ".join(fields)))

    def _check_link(self, task: Task, blocker: Task) -> None:
        """Its own task may wait for any it sees. What a person made waits for its own only when it was called there,
        or when it is a milestone."""
        if self._view.rights.of(task) == Right.WORK:
            return
        waits = task.type == TaskType.MILESTONE or self._view.rights.of(task) >= Right.TALK
        if not waits or self._view.rights.of(blocker) != Right.WORK:
            raise PersonsTaskError(NOT_YOURS_TO_LINK, task.stored_id)

    def link(self, task_id: int, blocked_by_id: int) -> None:
        task, blocker = self._open(task_id, Right.READ), self._open(blocked_by_id, Right.READ)
        self._check_link(task, blocker)
        self._f.dependencies.add(task_id, blocked_by_id)
        self.effects.linked(task, blocker)

    def unlink(self, task_id: int, blocked_by_id: int) -> None:
        task, blocker = self._open(task_id, Right.READ), self._open(blocked_by_id, Right.READ)
        self._check_link(task, blocker)
        self._f.dependencies.remove(task_id, blocked_by_id)
        self.effects.linked(task, blocker, removed=True)

    def trash(self, task_id: int, version: int) -> None:
        task = self._open(task_id)
        self._f.tasks.delete(task_id, expected_version=self._expected(version))
        self.effects.trashed(task)

    def _check_moved(self, outcome: dict[str, Any]) -> dict[str, Any]:
        for project_id in dict.fromkeys(t["project_id"] for t in outcome["tasks"]):
            self._view.membership.check_not_paused(project_id)
        return outcome

    def preview_shift(self, task_id: int, old_date: date, new_date: date) -> dict[str, Any]:
        """What moving the followers would do; refused first if one that would move is in another project, then if
        one is in a paused project."""
        self._open(task_id, Right.READ)
        return self._check_moved(self._f.shift.preview(task_id, old_date, new_date, self._view.everywhere))

    def shift(self, task_id: int, old_date: date, new_date: date, seen: Mapping[int, int], plan: str) -> dict[str, Any]:
        self._open(task_id, Right.READ)
        mine = self._view.everywhere
        if self._replaying:
            preview = self._f.shift.preview(task_id, old_date, new_date, mine)
            seen, plan = {t["id"]: t["version"] for t in preview["tasks"]}, preview["plan"]
        before = {t.stored_id: t for t in self._view.tasks(list(seen))}
        moved = self._f.shift.shift(task_id, old_date, new_date, seen, plan, mine)
        self._check_moved(moved)  # in the call's transaction: refused, nothing moves
        for after in self._view.tasks([t["id"] for t in moved["tasks"]]):
            self.effects.changed(before[after.stored_id], after, shifted=True)
        if not moved["tasks"]:
            self.effects.said(self._view.task(task_id).project_id)
        return moved

    def plan(self, project_id: int) -> Plan:
        """The timeline of a member project, as `create_plan` reads it within its call."""
        return self._f.timeline.build(project_id)

    def comment_page(self, page_id: int, body: str, *, note: bool = False) -> TaskEvent:
        """A comment on a page of the wiki: of the agents only the PM's, on any page of its project."""
        project_id, membership = self._view.pages.get(page_id).project_id, self._view.membership
        membership.check_not_paused(project_id)
        if not membership.is_pm(project_id):
            raise ToolError(ONLY_THE_PM_TALKS.format(id=page_id))
        if self._scope is not None:
            raise ToolError(OTHER_TASK.format(id=self._scope))
        self.effects.said(project_id)
        return self._f.comments.add(page_id, body, note=note)

    def comment(self, task_id: int, body: str, *, note: bool = False) -> TaskEvent:
        task = self._open(task_id, Right.READ)
        if not self._last_word(task):
            self._check_right(task, Right.TALK)
        self.effects.said(task.project_id)
        return self._f.comments.add(task_id, body, note=note)

    def ask(self, task_id: int, question: str) -> tuple[Question, bool]:
        """Asks the PM of the task's project, or the people when it has no active PM or the asker is it. The
        question, and whether it went to the PM."""
        membership = self._view.membership
        project_id = self._open(task_id).project_id
        self.effects.said(project_id)
        pm = membership.pm_of(project_id)
        recipient = pm if pm is not None and pm != membership.agent.id else None
        try:
            asked = self._f.questions.ask(task_id, question, self._view.everywhere, recipient)
        except TooManyForProjectError:
            code = membership.code_of(project_id) if project_id is not None else ""
            raise ToolError(PROJECT_QUESTIONS_FULL.format(max=MAX_WAITING_PER_PROJECT, code=code)) from None
        except TooManyWaitingError:
            raise ToolError(TOO_MANY_QUESTIONS) from None
        return asked, recipient is not None

    def answer(self, question: Question, text: str) -> Question:
        """Answers, as its PM, a question `MemberView.question_for_me` gave."""
        self._view.membership.check_not_paused(question.project_id)
        self.effects.said(question.project_id)
        return self._f.questions.answer(question.id, text, answered_by=self._view.membership.agent.id)

    def pass_on(self, question: Question) -> Question:
        """Passes on to the people a question `MemberView.question_for_me` gave: it waits for them from now on."""
        self._view.membership.check_not_paused(question.project_id)
        self.effects.said(question.project_id)
        return self._f.questions.pass_on(question.id)

    def set_team(self, project_id: int, wanted: Sequence[Wanted]) -> TeamChange:
        """The teammates of a member project, which the input guard checked this agent is the PM of."""
        self._view.membership.check_not_paused(project_id)
        self.effects.team(project_id)
        return self._f.roster.set_team(project_id, wanted)

    def set_brief(self, project_id: int, text: str) -> None:
        """Another Brief for a member project, which the input guard checked this agent is the PM of."""
        self._view.membership.check_not_paused(project_id)
        if not text.strip():
            raise ToolError(EMPTY_BRIEF)
        before = self._view.project(project_id).description
        after = self._f.projects.update(project_id, description=text).description
        if after == before:
            raise ToolError(SAME_BRIEF)
        self.effects.brief(project_id, before, after)

    def report(self, project_id: int, title: str, body: str) -> Report:
        """A report to the people about a member project, which the input guard checked this agent is the PM of."""
        membership = self._view.membership
        membership.check_not_paused(project_id)
        self.effects.said(project_id)
        try:
            return self._f.reports.post(project_id, title, body)
        except TooManyReportsError:
            raise ToolError(REPORTS_FULL.format(code=membership.code_of(project_id), max=MAX_REPORTS_A_DAY)) from None

    def attach(self, task_id: int, stored: StoredFile) -> Attachment:
        self.effects.attached(self._open(task_id, Right.TALK))
        try:
            return self._f.attachments.attach(task_id, stored)[0]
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
