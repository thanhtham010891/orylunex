"""What every call goes through: strict input, the checks of the file and the settings, and errors."""

import logging
import sqlite3
from dataclasses import replace

import pytest
from assistant_support import features_of

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.membership import Membership
from orylunex.assistant.inputs import LinkTasksInput, ShiftFollowersInput, TrashTasksInput, UpdateTasksInput
from orylunex.assistant.ledger import ChangeLedger
from orylunex.assistant.toolbox import RolledBack, Tool, Toolbox, ToolError, about
from orylunex.core.errors import InvalidError
from orylunex.core.http import StrictBody


@pytest.fixture
def reading(ask):
    return ask


@pytest.mark.parametrize(
    ("arguments", "wrong"),
    [
        ({"id": "1"}, "id: "),
        ({"id": 1, "extra": True}, "extra: "),
        ({}, "id: "),
        ({"id": 0}, "id: "),
        ({"id": True}, "id: "),
    ],
)
def test_input_is_strict(reading, arguments, wrong):
    with pytest.raises(ToolError, match=wrong):
        reading("get_task", **arguments)


def test_an_unknown_tool_and_an_unknown_task(reading):
    with pytest.raises(ToolError, match="no tool named delete_everything"):
        reading("delete_everything")
    with pytest.raises(ToolError, match=r"^Task 5 not found$"):
        reading("get_task", id=5)


def test_settings_changed_by_the_web_server_are_seen(db, reading):
    assert reading("overview")["timezone"] == "UTC"
    with db.transaction() as conn:  # another process writes the file directly
        conn.execute("UPDATE org_settings SET timezone = 'Asia/Tokyo'")
    assert reading("overview")["timezone"] == "Asia/Tokyo"


def test_a_file_upgraded_meanwhile_is_refused(db, reading):
    with db.transaction() as conn:
        conn.execute("PRAGMA user_version = 999")
    with pytest.raises(ToolError, match=r"^Orylunex was upgraded: try again\.$"):
        reading("overview")


class Nothing(StrictBody):
    pass


class Trial(StrictBody):
    dry_run: bool = False
    refuse: bool = False
    items: int = 1


@pytest.fixture
def box(db, services, work):
    """A Toolbox of the given tools, for a project manager of WK."""

    pm = []  # a project has one PM: every toolbox of a test is that agent's

    def make(tools, max_changes=200):
        if not pm:
            pm.append(services.actors.add_agent("box-bot", {work.id: "pm"}))
        made = pm[0]
        access = Access(features_of(services))

        def noting(run):
            """As every write of a tool does: it says which project it changes."""

            def noted(data):
                access.writes.effects.said(work.id)
                return run(data)

            return noted

        return Toolbox(
            db,
            lambda: None,
            [replace(t, run=noting(t.run)) if t.writes else t for t in tools],
            access=access,
            membership_now=lambda: Membership.of(
                services.actors.get(made.actor.id), services.actors.memberships(made.actor.id)
            ),
            ledger=ChangeLedger(db, max_changes, services.settings.today),
            gate=None,
        )

    return make


@pytest.fixture
def failing(box):
    def make(exc):
        def run(_data):
            raise exc

        return box([Tool("fail", "", Nothing, run)])

    return make


