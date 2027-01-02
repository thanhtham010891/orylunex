from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

MAX_WHY_LENGTH = 2_000
MAX_REASON_LENGTH = 2_000


class State(StrEnum):
    WAITS_PM = "waits_pm"  # for the other PM: no project has two yet
    WAITS_PERSON = "waits_person"
    WAITS_MERGE = "waits_merge"  # agreed: the runner merges the code, then the task is closed
    APPLIED = "applied"
    OBJECTED = "objected"
    SENT_BACK = "sent_back"
    VOID = "void"  # could no longer be done as it was proposed; the reason is kept
    REPLACED = "replaced"  # its proposer proposed the same act again


WAITING = (State.WAITS_PM, State.WAITS_PERSON, State.WAITS_MERGE)
WAITS_FOR = {State.WAITS_PM: "the other PM", State.WAITS_PERSON: "a person", State.WAITS_MERGE: "the merge"}

USES = "uses"
"""What a call does with a task it names and does not change, such as the blocker of a new one."""
OF_PAGE = "page_"
"""Begins what a call does with a page of a wiki: with a field of it, "trash", or USES for the page above it."""


@dataclass(frozen=True)
class Touch:
    """One thing a call changes: a field of a task, a link of two (`tasks`: the one that waits, its blocker), or
    "trash". The same of a page, whose number is then in `tasks`, as no task has it."""

    what: str
    tasks: tuple[int, ...]

    @property
    def of_page(self) -> bool:
        return self.what.startswith(OF_PAGE)


@dataclass(frozen=True)
class Basis:
    """What a call was going to change when it was proposed. `steps`: every change with the values before and after, in
    order, as JSON values, compared when it runs. `closes`: the plain tasks it finishes. `goals`: the titles of the
    milestones it makes."""

    touches: tuple[Touch, ...] = ()
    steps: list[Any] = field(default_factory=list)
    closes: tuple[int, ...] = ()
    goals: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {
            "touches": [[t.what, list(t.tasks)] for t in self.touches],
            "steps": self.steps,
            "closes": list(self.closes),
            "goals": list(self.goals),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Basis":
        touches = tuple(Touch(what, tuple(tasks)) for what, tasks in data["touches"])
        return cls(touches, data["steps"], tuple(data["closes"]), tuple(data.get("goals", ())))

    @property
    def task_ids(self) -> set[int]:
        """Every existing task it names."""
        return {t for touch in self.touches if not touch.of_page for t in touch.tasks}

    @property
    def pages(self) -> list[int]:
        """Every existing page of a wiki it names, those it changes first."""
        return list(dict.fromkeys(p for touch in self.touches if touch.of_page for p in touch.tasks))

    @property
    def page_ids(self) -> set[int]:
        return set(self.pages)

    @property
    def changed(self) -> set[int]:
        """The existing tasks it changes or trashes themselves, not only links."""
        return {t for touch in self.acts if touch.what != "link" and not touch.of_page for t in touch.tasks}

    @property
    def ends(self) -> set[int]:
        """The existing tasks it finishes, milestones too: their steps keep the text each had (`basis_of`)."""
        return {task_id for _, task_id, _, _, _, fields in self.steps if "text" in fields}

    @property
    def milestones(self) -> set[int]:
        """The milestones it finishes."""
        return self.ends - set(self.closes)

    @property
    def acts(self) -> set[Touch]:
        return {t for t in self.touches if t.what not in (USES, OF_PAGE + USES)}

    @property
    def new_titles(self) -> set[str]:
        """What it makes, by title: its milestones, which it waits for; the tasks only when there is none."""
        if self.goals:
            return {title.casefold() for title in self.goals}
        made = (step[5].get("title") for step in self.steps if step[0] == "make")
        return {str(title[1]).casefold() for title in made if title}

    def clashes(self, other: "Basis") -> bool:
        """Whether both change one field or link, or one trashes a task or a page the other names."""

        def trashes(basis: "Basis") -> set[int]:
            return {i for t in basis.touches if t.what in ("trash", OF_PAGE + "trash") for i in t.tasks}

        def names(basis: "Basis") -> set[int]:
            return basis.task_ids | basis.page_ids

        return bool(self.acts & other.acts or trashes(self) & names(other) or trashes(other) & names(self))


@dataclass(frozen=True)
class Proposal:
    """A call of a PM that waits, or waited. `call` and `basis` are gone some time after its end. People and agents are
    {"id", "name", "kind"}."""

    id: int
    project_id: int
    proposer: dict[str, Any]
    chain_id: int
    tool: str
    why: str
    state: State
    created_at: datetime
    call: dict[str, Any] | None = None
    basis: Basis | None = None
    commit: str | None = None
    decided_by: dict[str, Any] | None = None
    decided_at: datetime | None = None
    reason: str = ""
    merging_until: datetime | None = None

    @property
    def not_tried(self) -> str | None:
        """What the proposer says nobody ran or looked at (`update_tasks`), while the call is kept."""
        return (self.call or {}).get("not_tried") or None

    @property
    def waits(self) -> bool:
        return self.state in WAITING

    @property
    def waits_for(self) -> str | None:
        return WAITS_FOR.get(self.state)


@dataclass(frozen=True)
class Shown:
    """What a waiting proposal would change if it ran now, worked out for who reads it. `problem`: why it could not run
    (then the changes may be missing). `texts`: of the tasks it finishes, the text last agreed beside the one of now,
    where they differ. `plan`: of a new plan, its critical path, last due date and tasks without a date."""

    changes: list[dict[str, Any]] = field(default_factory=list)
    problem: str | None = None
    texts: list[dict[str, Any]] = field(default_factory=list)
    plan: dict[str, Any] | None = None


@dataclass(frozen=True)
class Merge:
    """A closing that waits for its merge: the commit goes into the milestone's branch, then the task is closed."""

    proposal: int
    task: int
    commit: str
    milestone: int


Code = Literal["none", "unreported", "commit"]


@dataclass(frozen=True)
class Work:
    """`agreed_text`: the description a person wrote or that was agreed, kept since an agent changed it (None: it is
    the one of now)."""

    code: Code = "none"
    commit: str | None = None
    agreed_text: str | None = None
