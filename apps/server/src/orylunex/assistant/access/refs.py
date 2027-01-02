"""Barrier 1, the input guard: every id or code a tool takes is
declared with a reference type, and resolved against the agent's membership before the tool runs, inside the call's
transaction. A thing outside the agent's projects fails exactly as one that does not exist, then the agent's role is
checked in the project of every thing named."""

import types
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, Field, StrictStr

from orylunex.assistant.access.lookup import Lookup
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.errors import IS_A_PAGE, IS_A_TASK, ToolError, not_found
from orylunex.core.http import Id
from orylunex.projects.models import MAX_CODE_LENGTH


class Kind(StrEnum):
    """What an id names, as its not-found error says it."""

    TASK = "Task"
    PAGE = "Page"
    STATUS = "Status"
    ATTACHMENT = "Attachment"
    ACTOR = "Actor"
    PROJECT = "Project"
    QUESTION = "Question"
    PROPOSAL = "Proposal"


@dataclass(frozen=True)
class Ref:
    """Marks a field (or the items of a list) as naming a thing of `kind`. Without `role`, the agent must be a member
    of the thing's project, but its role there is not checked: the tool refuses another project with its own text."""

    kind: Kind
    role: bool = True
    page: bool = False
    """Of a task: a page of the wiki will do too, as both have comments and files."""


TaskRef = Annotated[Id, Ref(Kind.TASK)]
PageRef = Annotated[Id, Ref(Kind.PAGE)]
TaskOrPageRef = Annotated[Id, Ref(Kind.TASK, page=True)]
StatusRef = Annotated[Id, Ref(Kind.STATUS)]
AttachmentRef = Annotated[Id, Ref(Kind.ATTACHMENT)]
ActorRef = Annotated[Id, Ref(Kind.ACTOR)]
# A question the PM answers or passes on: who may is the tool's check (MemberView.question_for_me), with its own texts.
QuestionRef = Annotated[Id, Ref(Kind.QUESTION, role=False)]
ProposalRef = Annotated[Id, Ref(Kind.PROPOSAL)]
# A task a new one waits for, or blocks: one of another project is refused by the tool with its own text, not by the
# role there.
NeighbourRef = Annotated[Id, Ref(Kind.TASK, role=False)]
CODE_INPUT = r"^[A-Za-z][A-Za-z0-9-]{1,9}$"
ProjectCode = Annotated[
    StrictStr,
    Ref(Kind.PROJECT),
    Field(
        pattern=CODE_INPUT,
        max_length=MAX_CODE_LENGTH,
        description="A project's code, as `overview` lists them (any case)",
    ),
]

Found = tuple[str, Ref, int | str]
"""A reference in an input: its path (e.g. `tasks.3.id`), what it names, its value."""


def _ref_in(metadata: Any) -> Ref | None:
    return next((m for m in metadata if isinstance(m, Ref)), None)