def test_an_unexpected_error_says_nothing_of_the_content(failing, caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(ToolError) as refused:
        failing(RuntimeError("/Users/me/secret.db: My private title")).call("fail", {})
    assert "went wrong" in str(refused.value)
    for text in (str(refused.value), caplog.text):
        assert "secret" not in text
        assert "private" not in text
    assert "RuntimeError" in caplog.text


def test_a_busy_database_asks_to_try_again(failing):
    with pytest.raises(ToolError, match="busy"):
        failing(sqlite3.OperationalError("database is locked")).call("fail", {})


@pytest.fixture
def writing(box):
    return lambda run: box([Tool("write", "", Nothing, run, writes=True, changes=lambda _d: 1)])


def test_a_refused_write_is_undone_and_names_the_item(services, add, writing):
    task = add("Kept")

    def run(_data):
        services.tasks.add("First")
        with about("item 2"):
            raise InvalidError(f"Task {task.id} is not ready")

    with pytest.raises(ToolError, match=rf"^Nothing was changed\. item 2: Task {task.id} is not ready$"):
        writing(run).call("write", {})
    assert services.task_queries.count() == 1


def test_a_refusal_that_names_something_outside_says_nothing_of_it(services, writing):
    hidden = services.tasks.add("Hidden")  # Home

    def run(_data):
        raise InvalidError(f"Task {hidden.id} blocks it, in project P1")

    with pytest.raises(ToolError, match=r"^Something went wrong in Orylunex, and nothing was changed\.$"):
        writing(run).call("write", {})


def test_a_value_error_that_is_no_rule_is_a_bug_and_says_nothing_of_itself(services, writing, caplog):
    """Only a rule's refusal (InvalidError) is told to the agent; a ValueError of a library or a bug is logged."""

    def run(_data):
        services.tasks.add("First")
        int("not a number")

    with pytest.raises(ToolError, match=r"^Something went wrong in Orylunex, and nothing was changed\.$"):
        writing(run).call("write", {})
    assert services.task_queries.count() == 0
    assert "tool write failed: ValueError" in caplog.text


def test_a_business_refusal_outside_an_item_is_undone_too(services, writing):
    def run(_data):
        services.tasks.add("First")
        raise InvalidError("Too much")

    with pytest.raises(ToolError, match=r"^Nothing was changed\. Too much$"):
        writing(run).call("write", {})
    assert services.task_queries.count() == 0


def test_a_trial_is_undone_and_answers(services, writing):
    seen = []

    def run(_data):
        services.tasks.add("First")
        seen.append(services.task_queries.count())
        raise RolledBack({})

    assert writing(run).call("write", {}) == "{}"
    assert (seen, services.task_queries.count()) == ([1], 0)


def test_an_answer_with_a_field_nobody_classified_is_refused(services, writing):
    with pytest.raises(ToolError, match=r"^Something went wrong in Orylunex, and nothing was changed\.$"):
        writing(lambda _data: {"secret": 1}).call("write", {})


def test_a_version_conflict_says_the_version_of_now(services, add, writing):
    task = add("T")
    services.tasks.update(task.id, title="Changed")

    def run(_data):
        with about(f"task {task.id}"):
            services.tasks.update(task.id, expected_version=1, title="Mine")

    with pytest.raises(ToolError, match=r"Its version is now 2: read it again"):
        writing(run).call("write", {})


def test_many_wrong_fields_are_cut(reading):
    with pytest.raises(ToolError, match="and 2 more"):
        reading("overview", **{f"f{i}": 1 for i in range(12)})


def test_a_database_error_that_is_not_a_lock_is_unexpected(failing):
    with pytest.raises(ToolError, match="went wrong"):
        failing(sqlite3.OperationalError("disk I/O error")).call("fail", {})


LIMIT_TEXT = (
    r"^Nothing was changed\. The agents of WK may make {max} changes a day, and {left} more today: this call has {n}\."
    r" They may go on tomorrow\.$"
)


def test_the_agents_of_a_project_make_a_limited_number_of_changes_a_day(services, box):
    """Dry runs and refused calls do not count; the PM can still dry-run at its limit."""

    def run(data: Trial):
        services.tasks.add("T")
        if data.dry_run:
            raise RolledBack({})
        if data.refuse:
            raise InvalidError("No")
        return {}

    changing = box([Tool("change", "", Trial, run, writes=True, changes=lambda _d: 1)], max_changes=2)
    changing.call("change", {"dry_run": True})
    with pytest.raises(ToolError, match="No"):
        changing.call("change", {"refuse": True})
    changing.call("change", {})
    changing.call("change", {})
    with pytest.raises(ToolError, match=LIMIT_TEXT.format(max=2, left=0, n=1)):
        changing.call("change", {})
    assert services.task_queries.count() == 2
    changing.call("change", {"dry_run": True})


def test_the_limit_counts_the_items_changed_not_the_calls(services, box):
    """One call of 50 tasks uses 50 of the day's changes: a few big calls cannot overwrite a whole database."""

    def run(data: Trial):
        for _ in range(data.items):
            services.tasks.add("T")
        return {}

    tool = Tool("change", "", Trial, run, writes=True, destructive=True, changes=lambda data: data.items)
    changing = box([tool], max_changes=5)
    changing.call("change", {"items": 3})
    with pytest.raises(ToolError, match=LIMIT_TEXT.format(max=5, left=2, n=3)):
        changing.call("change", {"items": 3})
    changing.call("change", {"items": 2})
    assert services.task_queries.count() == 5


def test_the_count_starts_again_on_the_next_org_day(services, box, clock):
    """In the org's time zone: 9:00 UTC on Dec 10 is 16:00 in Ho Chi Minh City; 17:00 UTC is already Dec 11 there."""
    services.settings.update(timezone="Asia/Ho_Chi_Minh")
    changing = box(
        [Tool("change", "", Nothing, lambda _d: services.tasks.add("T") and {}, writes=True, changes=lambda _d: 1)],
        max_changes=1,
    )
    changing.call("change", {})
    clock.now = clock.now.replace(hour=16, minute=59)  # 23:59 there
    with pytest.raises(ToolError, match=LIMIT_TEXT.format(max=1, left=0, n=1)):
        changing.call("change", {})
    clock.now = clock.now.replace(hour=17, minute=0)  # midnight there
    changing.call("change", {})


def test_the_agents_of_a_project_share_one_count(services, add, connect):
    """Neither a new token nor another agent starts a new one."""
    tasks = [add(f"T{i}") for i in range(4)]
    first = connect("pm", max_changes=2)
    first("update_tasks", tasks=[{"id": tasks[0].id, "version": 1, "title": "x"}])
    first("update_tasks", tasks=[{"id": tasks[1].id, "version": 1, "title": "x"}])
    with pytest.raises(ToolError, match="and 0 more today"):
        first("update_tasks", tasks=[{"id": tasks[2].id, "version": 1, "title": "x"}])
    token = services.actors.new_token(first.agent.public_id)
    again = connect(gateway=first.gateway, token=token)
    other = connect("developer", name="other", gateway=first.gateway)
    for call, task in ((again, tasks[2]), (other, tasks[3])):
        with pytest.raises(ToolError, match="and 0 more today"):
            call("update_tasks", tasks=[{"id": task.id, "version": 1, "title": "x"}])


def test_two_processes_in_a_row_share_one_count(add, connect, gateway_of):
    """The count is in the database. Over stdio a scheduled agent starts a process each cycle: the second
    process (another gateway) goes on from the first's count."""
    tasks = [add(f"T{i}") for i in range(3)]
    first = connect("pm", max_changes=2)
    first("update_tasks", tasks=[{"id": tasks[0].id, "version": 1, "title": "x"}])
    first.gateway.close()
    process = gateway_of(max_changes=2)
    process.last_agent = first.agent.id
    second = connect(gateway=process, token=first.token)
    second("update_tasks", tasks=[{"id": tasks[1].id, "version": 1, "title": "x"}])
    with pytest.raises(ToolError, match="and 0 more today"):
        second("update_tasks", tasks=[{"id": tasks[2].id, "version": 1, "title": "x"}])


def test_each_project_has_its_own_count(services, work, add, connect):
    """A call that changes two counts in each what it changes there."""
    other = services.projects.add("Frontend", code="FE")
    back, front, more = add("Back"), services.tasks.add("Front", project_id=other.id), add("More")
    agent = connect(projects={work.id: "pm", other.id: "pm"}, max_changes=2)
    agent("update_tasks", tasks=[{"id": back.id, "version": 1, "title": "x"}])
    agent("update_tasks", tasks=[{"id": task.id, "version": 1, "title": "x"} for task in (front, more)])
    with pytest.raises(ToolError, match="agents of WK may make 2 changes a day, and 0 more today"):
        agent("trash_tasks", tasks=[{"id": more.id, "version": 2}])
    agent("update_tasks", tasks=[{"id": front.id, "version": 2, "title": "y"}])
    with pytest.raises(ToolError, match="agents of FE may make 2 changes a day, and 0 more today"):
        agent("trash_tasks", tasks=[{"id": front.id, "version": 3}])


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("create_tasks", lambda task: {"project": "WK", "tasks": [{"title": "New"}]}),
        ("add_comment", lambda task: {"id": task.id, "body": "Done"}),
        ("ask_human", lambda task: {"id": task.id, "question": "Which?"}),
        ("attach_text", lambda task: {"id": task.id, "filename": "log.txt", "content": "ok"}),
        ("claim_task", lambda task: {"id": task.id, "version": task.version}),
    ],
)
def test_every_write_counts(add, connect, tool, arguments):
    """Not only the tools that overwrite or remove: creating, commenting, asking and attaching count too."""
    task, other = add("T"), add("Other")
    agent = connect("pm", max_changes=1)
    agent(tool, **arguments(task))
    with pytest.raises(ToolError, match=LIMIT_TEXT.format(max=1, left=0, n=1)):
        agent("add_comment", id=other.id, body="One more")


