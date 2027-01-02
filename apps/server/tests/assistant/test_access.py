"""The parts of assistant/access alone: Membership, the input guard (refs), the redaction of the history and the
output guard (egress), over a lookup made up here."""

from datetime import UTC, datetime
from typing import Annotated

import pytest
from pydantic import Field

from orylunex.actors.models import Actor, ActorKind
from orylunex.assistant.access import refs
from orylunex.assistant.access.egress import EgressGuard
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.access.redact import Redactor
from orylunex.assistant.access.refs import ActorRef, AttachmentRef, ProjectCode, StatusRef, TaskRef
from orylunex.assistant.errors import GENERIC, ToolError
from orylunex.core.http import StrictBody
from orylunex.history.models import TaskEvent

AGENT = Actor(
    id=5,
    name="bot",
    kind=ActorKind.AGENT,
    created_at=datetime(2026, 12, 1, tzinfo=UTC),
    public_id="act_00000005",
    projects={1: "pm", 3: "teammate"},
)
# Project 1 (AA, pm), 2 (ZU, outside), 3 (CC, teammate); Home is None.
TASKS = {10: 1, 11: 1, 20: 2, 30: 3, 40: None}
STATUSES = {100: 1, 200: 2, 300: 3}
ATTACHMENTS = {1000: 1, 2000: 2}
PAGES = {70: 1, 80: 2}
ACTORS = {1, 5, 6}


class FakeLookup:
    def active_tasks(self, ids):
        return {i: TASKS[i] for i in ids if i in TASKS}

    any_tasks = active_tasks

    def pages(self, ids):
        return {i: PAGES[i] for i in ids if i in PAGES}

    def statuses(self, ids):
        return {i: STATUSES[i] for i in ids if i in STATUSES}

    def attachments(self, ids):
        return {i: ATTACHMENTS[i] for i in ids if i in ATTACHMENTS}

    def proposals(self, ids):
        return {}

    def actors(self, ids, projects):
        return set(ids) & ACTORS


@pytest.fixture
def membership():
    return Membership.of(AGENT, [(1, "pm", "AA"), (3, "teammate", "cc")])


# ---------------- Membership ----------------


def test_a_membership_answers_by_project_and_by_code(membership):
    assert (membership.projects, membership.role(1), membership.role(2), membership.role(None)) == (
        frozenset({1, 3}),
        "pm",
        None,
        None,
    )
    assert [membership.resolve_code(c) for c in ("aa", " AA ", "Cc")] == [1, 1, 3]
    assert (membership.code_of(3), membership.leads()) == ("CC", True)
    for code in ("ZU", "home", "zz"):
        with pytest.raises(ToolError, match=f"^Project {code.upper()} not found$"):
            membership.resolve_code(code)


def test_the_key_changes_with_any_membership_role_code_or_version(membership):
    same = Membership.of(AGENT, [(3, "teammate", "CC"), (1, "pm", "AA")])
    assert same.key == membership.key
    for other in (
        Membership.of(AGENT, [(1, "pm", "AA")]),
        Membership.of(AGENT, [(1, "deputy", "AA"), (3, "teammate", "CC")]),
        Membership.of(AGENT, [(1, "pm", "AB"), (3, "teammate", "CC")]),
        Membership.of(Actor(**{**AGENT.__dict__, "version": 2}), [(1, "pm", "AA"), (3, "teammate", "CC")]),
    ):
        assert other.key != membership.key


def test_no_project_reaches_nothing_and_leads_nowhere():
    alone = Membership.of(AGENT, [])
    assert (alone.projects, alone.leads()) == (frozenset(), False)


def test_a_role_allows_what_it_allows(membership):
    membership.check_role("trash_tasks", True, 1)
    membership.check_role("find_tasks", False, 3)
    with pytest.raises(ToolError, match=r"^You are a teammate in project CC: create_tasks is not allowed there$"):
        membership.check_role("create_tasks", True, 3)
    teammate = Membership.of(AGENT, [(1, "teammate", "AA")])
    assert not teammate.leads()
    teammate.check_role("update_tasks", True, 1)
    with pytest.raises(ToolError, match="You are a teammate in project AA: create_plan"):
        teammate.check_role("create_plan", True, 1)
    with pytest.raises(ToolError, match="You are a teammate in project AA: team_status"):
        teammate.check_role("team_status", False, 1)


