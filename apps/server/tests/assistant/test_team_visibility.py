"""What the owner and the team see of each other:
the PM's reports, the specialty of a member, and the comments that mention an agent as `@7`."""

from datetime import timedelta

import pytest

from orylunex.assistant.errors import ToolError
from orylunex.reports.models import MAX_REPORTS_A_DAY

# ---------------- post_report ----------------


def test_the_pm_posts_a_report_the_owner_reads(services, work, do):
    assert do("post_report", project="WK", title="Week 1", body="Done: **3 tasks**") == {"posted": True}
    found, total = services.reports.list(work.id, 10)
    assert total == 1
    assert (found[0].title, found[0].body, found[0].author["name"]) == ("Week 1", "Done: **3 tasks**", "pm-bot")


def test_only_the_pm_of_the_project_posts_a_report(services, work, connect):
    other = services.projects.add("Other", code="OT")
    mixed = connect("pm", name="mixed-bot", projects={work.id: "developer", other.id: "pm"})
    with pytest.raises(
        ToolError, match=r"^Nothing was changed\. You are a developer in project WK: post_report is not allowed there$"
    ):
        mixed("post_report", project="WK", title="Week", body="Body")
    with pytest.raises(ToolError, match=r"^Nothing was changed. Project ZZ not found$"):
        mixed("post_report", project="ZZ", title="Week", body="Body")
    assert services.reports.list(work.id, 10)[1] == 0
    assert mixed("post_report", project="OT", title="Week", body="Body") == {"posted": True}


def test_the_twenty_first_report_of_a_day_is_refused(services, work, do, clock):
    for n in range(MAX_REPORTS_A_DAY):
        do("post_report", project="WK", title=f"Report {n}", body="Body")
    with pytest.raises(ToolError) as refused:
        do("post_report", project="WK", title="One more", body="Body")
    assert str(refused.value) == "Nothing was changed. WK has had 20 reports today: post again tomorrow."
    assert services.reports.list(work.id, 50)[1] == MAX_REPORTS_A_DAY
    clock.now += timedelta(days=1)
    assert do("post_report", project="WK", title="Tomorrow", body="Body") == {"posted": True}


def test_a_report_on_a_paused_project_is_refused(services, work, do):
    services.projects.set_agents_paused(work.id, True)
    with pytest.raises(ToolError) as refused:
        do("post_report", project="WK", title="Week", body="Body")
    assert (
        str(refused.value) == "Nothing was changed. A person paused the agents of WK: read only until they are resumed."
    )
    assert services.reports.list(work.id, 10)[1] == 0


def test_a_report_counts_as_one_change_of_the_day(services, connect):
    other = services.projects.add("Other", code="OT")
    pm = connect("pm", name="tight-bot", projects={other.id: "pm"}, max_changes=1)
    pm("post_report", project="OT", title="Week", body="Body")
    with pytest.raises(ToolError, match="may make 1 changes a day, and 0 more today"):
        pm("post_report", project="OT", title="Again", body="Body")


# ---------------- specialty ----------------


def test_a_specialty_shows_in_overview_brief_and_team_status_and_changes_no_permission(services, work, connect):
    other = services.projects.add("Other", code="OT")
    hidden = services.actors.add_agent("api-bot", {other.id: "developer"}, {other.id: "backend"}).actor
    pm = connect("pm", name="pm-bot")
    access = {work.id: "developer", other.id: "tester"}
    dev = connect(name="front-bot", projects=access, gateway=pm.gateway)
    services.actors.set_access(dev.agent.public_id, projects=access, specialties={work.id: "frontend"})

    team = {m["name"]: m for m in pm("overview")["team"]}
    # Only the specialties of the projects the reader shares with the member.
    assert team["front-bot"]["specialties"] == [{"project": "WK", "specialty": "frontend"}]
    assert "specialties" not in team["pm-bot"]
    assert hidden.name not in team

    brief = {m["name"]: m for m in pm("get_brief", project="WK")["team"]}
    assert brief["front-bot"]["specialty"] == "frontend"
    assert "specialty" not in brief["pm-bot"]

    members = {m["name"]: m for m in pm("team_status", project="WK")["members"]}
    assert members["front-bot"]["specialty"] == "frontend"

    # A developer with a specialty is still a developer: the Done gate still holds.
    task = services.tasks.add("Build", project_id=work.id)
    with pytest.raises(ToolError, match="Only the PM of WK may finish"):
        dev("update_tasks", tasks=[{"id": task.id, "version": task.version, "status": "done"}])


