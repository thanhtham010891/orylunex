"""The gate: which changes of a PM wait for somebody, judged by what a call would change, whatever tool it comes by. The
toolbox runs a call, asks the gate, and when it has to wait undoes it and keeps it as a proposal."""

from collections.abc import Sequence
from dataclasses import dataclass

from orylunex.actors.models import Role
from orylunex.assistant.access.effects import Effect, basis_of
from orylunex.assistant.access.view import MemberView
from orylunex.assistant.errors import (
    CODE_ALONE,
    CODE_NOWHERE,
    NOT_REPORTED,
    ONE_PROJECT,
    SAY_NOT_TRIED,
    SAY_WHY,
    ToolError,
)
from orylunex.assistant.features import Features
from orylunex.core.http import StrictBody
from orylunex.proposals.models import Basis, State
from orylunex.tasks.models import ProjectsIn, TaskType

SECOND_PM = False
"""Whether projects have a second PM. Until then what needs only that one takes effect at once."""
MAX_BLOCKED = 1_000
MILESTONE_FIELDS = frozenset({"title", "description", "due", "due_time"})


@dataclass(frozen=True)
class Needs:
    """Who has to agree to a change: the other PM of the project, a person."""

    other_pm: bool = False
    person: bool = False


NOBODY, OTHER_PM, BOTH = Needs(), Needs(other_pm=True), Needs(other_pm=True, person=True)


def needs(e: Effect) -> Needs:
    ends = e.closes or e.reopens or (e.finished and "status" in e.fields)  # the last: Done or Skipped is an outcome
    if e.milestone and (e.act in ("make", "trash") or ends or MILESTONE_FIELDS & e.fields.keys()):
        return BOTH
    # The order of the pages in a folder is nothing anybody agreed to.
    if e.act == "brief" or (
        e.agreed and (e.act == "trash_page" or (e.act == "change_page" and {*e.fields} - {"before"}))
    ):
        return BOTH
    if e.act in ("make", "trash", "link", "unlink", "team") or e.closes or e.reopens or e.shifted:
        return OTHER_PM
    if e.finished and (e.act == "attach" or {"title", "description"} & e.fields.keys()):
        return OTHER_PM
    return OTHER_PM if e.persons_text else NOBODY


@dataclass(frozen=True)
class Held:
    """A call that has to wait, as its proposal keeps it."""

    project_id: int
    why: str
    basis: Basis
    state: State
    commit: str | None


class Gate:
    def __init__(self, features: Features):
        self._f = features

    def judge(self, view: MemberView, tool: str, data: StrictBody, effects: Sequence[Effect]) -> Held | None:
        """None: the call takes effect now. Raises ToolError when it could not even be proposed."""
        if not effects and not getattr(data, "dry_run", False):
            raise RuntimeError(f"{tool} writes and does not say what it changes")
        roles = view.membership.roles
        decided = [e for e in effects if e.project_id is not None and roles.get(e.project_id) == Role.PM.value]
        commit = self._commit(view, effects)
        person = any(needs(e).person for e in decided)
        if not person and commit is None and not (SECOND_PM and any(needs(e).other_pm for e in decided)):
            return None
        reached = frozenset(p for e in effects for p in e.projects)
        if len(reached) != 1:
            raise ToolError(ONE_PROJECT)
        why = getattr(data, "why", None)
        if not why:
            raise ToolError(SAY_WHY.format(who="a person's agreement" if person else "the merge of its code"))
        ended = next((e.task_id for e in decided if e.milestone and e.closes), None)
        not_tried = getattr(data, "not_tried", None)
        if ended is not None and (not_tried is None or (not_tried and not not_tried.strip())):
            raise ToolError(SAY_NOT_TRIED.format(id=ended))
        (project_id,) = reached
        state = State.WAITS_PERSON if person else State.WAITS_MERGE
        return Held(project_id, why, self.basis(view, effects), state, commit)

    @staticmethod
    def basis(view: MemberView, effects: Sequence[Effect]) -> Basis:
        closed = [e.task_id for e in effects if e.closes and e.task_id is not None]
        return basis_of(effects, {t.stored_id: t.description for t in view.tasks(closed)} if closed else {})

    def _commit(self, view: MemberView, effects: Sequence[Effect]) -> str | None:
        """The commit a call has to wait for, as it closes the task of that code; refused while the code of a task it
        closes is not reported, when it changes anything else, or when the code has nowhere to go."""
        closed = [e.task_id for e in effects if e.closes and not e.milestone and e.task_id is not None]
        commit = None
        for task_id, work in self._f.work.many(closed).items():
            if work.code == "unreported":
                raise ToolError(NOT_REPORTED.format(id=task_id))
            if work.code == "commit":
                if len(effects) > 1 or not _only_ends(effects[0]):
                    raise ToolError(CODE_ALONE.format(id=task_id))
                self._check_milestone(view, task_id)
                commit = work.commit
        return commit

    def _check_milestone(self, view: MemberView, task_id: int) -> None:
        here = ProjectsIn(frozenset({view.task(task_id).project_id or 0}))
        blocks, _, _ = self._f.dependencies.blocking_within(task_id, here, MAX_BLOCKED)
        if sum(t.type == TaskType.MILESTONE and t.is_open for t in blocks) != 1:
            raise ToolError(CODE_NOWHERE.format(id=task_id))


def _only_ends(e: Effect) -> bool:
    """Whether a change is the end of a task and nothing else: that of a pending one also clears when it resumes."""
    others = e.fields.keys() - {"status"}
    return not others or (others == {"resume_on"} and e.fields["resume_on"][1] is None)