# ---------------- the input guard ----------------


class Change(StrictBody):
    id: TaskRef
    status_id: StatusRef | None = None
    assignee_id: ActorRef | None = None


class Every(StrictBody):
    project: ProjectCode | None = None
    projects: list[ProjectCode] | None = None
    task: TaskRef | None = None
    blocked_by: list[TaskRef | Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    attachment: AttachmentRef | None = None
    changes: list[Change] = Field(default_factory=list)


def check(membership, tool="find_tasks", writes=False, **data):
    return refs.check(tool, writes, Every.model_validate(data), membership, FakeLookup())


def test_every_shape_of_reference_is_found():
    data = Every.model_validate(
        {
            "project": "aa",
            "projects": ["AA", "CC"],
            "task": 10,
            "blocked_by": [11, "ref"],
            "attachment": 1000,
            "changes": [{"id": 30, "status_id": 300, "assignee_id": 6}],
        }
    )
    found = {(ref.kind.value, value) for _, ref, value in refs.collect(data)}
    assert found == {
        ("Project", "aa"),
        ("Project", "AA"),
        ("Project", "CC"),
        ("Task", 10),
        ("Task", 11),
        ("Attachment", 1000),
        ("Task", 30),
        ("Status", 300),
        ("Actor", 6),
    }
    assert refs.input_numbers(data) >= {"AA", "CC", 10, 11, 1000, 30, 300, 6}


def test_member_references_resolve_to_their_projects(membership):
    resolved = check(membership, project="aa", task=10, attachment=1000, changes=[{"id": 30, "status_id": 300}])
    assert (resolved.project("AA"), resolved.task_project(10), resolved.tasks[30], resolved.statuses[300]) == (
        1,
        1,
        3,
        3,
    )


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"task": 20}, "Task 20 not found"),  # another project
        ({"task": 40}, "Task 40 not found"),  # Home
        ({"task": 99}, "Task 99 not found"),  # nothing
        ({"blocked_by": [11, 20]}, "Task 20 not found"),
        ({"attachment": 2000}, "Attachment 2000 not found"),
        ({"changes": [{"id": 10, "status_id": 200}]}, "Status 200 not found"),
        ({"changes": [{"id": 10, "assignee_id": 77}]}, "Actor 77 not found"),
        ({"project": "zu"}, "Project ZU not found"),
        ({"projects": ["AA", "home"]}, "Project HOME not found"),
    ],
)
def test_an_outside_reference_fails_as_one_that_does_not_exist(membership, data, text):
    with pytest.raises(ToolError) as refused:
        check(membership, **data)
    assert str(refused.value) == text


def test_the_role_is_checked_where_each_reference_is(membership):
    check(membership, "trash_tasks", True, changes=[{"id": 10}])
    with pytest.raises(ToolError, match="You are a teammate in project CC: trash_tasks"):
        check(membership, "trash_tasks", True, changes=[{"id": 10}, {"id": 30}])


# ---------------- the redaction of the history ----------------


def event(type_, **changes):
    return TaskEvent(
        id=1, task_id=10, type=type_, changes=changes, created_at=datetime(2026, 12, 10, tzinfo=UTC), actor=None
    )


def test_the_history_shows_nothing_of_the_projects_the_agent_is_not_in(membership):
    redactor = Redactor(membership, FakeLookup())
    seen = redactor.events(
        [
            event("dependency_added", task={"id": 11, "title": "Inside"}),
            event("dependency_added", task={"id": 20, "title": "Zulu"}),
            event("dependency_removed", task={"id": 99, "title": "Gone"}),
            event("updated", project={"from": None, "to": {"id": 1, "name": "Alpha"}}),
            event("updated", project={"from": {"id": 2, "name": "Zulu"}, "to": {"id": 1, "name": "Alpha"}}),
            event("updated", status_name={"from": {"id": 200, "name": "Zulu"}, "to": {"id": 100, "name": "Doing"}}),
            event("trashed", reason="project_deleted", project={"id": 2, "name": "Zulu"}),
            event("asked", question_id=7, question="Why?"),
            event("answered", question_id=7, answer="Because"),
            event("created", title="T"),
            event("never_seen_before", hidden="Zulu"),
        ]
    )
    assert [e.changes for e in seen] == [
        {"task": {"id": 11, "title": "Inside"}},
        {"task": {"outside": True}},
        {"task": {"outside": True}},
        {"project": {"from": None, "to": {"code": "AA", "name": "Alpha"}}},
        {"project": {"from": {"outside": True}, "to": {"code": "AA", "name": "Alpha"}}},
        {"status_name": {"from": {"outside": True}, "to": {"name": "Doing"}}},
        {"reason": "project_deleted", "project": {"outside": True}},
        {"question": "Why?"},
        {"answer": "Because"},
        {"title": "T"},
        {},
    ]


