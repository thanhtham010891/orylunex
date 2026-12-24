"""The ready-made requests an assistant offers in its menu."""

from pathlib import Path

import pytest
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from orylunex.assistant import prompts
from orylunex.assistant.prompts import MAX_ARGUMENT_LENGTH, PROMPTS

SNAPSHOTS = Path(__file__).parents[1] / "snapshots"


@pytest.fixture
def offered(over_mcp):
    async def talk(client):
        return (await client.list_prompts()).prompts

    return lambda call: over_mcp(call, talk)


@pytest.fixture
def asked(over_mcp):
    def ask(call, name, arguments=None):
        async def talk(client):
            try:
                return await client.get_prompt(name, arguments)
            except MCPError as exc:  # raised here, outside the task group of the client
                return exc

        answer = over_mcp(call, talk)
        if isinstance(answer, MCPError):
            raise answer
        return answer.messages[0].content.text

    return ask


@pytest.fixture
def reading(ask):
    return ask


@pytest.fixture
def writing(do):
    return do


def tools_of(call):
    return {tool.name for tool in call.gateway.session(call.credentials).tools()}


def test_each_role_is_offered_its_work_cycle(reading, writing, agent, connect, offered, asked):
    """One work cycle per role, offered when the agent holds that role in a project; `work_cycle` to every
    agent with a role that writes."""
    assert [p.name for p in offered(reading)] == ["whats_blocking", "review_week"]
    assert [p.name for p in offered(agent)] == ["work_cycle", "developer_cycle", "whats_blocking", "review_week"]
    tester = connect("tester", name="test-bot")
    assert [p.name for p in offered(tester)] == ["work_cycle", "tester_cycle", "whats_blocking", "review_week"]
    prompts = offered(writing)
    assert [(p.name, p.title) for p in prompts] == [
        ("work_cycle", "Work cycle"),
        ("pm_cycle", "PM work cycle"),
        ("plan_project", "Plan a project"),
        ("whats_blocking", "What is blocking us?"),
        ("review_week", "Review my week"),
    ]
    assert [(a.name, a.required) for a in prompts[2].arguments] == [("goal", True)]
    assert [(a.name, a.required) for a in prompts[3].arguments] == [("project", False)]
    with pytest.raises(MCPError, match="no request named plan_project"):
        asked(reading, "plan_project", {"goal": "A website"})
    with pytest.raises(MCPError, match="no request named pm_cycle"):
        asked(agent, "pm_cycle")


def test_a_request_names_only_tools_the_connection_has(reading, writing, agent, connect):
    """A request that sends the assistant to a missing tool would fail in the middle of the work."""
    tester = connect("tester", name="test-bot")
    by_role = {"pm": writing, "developer": agent, "tester": tester, None: reading}
    for prompt in PROMPTS:
        arguments = {a.name: "WEB" for a in prompt.arguments}
        text = prompt.message(arguments)
        tools = tools_of(by_role[prompt.role])
        named = {name for name in tools_of(writing) | tools if f"`{name}`" in text}
        assert named, prompt.name
        assert named <= tools, prompt.name


def test_the_arguments_go_into_the_message(writing, asked):
    goal = "Launch the new website, live on March 1"
    assert goal in asked(writing, "plan_project", {"goal": f"  {goal} "})
    assert "Only an answer by a person" in asked(writing, "plan_project", {"goal": goal})
    assert "the project APP" in asked(writing, "whats_blocking", {"project": "app"})
    every = asked(writing, "whats_blocking")
    assert ("our work" in every, "change nothing" in every) == (True, True)
    assert "next 7 days" in asked(writing, "review_week", {})


def test_the_pm_cycle_holds_the_approval_step(writing, asked):
    """Approval goes through a question to the people, with the dry run attached; no answer is no."""
    cycle = asked(writing, "pm_cycle")
    for step in ("`dry_run`", "`attach_text`", "`Plan approval`", "`hash`", "`ask_human`", "No answer is no"):
        assert step in cycle, step
    assert "`pass_to_owner: true`" in cycle


@pytest.mark.parametrize(
    ("name", "arguments", "wrong"),
    [
        ("plan_project", {}, "needs goal"),
        ("plan_project", {"goal": "   "}, "needs goal"),
        ("plan_project", {"goal": "x" * (MAX_ARGUMENT_LENGTH + 1)}, "longer than"),
        ("review_week", {"week": "next"}, "does not take: week"),
    ],
)
def test_wrong_arguments_are_refused(writing, asked, name, arguments, wrong):
    with pytest.raises(MCPError, match=wrong) as refused:
        asked(writing, name, arguments)
    assert refused.value.code == INVALID_PARAMS


@pytest.mark.parametrize("role", ["pm", "developer", "tester"])
def test_each_work_cycle_is_the_text_people_copied(role):
    """A scheduled client often sends the text itself, copied: a change of it must show in review, to the byte."""
    cycle = getattr(prompts, f"{role}_cycle")
    assert cycle({}) + "\n" == (SNAPSHOTS / f"{role}_cycle.txt").read_text()