def _fits(annotation: Any, value: Any) -> bool:
    """Whether `value` is of the type `annotation` names: picks the member of a union a value was validated as."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return _fits(get_args(annotation)[0], value)
    if origin is Literal:
        return value in get_args(annotation)
    if origin in (list, tuple, set, frozenset):
        return isinstance(value, origin)
    if origin in (Union, types.UnionType):
        return any(_fits(arg, value) for arg in get_args(annotation))
    if annotation is type(None):
        return value is None
    return isinstance(annotation, type) and isinstance(value, annotation) and not isinstance(value, bool)


def _walk(annotation: Any, value: Any, path: str, found: list[Found]) -> None:
    if value is None:
        return
    if isinstance(value, BaseModel):
        collect_into(value, path, found)
        return
    origin = get_origin(annotation)
    if origin is Annotated:
        base, *metadata = get_args(annotation)
        ref = _ref_in(metadata)
        if ref is not None:
            found.append((path, ref, value))
        else:
            _walk(base, value, path, found)
    elif origin in (Union, types.UnionType):
        arg = next((a for a in get_args(annotation) if _fits(a, value)), None)
        if arg is not None:
            _walk(arg, value, path, found)
    elif origin is list and isinstance(value, list):
        (item,) = get_args(annotation)
        for i, element in enumerate(value):
            _walk(item, element, f"{path}.{i}", found)


def collect_into(model: BaseModel, prefix: str, found: list[Found]) -> None:
    for name, info in type(model).model_fields.items():
        path = f"{prefix}.{name}" if prefix else name
        value = getattr(model, name)
        ref = _ref_in(info.metadata)
        if ref is not None:
            if value is not None:
                found.append((path, ref, value))
        else:
            _walk(info.annotation, value, path, found)


def collect(model: BaseModel) -> list[Found]:
    """Every reference of a validated input, in the order of its fields."""
    found: list[Found] = []
    collect_into(model, "", found)
    return found


@dataclass
class Resolved:
    """What the references of one call name, all checked: tasks, pages, statuses and attachments with their project,
    project codes (upper case) with their id, actors that exist."""

    tasks: dict[int, int] = field(default_factory=dict)
    pages: dict[int, int] = field(default_factory=dict)
    statuses: dict[int, int] = field(default_factory=dict)
    attachments: dict[int, int] = field(default_factory=dict)
    projects: dict[str, int] = field(default_factory=dict)
    actors: set[int] = field(default_factory=set)
    questions: dict[int, int] = field(default_factory=dict)
    proposals: dict[int, int] = field(default_factory=dict)

    def project(self, code: str) -> int:
        return self.projects[code.strip().upper()]

    def task_project(self, task_id: int) -> int:
        return self.tasks[task_id]


def _display(kind: Kind, value: int | str) -> int | str:
    return value.strip().upper() if kind == Kind.PROJECT and isinstance(value, str) else value


def _other_kind(ref: Ref, value: int, inside: frozenset[int], lookup: Lookup) -> tuple[Kind, int] | None:
    """What is not there as a task may be a page, and the other way round: its kind and project when the reference takes
    that too; a refusal that says what it is when it does not. None: there is nothing the agent sees."""
    if ref.kind == Kind.TASK:
        page = lookup.pages([value]).get(value)
        if page in inside and page is not None:
            if ref.page:
                return Kind.PAGE, page
            raise ToolError(IS_A_PAGE.format(id=value))
    elif ref.kind == Kind.PAGE and lookup.active_tasks([value]).get(value) in inside:
        raise ToolError(IS_A_TASK.format(id=value))
    return None


def check(tool: str, writes: bool, data: BaseModel, membership: Membership, lookup: Lookup) -> Resolved:
    """Resolves every reference of `data` (one query per kind): a thing that does not exist and a thing outside the
    agent's projects raise the same not-found error, the first in the order of the input. Then, for a tool that
    writes, no project of a thing named may be paused (questions aside: their tool checks it after its own checks).
    Then the agent's role must allow `tool` in the project of every thing named (but where a `Ref` says
    `role=False`)."""
    refs = collect(data)
    ids: dict[Kind, set[int]] = {}
    for _, ref, value in refs:
        if isinstance(value, int):
            ids.setdefault(ref.kind, set()).add(value)
    inside = membership.projects
    where: dict[Kind, dict[Any, int | None]] = {
        Kind.TASK: dict(lookup.active_tasks(ids.get(Kind.TASK, ()))),
        Kind.PAGE: dict(lookup.pages(ids[Kind.PAGE])) if Kind.PAGE in ids else {},
        Kind.STATUS: dict(lookup.statuses(ids.get(Kind.STATUS, ()))),
        Kind.ATTACHMENT: dict(lookup.attachments(ids.get(Kind.ATTACHMENT, ()))),
        Kind.QUESTION: (
            {q: p for q, (p, _) in lookup.questions(ids[Kind.QUESTION]).items()} if Kind.QUESTION in ids else {}
        ),
        Kind.PROPOSAL: dict(lookup.proposals(ids.get(Kind.PROPOSAL, ()))),
    }
    # Only the team: an actor outside it fails here, as one that never was, and not later than it.
    actors = lookup.actors(ids[Kind.ACTOR], inside) if Kind.ACTOR in ids else set()
    resolved = Resolved(actors=actors)
    named: list[int] = []
    touched: list[int] = []  # the projects a writing call reaches: none of them may be paused
    for _, ref, value in refs:
        kind = ref.kind
        if kind == Kind.PROJECT and isinstance(value, str):
            project_id = membership.resolve_code(value)
            resolved.projects[value.strip().upper()] = project_id
            named.append(project_id)
            touched.append(project_id)
        elif kind == Kind.ACTOR:
            if value not in actors:
                raise not_found(kind.value, value)
        else:
            project = where[kind].get(value)
            if project not in inside and isinstance(value, int):
                other = _other_kind(ref, value, inside, lookup)
                if other is not None:
                    kind, project = other
            if project is None or project not in inside or not isinstance(value, int):
                raise not_found(kind.value, _display(kind, value))
            found = {
                Kind.TASK: resolved.tasks,
                Kind.PAGE: resolved.pages,
                Kind.STATUS: resolved.statuses,
                Kind.ATTACHMENT: resolved.attachments,
                Kind.QUESTION: resolved.questions,
                Kind.PROPOSAL: resolved.proposals,
            }
            found[kind][value] = project
            if kind != Kind.QUESTION:
                touched.append(project)
            if ref.role:
                named.append(project)
    if writes:
        for project_id in dict.fromkeys(touched):
            membership.check_not_paused(project_id)
    for project_id in dict.fromkeys(named):
        membership.check_role(tool, writes, project_id)
    return resolved


def input_numbers(data: BaseModel) -> set[int | str]:
    """The values of the references of an input, the codes upper-cased: what an error text of its call may name."""
    return {_display(ref.kind, value) for _, ref, value in collect(data)}