def test_every_event_type_of_the_history_is_classified():
    """A new event type must be added to assistant/access/redact.py: until then it shows nothing (and the output
    guard would refuse it)."""
    from typing import get_args

    from orylunex.assistant.access import redact
    from orylunex.history.models import EVENT_TYPES

    classified = redact.PLAIN_EVENTS | redact.QUESTION_EVENTS | redact.LINK_EVENTS | {"trashed", "updated"}
    classified |= redact.PAGE_EVENTS
    assert set(get_args(EVENT_TYPES)) == classified


# ---------------- the output guard ----------------


@pytest.fixture
def egress(membership):
    return EgressGuard(membership, FakeLookup())


def test_an_answer_of_member_things_passes(egress):
    egress.result("get_task", {"id": 10, "title": "A", "project": "AA", "status_id": 100, "blocked_by_outside": 1})
    egress.result("create_plan", {"saved": False, "critical_path": {"working_days": 2, "tasks": ["r", 11]}})


@pytest.mark.parametrize(
    "answer",
    [
        {"id": 20, "title": "Planted"},  # a task of another project
        {"id": 40, "title": "Planted"},  # Home
        {"id": 10, "title": "A", "project": "ZU"},
        {"id": 10, "title": "A", "status_id": 200},
        {"id": 10, "title": "A", "secret": "x"},  # a field nobody classified
        {"tasks": [{"id": 10, "title": "A", "blocked_by": [20]}]},
    ],
)
def test_an_answer_that_names_something_outside_is_refused(egress, answer):
    with pytest.raises(ToolError) as refused:
        egress.result("get_task", answer)
    assert str(refused.value) == GENERIC


def test_a_refusal_that_names_something_outside_becomes_the_generic_text(egress):
    assert egress.error("get_task", "Task 20 is in the way", set()) == GENERIC
    assert egress.error("get_task", "See #40", set()) == GENERIC
    assert egress.error("get_task", "Project ZU is closed", set()) == GENERIC
    assert egress.error("get_task", "Task 11 is in the way", set()) == "Task 11 is in the way"
    # What the call named itself may be said back: "Task 20 not found" for `get_task id=20`.
    assert egress.error("get_task", "Task 20 not found", {20}) == "Task 20 not found"
    assert egress.error("get_plan", "Project ZU not found", {"ZU"}) == "Project ZU not found"


# ---------------- MemberView: what the input guard missed still stops here ----------------


def test_a_member_view_never_reads_outside_the_agent_s_projects(services):
    """The input guard checked every reference before; these are the checks behind it (defence in depth)."""
    from assistant_support import features_of

    from orylunex.assistant.access.view import MemberView
    from orylunex.tasks.models import Page, ProjectsIn, TaskSearch

    mine = services.projects.add("Mine", code="MI")
    other = services.projects.add("Other", code="OT")
    agent = services.actors.add_agent("lead-bot", {mine.id: "pm"}).actor
    outside = services.tasks.add("Outside", project_id=other.id)
    inside = services.tasks.add("Inside", project_id=mine.id, assignee_id=agent.id)
    attached = services.attachments.add(outside.id, "o.txt", b"o")
    view = MemberView(features_of(services), Membership.of(agent, [(mine.id, "pm", "MI")]))
    for project in (ProjectsIn(frozenset({other.id})), None, other.id):
        with pytest.raises(RuntimeError, match="agent's projects only"):
            view.find(TaskSearch(project=project), Page(limit=10))
    with pytest.raises(RuntimeError, match="agent's projects only"):
        view.plan(other.id)
    with pytest.raises(ToolError, match=f"^Task {outside.id} not found$"):
        view.task(outside.id)
    for task in (inside.id, outside.id):
        with pytest.raises(ToolError, match=f"^Attachment {attached.id} not found$"):
            view.attachment(task, attached.id)
    assert view.task(inside.id).title == "Inside"
