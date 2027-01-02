"""An agent in a team: its name, the tasks it takes, its comments."""

import os
import sys

import pytest

from orylunex.assistant.toolbox import ToolError
from orylunex.cli import main
from orylunex.core.db import Database
from orylunex.services import build_services

ME = 1
ANY_TOKEN = "oryl_x"  # where the token is not what is tested


def test_overview_shows_the_team_and_who_you_are(do):
    seen = do("overview")
    assert seen["you"] == {"id": do.agent.id, "name": "pm-bot", "kind": "agent"}
    assert [a["name"] for a in seen["team"]] == ["Me", "pm-bot"]
    assert all("role" not in a for a in seen["team"])


def test_the_team_holds_the_person_and_the_agents_of_the_agent_s_projects(services, work, do, join, connect):
    other = services.projects.add("Secret")
    join(do, "neighbour")
    connect(projects=[other.id], name="stranger")
    assert [a["name"] for a in do("overview")["team"]] == ["Me", "neighbour", "pm-bot"]


def test_claiming_takes_an_open_task_and_starts_it(services, add, do):
    task = add("Build")
    answer = do("claim_task", id=task.id, version=task.version)
    assert answer["task"]["assignee"] == {"id": do.agent.id, "name": "pm-bot"}
    assert answer["task"]["status"] == "in_progress"
    [event, _created], _ = services.task_queries.history(task.stored_id)
    assert event.actor == {"id": do.agent.id, "name": "pm-bot", "kind": "agent"}
    assert event.via == "assistant"


def test_a_task_of_someone_else_is_not_taken(add, do):
    task = add("Build", assignee_id=ME)
    with pytest.raises(ToolError, match=r"Nothing was changed\. Task \d+ is assigned to Me"):
        do("claim_task", id=task.id, version=task.version)


def test_claiming_a_task_changed_since_it_was_read_is_refused(services, add, do):
    task = add("Build")
    services.tasks.update(task.stored_id, title="Build it")
    with pytest.raises(ToolError, match="changed"):
        do("claim_task", id=task.id, version=task.version)
    assert services.tasks.get(task.stored_id).assignee_id is None


def test_claiming_its_own_task_in_progress_keeps_it(services, add, do):
    task = add("Build", assignee_id=do.agent.id)
    done = services.tasks.update(task.stored_id, status="done")
    answer = do("claim_task", id=task.id, version=done.version)
    assert answer["task"]["status"] == "done"  # only an open task is started


def test_find_tasks_by_assignee(services, add, do):
    mine = add("Mine", assignee_id=do.agent.id)
    add("The person's", assignee_id=ME)
    nobodys = add("Nobody's")
    services.tasks.add("Mine elsewhere", assignee_id=do.agent.id)  # Home: outside
    assert [t["id"] for t in do("find_tasks", assignee="me")["tasks"]] == [mine.id]
    assert [t["id"] for t in do("find_tasks", assignee="none")["tasks"]] == [nobodys.id]
    assert do("find_tasks", assignee=ME)["total"] == 1
    assert do("find_tasks", assignee=999)["total"] == 0  # a filter, never a reference


def test_update_and_create_assign_tasks(services, work, do, connect):
    other = services.projects.add("Secret")
    stranger = connect(projects=[other.id], name="stranger")
    made = do("create_tasks", project="WK", tasks=[{"title": "T", "assignee_id": do.agent.id}])["tasks"][0]
    assert services.tasks.get(made["id"]).assignee_id == do.agent.id
    with pytest.raises(ToolError, match="assigns tasks to agents only"):
        do("update_tasks", tasks=[{"id": made["id"], "version": made["version"], "assignee_id": None}])
    alone = do("create_tasks", project="WK", tasks=[{"title": "Nobody named"}])["tasks"][0]
    assert services.tasks.get(alone["id"]).assignee_id == do.agent.id
    for nobody in (77, stranger.agent.id):  # an agent of other projects is not there for this one
        with pytest.raises(ToolError, match=f"Actor {nobody} not found"):
            do("update_tasks", tasks=[{"id": made["id"], "version": 1, "assignee_id": nobody}])


def test_comments_are_read_whole_and_apart_from_the_history(services, add, do):
    task = add("Build")
    services.comments.add(task.stored_id, "From the person")
    assert do("add_comment", id=task.id, body="x" * 2500) == {"commented": True}
    seen = do("get_task", id=task.id)
    assert [c.get("by") for c in seen["comments"]] == [
        {"id": do.agent.id, "name": "pm-bot"},
        {"id": 1, "name": "Me", "kind": "person"},
    ]
    assert seen["comments"][0]["body"] == "x" * 2000 + "…"
    assert [e["type"] for e in seen["history"]] == ["created"]
    assert services.tasks.get(task.stored_id).version == 1


