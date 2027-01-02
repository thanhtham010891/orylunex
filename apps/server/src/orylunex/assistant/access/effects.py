"""What a call changes, as the writes of its tool note it (writes_view.py): what the gate judges (gate.py), what a
proposal is compared with when it runs, and what its reader is shown."""

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, time
from typing import Any, Literal, get_args

from orylunex.proposals.models import OF_PAGE, USES, Basis, Touch
from orylunex.tasks.models import Task, TaskType, time_text
from orylunex.wiki.models import Page, PageTitle

PageAct = Literal["make_page", "change_page", "trash_page"]
Act = Literal["make", "change", "trash", "link", "unlink", "attach", "team", "brief", "say"] | PageAct
"""`say`: a comment, a question, an answer, a report; and a change that changes nothing."""

FIELDS = (
    "title",
    "description",
    "priority",
    "start_date",
    "start_time",
    "due",
    "due_time",
    "tags",
    "resume_on",
    "assignee_id",
)
DATES = frozenset({"start_date", "start_time", "due", "due_time"})
PAGE_FIELDS = {"title": "title", "description": "text", "tags": "tags", "place": "parent_id"}
"""What a call changes of a page, by its name in a basis: `text` there is that of a task that ends (Basis.ends)."""
PAGE_LABELS = {"description": "text"}
LONG = 200
"""A longer text is kept in a basis by its digest."""


@dataclass(frozen=True)
class Effect:
    """One change. The `fields` are {name: (before, after)}, as JSON values; `status` holds the id of a project's
    status. `finished`: the task was finished before; `closes`, `reopens`: this changes it. `new`: which new task of
    the call it is about (from 1). `blocker`: of a link, the task that is finished first. `page_id`: the page of a
    wiki it is about, whose `place` is the page above it, and `before` the one it was put right before. `agreed`: a
    person stood behind that page. `placed`: the call says where it goes, next to or below the pages in `named`, which
    may be where it is."""

    act: Act
    project_id: int | None
    task_id: int | None = None
    title: str = ""
    milestone: bool = False
    finished: bool = False
    closes: bool = False
    reopens: bool = False
    shifted: bool = False
    persons_text: bool = False  # the description it changes was last written by a person
    fields: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    blocker: int | None = None
    new: int | None = None
    new_blocker: int | None = None
    projects: frozenset[int] = frozenset()  # every project it reaches
    page_id: int | None = None
    agreed: bool = False
    placed: bool = False
    named: tuple[int, ...] = ()


def _plain(value: Any) -> Any:
    if isinstance(value, time):
        return time_text(value)
    if isinstance(value, date):
        return value.isoformat()
    return list(value) if isinstance(value, list) else value


def differences(before: Task | None, after: Task) -> dict[str, tuple[Any, Any]]:
    """The fields that differ; of a new task, those that were given."""
    empty = Task(id=None, title="")
    found = {}
    for name in FIELDS:
        old, new = getattr(before or empty, name), getattr(after, name)
        if old != new:
            found[name] = (None if before is None else _plain(old), _plain(new))
    if before is not None:
        old, new = before.status_id or before.status.value, after.status_id or after.status.value
        if old != new:
            found["status"] = (old, new)
    return found


