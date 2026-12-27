"""`set_team`: the PM of a project gives the whole list of its teammates."""

import pytest

from orylunex.assistant.errors import ToolError

ANN = {"name": "ann", "about": "Writes the API", "model": "sonnet", "specialty": "backend"}
BO = {"name": "bo", "about": "Reviews", "model": "haiku"}


def team_in_brief(call):
    return {a["name"]: a for a in call("get_brief", project="WK")["team"]}


def test_a_pm_forms_changes_and_dismisses_its_team(services, add, do):
    made = do("set_team", project="wk", team=[ANN, BO])
    assert (made["saved"], made["made"], "changed" in made) == (True, ["ann.wk", "bo.wk"], False)
    ann, bo = made["team"]
    assert ann == {
        "id": ann["id"],
        "name": "ann.wk",
        "specialty": "backend",
        "about": "Writes the API",
        "model": "sonnet",
    }
    seen = team_in_brief(do)["ann.wk"]
    assert (seen["role"], seen["about"], seen["model"]) == ("teammate", "Writes the API", "sonnet")

    task = add("Build", assignee_id=ann["id"])
    after = do("set_team", project="WK", team=[{"id": bo["id"], "about": "Reviews and tests", "model": "haiku"}])
    assert (after["changed"], after["dismissed"]) == (["bo.wk"], [{"name": "ann.wk", "tasks_to_you": 1}])
    assert [t["id"] for t in after["team"]] == [bo["id"]]
    assert services.tasks.get(task.id).assignee_id == do.agent.id
    [event] = [e for e in do("get_task", id=task.id)["history"] if "assignee" in e.get("changes", {})]
    assert event["by"]["id"] == do.agent.id


def test_a_dry_run_shows_the_team_and_saves_nothing(services, add, do):
    [ann] = do("set_team", project="WK", team=[ANN])["team"]
    task = add("Build", assignee_id=ann["id"])
    before = services.actors.list()
    trial = do("set_team", project="WK", team=[BO], dry_run=True)
    assert trial == {
        "saved": False,
        "team": [{"name": "bo.wk", "about": "Reviews", "model": "haiku"}],  # no id: it will be another one
        "made": ["bo.wk"],
        "dismissed": [{"name": "ann.wk", "tasks_to_you": 1}],
    }
    assert services.actors.list() == before
    assert services.tasks.get(task.id).assignee_id == ann["id"]


def test_only_the_pm_of_the_project_forms_its_team(services, work, connect):
    other = services.projects.add("Other", code="OT")
    call = connect(projects={work.id: "pm", other.id: "developer"})
    with pytest.raises(ToolError, match="You are a developer in project OT: set_team is not allowed there"):
        call("set_team", project="OT", team=[ANN])
    with pytest.raises(ToolError, match="There is no tool named set_team"):
        connect("developer", name="dev")("set_team", project="WK", team=[ANN])


def test_a_paused_project_keeps_its_team(services, work, do):
    services.projects.set_agents_paused(work.id, True)
    with pytest.raises(ToolError, match="paused"):
        do("set_team", project="WK", team=[ANN])


@pytest.mark.parametrize(
    "member",
    [
        {"about": "x", "model": "sonnet"},
        {"id": 1, "name": "ann", "about": "x", "model": "sonnet"},
        {"name": "ann", "about": "", "model": "sonnet"},
        {"name": "ann", "about": "x" * 501, "model": "sonnet"},
        {"name": "ann", "about": "x", "model": "opus"},
        {"name": "ann", "about": "x", "model": "sonnet", "role": "pm"},
    ],
)
def test_a_wrong_member_is_refused_and_nobody_is_made(services, do, member):
    before = services.actors.list()
    with pytest.raises(ToolError):
        do("set_team", project="WK", team=[BO, member])
    assert services.actors.list() == before


def test_an_agent_elsewhere_is_refused_as_one_that_never_was(services, do):
    other = services.projects.add("Other", code="OT")
    outside = services.actors.add_agent("outside", {other.id: "developer"}).actor
    said = []
    for actor_id in (outside.id, 9999):
        with pytest.raises(ToolError) as refused:
            do("set_team", project="WK", team=[{"id": actor_id, "about": "x", "model": "sonnet"}])
        said.append(str(refused.value).replace(str(actor_id), "N"))
    assert said[0] == said[1]


def test_a_teammate_can_be_assigned_and_asked_about_its_work(do):
    [ann] = do("set_team", project="WK", team=[ANN])["team"]
    made = do("create_tasks", project="WK", tasks=[{"title": "Build", "assignee_id": ann["id"]}])
    [task] = do("find_tasks", projects=["WK"])["tasks"]
    assert made and task["assignee"]["name"] == "ann.wk"