def test_a_note_for_its_own_next_session_is_marked(services, add, do):
    task = add("Build")
    do("add_comment", id=task.id, body="Waits for an answer", note=True)
    assert services.task_queries.history(task.stored_id)[0][0].changes == {"body": "Waits for an answer", "note": True}
    assert do("get_task", id=task.id)["comments"][0]["body"] == "Waits for an answer"


def test_a_long_comment_of_a_person_is_read_whole_and_the_next_ones_come_in_pages(services, add, do):
    task = add("Build")
    for letter in "abc":
        services.comments.add(task.stored_id, letter * 30_000)
    first = do("get_task", id=task.id)
    assert [c["body"] for c in first["comments"]] == ["c" * 30_000]
    assert (first["comments_left_out"], first["comments_next_offset"]) == (2, 1)
    second = do("get_task", id=task.id, comments_offset=1)
    assert [c["body"][0] for c in second["comments"]] == ["b"]
    services.comments.add(task.stored_id, "d" * 50_000)  # more than one answer holds: alone, and whole
    assert do("get_task", id=task.id)["comments"][0]["body"] == "d" * 50_000


def test_an_agent_writes_shorter_comments_than_a_person(add, do):
    task = add("Build")
    with pytest.raises(ToolError):
        do("add_comment", id=task.id, body="x" * 10_001)


def test_a_comment_needs_an_active_task(services, add, do):
    task = add("Build")
    services.tasks.delete(task.stored_id)
    with pytest.raises(ToolError, match=f"Task {task.id} not found"):
        do("add_comment", id=task.id, body="late")


def test_the_history_says_which_agent_made_a_change(add, do):
    task = add("Build")
    do("update_tasks", tasks=[{"id": task.id, "version": 1, "title": "Build it"}])
    assert do("get_task", id=task.id)["history"][0]["by"] == {"id": do.agent.id, "name": "pm-bot"}


def test_many_comments_never_hide_the_last_changes(services, add, do):
    task = add("Build")
    services.tasks.update(task.stored_id, title="Build it")
    for i in range(12):
        do("add_comment", id=task.id, body=f"note {i}")
    seen = do("get_task", id=task.id)
    assert [e["type"] for e in seen["history"]] == ["updated", "created"]
    assert "history_left_out" not in seen
    assert (len(seen["comments"]), seen["comments_left_out"]) == (5, 7)


# ---------------- the command ----------------


@pytest.fixture
def org(tmp_path):
    path = tmp_path / "org.db"
    Database(path).close()
    return path


def add_agent(path, name="dev-bot", projects=None):
    """An agent added by the person (`orylunex actor add`), the PM of a project P: its id and its token."""
    db = Database(path)
    try:
        base = build_services(db, path.parent / "files")
        if projects is None:
            projects = {base.projects.add(f"P {name}").id: "pm"}
        added = base.actors.add_agent(name, projects)
    finally:
        db.close()
    return added.actor.public_id, added.token


def mcp(path, monkeypatch, *options, token=None):
    """`orylunex mcp` with ORYLUNEX_TOKEN set to `token` (unset if None), for an assistant that closes at once."""
    if token is None:
        monkeypatch.delenv("ORYLUNEX_TOKEN", raising=False)
    else:
        monkeypatch.setenv("ORYLUNEX_TOKEN", token)
    with open(os.devnull) as nothing:
        monkeypatch.setattr(sys, "stdin", nothing)
        return main(["--db", str(path), "mcp", *options])


def test_the_command_connects_an_agent_with_its_id_and_its_token(org, monkeypatch):
    public_id, token = add_agent(org)
    assert mcp(org, monkeypatch, "--as", public_id, token=token) == 0


@pytest.mark.parametrize("which", ["no token", "wrong token", "another's token", "unknown id", "a name", "disabled"])
def test_the_command_refuses_a_connection_without_the_agent_s_token(org, monkeypatch, capsys, which):
    public_id, token = add_agent(org)
    _, other = add_agent(org, "qa-bot")
    if which == "disabled":
        db = Database(org)
        build_services(db, org.parent / "files").actors.set_disabled(public_id, True)
        db.close()
    who, given = {
        "no token": (public_id, None),
        "wrong token": (public_id, token + "x"),
        "another's token": (public_id, other),
        "unknown id": ("act_00000000", token),
        "a name": ("dev-bot", token),
        "disabled": (public_id, token),
    }[which]
    assert mcp(org, monkeypatch, "--as", who, token=given) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: ")
    if given is None:
        assert f"set ORYLUNEX_TOKEN to the token of agent {who}" in err
    else:
        assert "Error: Unknown agent id or wrong token" in err