# ---------------- @7 mentions ----------------


@pytest.fixture
def pair(connect):
    pm = connect("pm", name="pm-bot")
    dev = connect("developer", name="dev-bot", gateway=pm.gateway)
    return pm, dev


def test_a_comment_that_mentions_an_agent_shows_in_its_work(services, add, pair, clock):
    pm, dev = pair
    task = add("Build", assignee_id=dev.agent.id)
    body = f"@{dev.agent.id} please look: " + "x" * 600
    assert pm("add_comment", id=task.id, body=body) == {"commented": True}
    clock.now += timedelta(minutes=1)
    mentioned = dev("my_work")["mentioned_you"]
    assert len(mentioned) == 1
    assert mentioned[0]["task"] == {"id": task.id, "title": "Build"}
    assert mentioned[0]["by"]["name"] == "pm-bot"
    assert mentioned[0]["comment"].startswith(f"@{dev.agent.id} please look: xxx")
    assert mentioned[0]["comment"].endswith(f"… ({len(body) - 500} more characters: `get_task`)")
    assert "at" in mentioned[0]
    # The author is not told of its own mention.
    assert "mentioned_you" not in pm("my_work")


def test_the_person_mentions_an_agent_from_the_web_too(services, add, pair):
    _, dev = pair
    task = add("Build")
    services.comments.add(task.id, f"cc @{dev.agent.id}")
    assert [m["comment"] for m in dev("my_work")["mentioned_you"]] == [f"cc @{dev.agent.id}"]


def test_a_mention_of_an_id_that_is_no_member_agent_stays_text(services, work, add, pair, db):
    pm, dev = pair
    other = services.projects.add("Other", code="OT")
    outsider = services.actors.add_agent("out-bot", {other.id: "developer"}).actor
    task = add("Build")
    person = services.actors.list()[0]
    plain = pm("add_comment", id=task.id, body="nothing")
    for named in (outsider.id, person.id, 999_999, f"{dev.agent.id}-x", f"me@{dev.agent.id}"):
        assert pm("add_comment", id=task.id, body=f"see @{named}") == plain
    assert db.query("SELECT COUNT(*) FROM actor_mentions")[0][0] == 0
    assert "mentioned_you" not in dev("my_work")


def test_a_mention_inside_code_calls_no_agent(services, add, pair, db):
    """As the web UI, which shows `@7` in code as code: a pasted log or snippet calls nobody."""
    _, dev = pair
    task = add("Build")
    services.comments.add(task.id, f"Run `ping @{dev.agent.id}` then:\n\n```\nlog @{dev.agent.id}\n```")
    assert db.query("SELECT COUNT(*) FROM actor_mentions")[0][0] == 0
    assert "mentioned_you" not in dev("my_work")


def test_twenty_agents_at_most_are_called_by_a_comment_and_other_ids_take_no_place(services, work, add, pair, db):
    pm, dev = pair
    task = add("Build")
    others = [services.actors.add_agent(f"bot-{n}", {work.id: "tester"}).actor.id for n in range(20)]
    unknown = " ".join(f"@{900_000 + n}" for n in range(25))
    pm("add_comment", id=task.id, body=f"{unknown} @{dev.agent.id} " + " ".join(f"@{i}" for i in others))
    called = {r[0] for r in db.query("SELECT actor_id FROM actor_mentions")}
    assert called == {dev.agent.id, *others[:19]}


def test_mentions_are_kept_in_view_for_seven_days_and_twenty_at_most(services, add, pair, clock):
    pm, dev = pair
    task = add("Build")
    pm("add_comment", id=task.id, body=f"old @{dev.agent.id}")
    clock.now += timedelta(days=7, seconds=1)
    assert "mentioned_you" not in dev("my_work")
    for n in range(22):
        pm("add_comment", id=task.id, body=f"{n} @{dev.agent.id}")
    work = dev("my_work")
    assert [m["comment"] for m in work["mentioned_you"]][:2] == [f"21 @{dev.agent.id}", f"20 @{dev.agent.id}"]
    assert (len(work["mentioned_you"]), work["mentioned_you_left_out"]) == (20, 2)


def test_a_mention_on_a_task_in_the_trash_is_left_out(services, add, pair):
    pm, dev = pair
    task = add("Build")
    pm("add_comment", id=task.id, body=f"@{dev.agent.id}")
    services.tasks.delete(task.id)
    assert "mentioned_you" not in dev("my_work")