def test_answering_a_question_counts(services, add, connect):
    task = add("T")
    pm = connect("pm", name="pm-bot", max_changes=2)
    dev = connect("developer", name="dev-bot", gateway=pm.gateway)
    dev("ask_human", id=task.id, question="Which?")
    question = services.questions.waiting_of_task(task.id)[0]
    pm("answer_question", question_id=question.id, answer="This one")
    with pytest.raises(ToolError, match=LIMIT_TEXT.format(max=2, left=0, n=1)):
        pm("add_comment", id=task.id, body="One more")


@pytest.mark.parametrize("change", ["disabled", "new token"])
def test_a_request_authenticated_before_the_agent_was_stopped_does_nothing(services, add, connect, change):
    """The session was made (HTTP: the middleware authenticated it) before the person disabled the agent or gave
    it a new token; the call runs after. It neither writes nor reads: the agent is checked again inside the call."""
    add("Seen")
    call = connect("developer")
    session = call.gateway.session(call.credentials)
    if change == "disabled":
        services.actors.set_disabled(call.agent.public_id, True)
    else:
        services.actors.new_token(call.agent.public_id)
    with pytest.raises(ToolError, match=r"^Nothing was changed\. This agent may no longer work in Orylunex: ask a"):
        session.call("create_tasks", {"project": "WK", "tasks": [{"title": "Too late"}]})
    with pytest.raises(ToolError, match=r"^This agent may no longer work in Orylunex: ask a person\.$"):
        session.call("find_tasks", {})
    assert [t.title for t in services.task_queries.query()] == ["Seen"]