def test_an_id_is_needed(org, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exit_info:
        mcp(org, monkeypatch, token=ANY_TOKEN)
    assert exit_info.value.code == 2
    assert "--as" in capsys.readouterr().err


@pytest.mark.parametrize("gone", ["--write", "--role", "--project"])
def test_what_an_agent_may_do_is_not_the_command_s_to_say(org, monkeypatch, capsys, gone):
    public_id, token = add_agent(org)
    options = [gone] if gone == "--write" else [gone, "1" if gone == "--project" else "pm"]
    with pytest.raises(SystemExit):
        mcp(org, monkeypatch, "--as", public_id, *options, token=token)
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--max-changes", "0"], "--max-changes is 1 to 5000"),
        (["--max-changes", "5001"], "--max-changes is 1 to 5000"),
    ],
)
def test_wrong_limits_are_refused(org, monkeypatch, capsys, options, message):
    with pytest.raises(SystemExit):
        mcp(org, monkeypatch, "--as", "act_00000000", *options, token=ANY_TOKEN)
    assert message in capsys.readouterr().err


def test_the_files_of_an_agent_count_toward_the_limit_of_all_files(org, monkeypatch):
    """ORYLUNEX_MAX_FILES_MB holds for what an agent attaches as for the web UI."""
    import orylunex.agents

    seen = []
    real = orylunex.agents.build_services

    def recording(*args, **kwargs):
        seen.append(kwargs.get("max_files_bytes"))
        return real(*args, **kwargs)

    monkeypatch.setenv("ORYLUNEX_MAX_FILES_MB", "3")
    monkeypatch.setattr(orylunex.agents, "build_services", recording)
    public_id, token = add_agent(org)
    assert mcp(org, monkeypatch, "--as", public_id, token=token) == 0
    assert seen == [3 * 1024 * 1024]


@pytest.mark.parametrize("change", ["disable", "new token", "no project", "project deleted"])
def test_an_open_connection_follows_the_agent_s_access_at_each_call(org, monkeypatch, change):
    """Over stdio, each request authenticates again and reads the memberships again: a change by the person holds
    at the next call, without a restart."""
    from orylunex.assistant import server

    db = Database(org)
    project = build_services(db, org.parent / "files").projects.add("P", code="PP")
    db.close()
    public_id, token = add_agent(org, projects={project.id: "pm"})
    seen = []

    def change_it():
        db = Database(org)
        try:
            base = build_services(db, org.parent / "files")
            if change == "disable":
                base.actors.set_disabled(public_id, True)
            elif change == "new token":
                base.actors.new_token(public_id)
            elif change == "no project":
                base.actors.set_access(public_id, projects={})
            else:
                base.projects.delete(project.id)
        finally:
            db.close()

    def serve_stdio(gateway, credentials, first):
        """The connection, open: a call, the person's change meanwhile, then other calls."""
        seen.append(sorted(t.name for t in first.tools()))
        seen.append(first.call("create_tasks", {"project": "PP", "tasks": [{"title": "T"}]}))
        change_it()
        try:
            later = server.later_session(gateway, credentials)
        except ToolError as refused:
            seen.append(str(refused))
            return
        seen.append(sorted(t.name for t in later.tools()))
        with pytest.raises(ToolError) as refused:
            later.call("create_tasks", {"project": "PP", "tasks": [{"title": "U"}]})
        seen.append(str(refused.value))

    monkeypatch.setattr(server, "serve_stdio", serve_stdio)
    assert mcp(org, monkeypatch, "--as", public_id, token=token) == 0
    assert "create_tasks" in seen[0]
    if change in ("disable", "new token"):
        assert seen[2] == "Something went wrong in Orylunex, and nothing was changed."
    else:
        assert "create_tasks" not in seen[2]  # in no project: reading tools only
        assert seen[3] == "There is no tool named create_tasks"


def test_an_agent_in_no_project_connects_and_sees_nothing(org, monkeypatch):
    from orylunex.assistant import server

    public_id, token = add_agent(org, projects={})
    seen = []
    monkeypatch.setattr(server, "serve_stdio", lambda gateway, credentials, first: seen.append(first.instructions))
    assert mcp(org, monkeypatch, "--as", public_id, token=token) == 0
    assert "You are in no project" in seen[0]
