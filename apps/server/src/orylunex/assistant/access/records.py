"""What a runner tells Orylunex of its work: the sessions it opens, the code they left, the merges. Records of the
team's PM, whose token the runner holds: they are no change of a task by an agent, so they pass no gate and count for
nothing. Each checks its caller itself, and what is not the PM's to say is not found."""

from collections.abc import Sequence
from typing import Any, Literal

from orylunex.actors.callers import LIVES
from orylunex.actors.models import Role
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.errors import not_found
from orylunex.assistant.features import Features
from orylunex.assistant.session_texts import text_of
from orylunex.proposals.models import Proposal
from orylunex.tasks.models import TaskType
from orylunex.team.sessions import SessionNote

SECONDS = int(LIVES.total_seconds())
MAX_FILES_SAID = 20
CONFLICTS = "Its code conflicts with its milestone's branch in"
# What to do comes first: a PM that is told only why waits for a person, and says it to nobody.
REFUSED = (
    "Write on the task what was refused, and assign it to a teammate again, to do without that. If it cannot be done"
    " without, say so to a person in a comment. The owner did not allow the change of"
)
UNFIT = "Tell a person in a comment on the task: its code cannot be merged as it is, because"
UNMERGED = """\
This task was closed with commits that are not merged: they stay on the branch `orylunex/task-{task}`, at `{commit}`. \
Reopened, it goes on there."""


class RunnerRecords:
    def __init__(self, features: Features, view: MemberView, orbit_id: int | None = None):
        self._f = features
        self._view = view
        self._orbit_id = orbit_id

    @property
    def _me(self) -> int:
        return self._view.membership.agent.id

    def open(
        self, project_id: int, code: str, kind: Literal["lead", "work"], actor_id: int, task_id: int | None
    ) -> dict[str, Any]:
        """A token for one session, and the text it starts with: the PM's own, or a teammate's on an unfinished task
        it has. The code of that task is not known from now until it is reported."""
        self._as_pm(project_id, "Project", code)
        self._view.membership.check_not_paused(project_id)
        agent = self._f.actors.get(actor_id)
        role = Role.PM if kind == "lead" else Role.TEAMMATE
        if agent is None or agent.disabled_at is not None or agent.projects.get(project_id) != role.value:
            raise not_found("Actor", actor_id)
        if task_id is not None:
            task = self._view.task(task_id)
            if task.project_id != project_id or task.assignee_id != actor_id or not task.is_open:
                raise not_found("Task", task_id)
            if task.type == TaskType.MILESTONE:  # what it says was agreed with a person
                raise not_found("Task", task_id)
            self._f.work.opened(task_id)
        session, token = self._f.callers.open(self._me, actor_id, project_id, kind, task_id, self._orbit_id)
        text = text_of(agent.name, code, task_id)
        return {"session": session, "agent": agent.public_id, "token": token, "seconds": SECONDS, "text": text}

    def renew(self, session_id: int) -> dict[str, Any]:
        if self._f.callers.renew(session_id, self._me) is None:
            raise not_found("Session", session_id)
        return {"seconds": SECONDS}

    def end(self, session_id: int) -> dict[str, Any]:
        if not self._f.callers.end(session_id, self._me):
            raise not_found("Session", session_id)
        return {"saved": True}

    def session(self, note: SessionNote) -> None:
        """How a session ended, or that it needs a person."""
        self._as_pm(note.project_id, "Session", note.id)
        self._f.team.sessions.keep(note, self._view.now())

    def code(self, task_id: int, commit: str | None) -> dict[str, Any]:
        """The code of a task after a session: the commit at the tip of its branch, None if it has none of its own.
        Taken while the project is paused too: the work was done before."""
        task = self._view.task(task_id)
        self._as_pm(task.project_id, "Task", task_id)
        self._f.work.reported(task, commit)
        return {"saved": True}

    def unmerged(self, task_id: int, commit: str) -> dict[str, Any]:
        """A person closed the task, and its code is in no branch of a milestone: said on the task."""
        task = self._view.task(task_id)
        self._as_pm(task.project_id, "Task", task_id)
        if task.is_open:
            raise not_found("Task", task_id)
        self._f.comments.add(task_id, UNMERGED.format(task=task_id, commit=commit[:10]))
        return {"saved": True}

    def begin_merge(self, proposal_id: int, project_id: int) -> dict[str, Any]:
        self._as_pm(project_id, "Proposal", proposal_id)
        self._view.membership.check_not_paused(project_id)
        merge = self._f.proposals.begin_merge(proposal_id)
        if merge is None:
            return {"begun": False, **self._ended(self._f.proposals.get(proposal_id))}
        return {"begun": True, "task": merge.task, "commit": merge.commit, "milestone": merge.milestone}

    def merged(self, proposal_id: int, project_id: int, commit: str) -> dict[str, Any]:
        self._as_pm(project_id, "Proposal", proposal_id)
        self._view.membership.check_not_paused(project_id)  # told again once the project works again
        if self._f.proposals.get(proposal_id).commit != commit:
            raise not_found("Proposal", proposal_id)
        return self._ended(self._f.proposals.merged(proposal_id, commit))

    def not_merged(self, proposal_id: int, project_id: int, said: Sequence[str], why: str) -> dict[str, Any]:
        """`why`: CONFLICTS, REFUSED or UNFIT, which `said`, files for the first two, goes on."""
        self._as_pm(project_id, "Proposal", proposal_id)
        listed = ", ".join(said[:MAX_FILES_SAID])
        if len(said) > MAX_FILES_SAID:
            listed += f" and {len(said) - MAX_FILES_SAID} more"
        return self._ended(self._f.proposals.not_merged(proposal_id, f"{why} {listed}"))

    @staticmethod
    def _ended(proposal: Proposal) -> dict[str, Any]:
        return {"state": proposal.state.value, "reason": proposal.reason}

    def _as_pm(self, project_id: int | None, kind: str, value: int | str) -> None:
        if not self._view.membership.is_pm(project_id):
            raise not_found(kind, value)