class Effects:
    """The changes of one call, in the order they were made."""

    def __init__(self) -> None:
        self.found: list[Effect] = []
        self._new: dict[int, int] = {}

    def _task(self, task_id: int) -> tuple[int | None, int | None]:
        """An existing task by its id, one this call made by its place among the new ones: an id of a trial does not
        last."""
        new = self._new.get(task_id)
        return (task_id, None) if new is None else (None, new)

    def said(self, project_id: int | None) -> None:
        self.found.append(Effect("say", project_id))

    def made(self, task: Task) -> None:
        self._new[task.stored_id] = len(self._new) + 1
        self._add("make", task, fields=differences(None, task))

    def changed(self, before: Task, after: Task, *, persons_text: bool = False, shifted: bool = False) -> None:
        fields = differences(before, after)
        if not fields:
            self.said(before.project_id)
            return
        self._add(
            "change",
            before,
            fields=fields,
            finished=not before.is_open,
            closes=before.is_open and not after.is_open,
            reopens=not before.is_open and after.is_open,
            persons_text=persons_text,
            shifted=shifted,
        )

    def trashed(self, task: Task) -> None:
        self._add("trash", task, finished=not task.is_open)

    def attached(self, task: Task) -> None:
        self._add("attach", task, finished=not task.is_open)

    def linked(self, task: Task, blocker: Task, *, removed: bool = False) -> None:
        blocker_id, new_blocker = self._task(blocker.stored_id)
        self._add(
            "unlink" if removed else "link",
            task,
            blocker=blocker_id,
            new_blocker=new_blocker,
            projects=frozenset(p for p in (task.project_id, blocker.project_id) if p is not None),
        )

    def team(self, project_id: int) -> None:
        self.found.append(Effect("team", project_id, projects=frozenset({project_id})))

    def brief(self, project_id: int, before: str, after: str) -> None:
        fields = {"description": (before, after)}
        self.found.append(Effect("brief", project_id, fields=fields, projects=frozenset({project_id})))

    def page_written(
        self, project_id: int, before: Page | None, after: Page, place: tuple[int | None, int | None] | None = None
    ) -> None:
        """A page that was made (`before`: None), or changed: nothing of it is the same as nothing said. `place`: where
        the call puts it: below which page, and right before which one."""
        fields: dict[str, tuple[Any, Any]] = {}
        for name, attribute in PAGE_FIELDS.items():
            old, new = None if before is None else getattr(before, attribute), getattr(after, attribute)
            if old != new:
                fields[name] = (old, new)
        if before is None:
            self._page("make_page", project_id, after, fields)
            return
        if place is not None and place[1] is not None:
            fields["before"] = (None, place[1])
        if fields:
            self._page("change_page", project_id, before, fields, place)
        else:
            self.said(project_id)

    def pages_trashed(self, project_id: int, pages: Iterable[PageTitle]) -> None:
        for page in pages:
            self._page("trash_page", project_id, page, {})

    def _page(
        self,
        act: PageAct,
        project_id: int,
        page: Page | PageTitle,
        fields: dict[str, tuple[Any, Any]],
        place: tuple[int | None, int | None] | None = None,
    ) -> None:
        number = None if act == "make_page" else page.id  # the number of a trial does not last
        self.found.append(
            Effect(
                act,
                project_id,
                title=page.title,
                fields=fields,
                projects=frozenset({project_id}),
                page_id=number,
                agreed=page.agreed,
                placed=place is not None,
                named=tuple(i for i in place or () if i is not None),
            )
        )

    def _add(self, act: Act, task: Task, **more: Any) -> None:
        task_id, new = self._task(task.stored_id)
        reached = more.pop("projects", frozenset({task.project_id} if task.project_id is not None else ()))
        milestone = task.type == TaskType.MILESTONE
        self.found.append(
            Effect(act, task.project_id, task_id, task.title, milestone, new=new, projects=reached, **more)
        )


def basis_of(effects: Iterable[Effect], texts: Mapping[int, str]) -> Basis:
    """What a proposal keeps of the changes of its call. `texts`: the description of each task it finishes, which must
    still be the same when it runs."""
    touches: dict[Touch, None] = {}
    steps: list[Any] = []
    for e in effects:
        for touch in _touches(e):
            touches[touch] = None
        fields = {name: [_kept(old), _kept(new)] for name, (old, new) in e.fields.items()}
        if e.closes and e.task_id is not None and e.task_id in texts:
            fields["text"] = [_kept(texts[e.task_id]), None]
        steps.append([e.act, e.task_id if e.page_id is None else e.page_id, e.new, e.blocker, e.new_blocker, fields])
    closes = tuple(e.task_id for e in effects if e.closes and e.task_id is not None and not e.milestone)
    goals = tuple(e.title for e in effects if e.act == "make" and e.milestone)
    return Basis(tuple(touches), steps, closes, goals)


def _touches(e: Effect) -> list[Touch]:
    if e.act in ("link", "unlink"):
        named = tuple(t for t in (e.task_id, e.blocker) if t is not None)
        return [Touch("link" if len(named) == 2 else USES, named)] if named else []
    if e.act == "trash" and e.task_id is not None:
        return [Touch("trash", (e.task_id,))]
    if e.act in ("team", "brief"):
        return [Touch(e.act, ())]
    if e.page_id is not None:
        what = ["trash"] if e.act == "trash_page" else [name for name in e.fields if name != "before"]
        if e.placed and "place" not in what:
            what.append("place")
        return [Touch(OF_PAGE + name, (e.page_id,)) for name in what] + [Touch(OF_PAGE + USES, (i,)) for i in e.named]
    if e.task_id is None:
        return []
    return [Touch(name, (e.task_id,)) for name in e.fields] or [Touch(USES, (e.task_id,))]


def _kept(value: Any) -> Any:
    if isinstance(value, str) and len(value) > LONG:
        return "sha256:" + hashlib.sha256(value.encode()).hexdigest()
    return value


def first_difference(then: list[Any], now: list[Any]) -> str | None:
    """Why the changes of now are not those that were proposed; None if they are. Both are the `steps` of a basis."""
    if then == now:
        return None
    for old, new in zip(then, now, strict=False):
        if old == new:
            continue
        if old[0] == new[0] == "brief":
            return "The description of the project is no longer as it was when this was proposed"
        if old[:5] == new[:5] and old[1] is not None:
            noun, labels = ("page", PAGE_LABELS) if old[0] in get_args(PageAct) else ("task", {"text": "description"})
            for name, (was, _) in old[5].items():
                if name not in new[5] or new[5][name][0] != was:
                    label = labels.get(name, name.removesuffix("_id"))
                    return f"The {label} of {noun} {old[1]} is no longer as it was when this was proposed"
        break
    return "It would now change something else than what was proposed"