def test_each_writing_tool_counts_what_it_changes(do):
    """Every tool that writes says how many items a call changes."""
    tools = {t.name: t for t in do.gateway.session(do.credentials).tools() if t.writes}
    assert all(t.changes is not None for t in tools.values())
    two = [{"id": 1, "version": 1}, {"id": 2, "version": 1}]
    inputs = {
        "update_tasks": UpdateTasksInput.model_validate({"tasks": [{**t, "title": "x"} for t in two]}),
        "link_tasks": LinkTasksInput.model_validate(
            {"add": [{"task": 1, "blocked_by": 2}], "remove": [{"task": 2, "blocked_by": 3}]}
        ),
        "shift_followers": ShiftFollowersInput.model_validate(
            {"task": 1, "old_date": "2026-01-01", "new_date": "2026-01-02", "tasks": two, "plan": "p"}
        ),
        "trash_tasks": TrashTasksInput.model_validate({"tasks": two}),
    }
    assert {name: tools[name].changes(data) for name, data in inputs.items()} == dict.fromkeys(inputs, 2)


def test_a_tool_that_writes_must_say_what_it_changes(box):
    with pytest.raises(ValueError, match="how many changes a call makes: add"):
        box([Tool("add", "", Nothing, lambda _d: {}, writes=True)], max_changes=1)
