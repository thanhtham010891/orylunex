"""What agents read of a wiki, and that a page of it is never work to them."""

import json
from datetime import timedelta

import pytest

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.core.acting import acting


@pytest.fixture
def page(services, work):
    """A page a person wrote."""
    return lambda title, text="", **fields: services.wiki.add(fields.pop("project", work.id), title, text, **fields)


@pytest.fixture
def call_on(services, do):
    """A person calls the PM, or whoever `who` is, on a page."""

    def make(number, who=None):
        with acting(actor_ref(services.actors.get(1))):
            return services.comments.add(number, f"@{who or do.agent.id} look")

    return make


@pytest.fixture
def work_of(do):
    """Everything that tells an agent or its runner of work."""

    def read():
        session = do.gateway.session(do.credentials)
        # Without the cursor and the marks of activity, which count events and name none.
        ready = json.loads(session.ask("ready", {"project": "WK"}))
        ready.pop("cursor", None)
        return {
            "has_work": do("has_work"),
            "my_work": do("my_work"),
            "tasks": do("find_tasks", status="all"),
            "overview": do("overview"),
            "plan": do("get_plan", project="WK"),
            "status": do("team_status", project="WK"),
            "health": do("project_health", project="WK"),
            "recent": do("recent_activity", hours=48),
            "ready": ready,
        }

    return read


def test_the_brief_comes_with_the_titles_of_the_wiki(services, do, work, page):
    assert "wiki" not in do("get_brief", project="WK")
    stage = page("Stage", "Big")
    lights = page("Lights", parent_id=stage.id)
    page("Box office", "Opens at 9")
    with acting(actor_ref(do.agent), "assistant"):
        services.wiki.update(lights.id, text="Two rows")
    services.projects.update(work.id, description=f"Read #{stage.id}")
    brief = do("get_brief", project="WK")
    assert [(p["title"], p.get("below"), p.get("agreed")) for p in brief["wiki"]["pages"]] == [
        ("Stage", None, True),
        ("Lights", stage.id, None),
        ("Box office", None, True),
    ]
    assert brief["named_pages"] == [{"id": stage.id, "title": "Stage"}]
    assert "named" not in brief
    before = brief["hash"], brief["wiki"]["hash"]
    services.wiki.update(lights.id, title="Lamps")
    brief = do("get_brief", project="WK")
    assert (brief["hash"], brief["wiki"]["hash"] == before[1]) == (before[0], False)


def test_read_wiki_opens_a_page(services, do, page, add):
    task = add("Work")
    made = page("Stage", f"See #{task.id}", tags=["hall"])
    naming = add("After", description=f"As in #{made.id}")
    other = page("Lights", f"Part of #{made.id}")
    services.attachments.add(made.id, "plan.txt", b"The plan")
    services.comments.add(made.id, "Is it so?")
    answer = do("read_wiki", page=made.id)
    shown = answer["page"]
    assert (shown["id"], shown["title"], shown["text"], shown["project"], shown["tags"]) == (
        made.id,
        "Stage",
        f"See #{task.id}",
        "WK",
        ["hall"],
    )
    assert shown["agreed"] is True
    assert shown["edited_by"]["kind"] == "person"
    assert [t["id"] for t in answer["mentions"]] == [task.id]
    assert [t["id"] for t in answer["mentioned_in"]] == [naming.id]
    assert [p["id"] for p in answer["pages"]] == [other.id]
    assert answer["comments"][0]["body"] == "Is it so?"
    file = answer["attachments"][0]["id"]
    assert do("read_attachment", task=made.id, attachment=file)["text"] == "The plan"


def test_read_wiki_finds_pages_by_their_words(do, page):
    page("Stage", "The lamps hang here")
    page("Lamps")
    page("Box office")
    assert [p["title"] for p in do("read_wiki", project="WK", text="lamps")["pages"]] == ["Lamps", "Stage"]
    assert do("read_wiki", project="WK", text="lamps")["pages"][1]["excerpt"] == "The lamps hang here"
    assert do("read_wiki", project="WK", text="zebra")["pages"] == []
    assert len(do("read_wiki", project="wk")["wiki"]["pages"]) == 3


@pytest.mark.parametrize("given", [{}, {"page": 1, "project": "WK"}, {"page": 1, "text": "x"}])
def test_read_wiki_takes_a_page_or_a_project(do, given):
    with pytest.raises(ToolError):
        do("read_wiki", **given)


def test_a_task_names_up_to_five_pages_to_read(do, page, add):
    named, tagged = page("Named"), [page(f"Tagged {i}", tags=["hall"]) for i in range(5)]
    page("Another", tags=["foyer"])
    both = page("Both", tags=["hall", "stage"])
    task = add("Work", description=f"As in #{named.id}", tags=["hall", "stage"])
    naming = page("Naming", f"Since #{task.id}")
    assert [p["id"] for p in do("get_task", id=task.id)["pages"]] == [
        named.id,
        naming.id,
        both.id,
        tagged[0].id,
        tagged[1].id,
    ]
    assert "pages" not in do("get_task", id=add("Alone").id)


def test_a_page_does_not_open_or_name_a_task_that_is_hidden(do, page, wrote):
    secret = wrote("Zebra")
    made = page("Stage", f"See #{secret.id}")
    wrote("Zebra too", description=f"As in #{made.id}")
    assert "Zebra" not in json.dumps(do("read_wiki", page=made.id))
    with pytest.raises(ToolError, match=f"Task {secret.id} not found"):
        do("get_task", id=secret.id)


def test_a_page_outside_is_as_one_that_does_not_exist(services, do, page, add):
    elsewhere = services.projects.add("Elsewhere").id
    other = page("Zebra", project=elsewhere)
    texts = []
    for number in (other.id, 999):
        for tool, given in (
            ("read_wiki", {"page": number}),
            ("get_task", {"id": number}),
            ("add_comment", {"id": number, "body": "Hi"}),
        ):
            with pytest.raises(ToolError) as refused:
                do(tool, **given)
            texts.append(str(refused.value).replace(str(number), "N"))
    assert texts[:3] == texts[3:]
    task = add("Work", description=f"#{other.id}")
    assert "pages" not in do("get_task", id=task.id)
    with pytest.raises(ToolError, match="Project"):
        do("read_wiki", project="ELSEW")


def test_pages_elsewhere_push_out_none_of_the_agents_own(services, do, page, add):
    task = add("Work")
    named = page("Stage", f"See #{task.id}")
    elsewhere = services.projects.add("Elsewhere").id
    for i in range(55):
        page(f"Zebra {i}", f"See #{task.id} and #{named.id}", project=elsewhere)
    mine = page("Lights", f"See #{named.id}")
    assert [p["id"] for p in do("get_task", id=task.id)["pages"]] == [named.id]
    assert [p["id"] for p in do("read_wiki", page=named.id)["pages"]] == [mine.id]
    for i in range(31):
        page(f"Note {i}", f"See #{named.id}")
    answer = do("read_wiki", page=named.id)
    assert (len(answer["pages"]), answer["pages_left_out"]) == (30, 2)


def test_a_plan_may_call_its_tasks_pages(do):
    """Such a name in a refusal is no number of a page."""
    with pytest.raises(ToolError, match="Page 404"):
        tasks = [{"ref": "Page 404", "title": "Draw it", "blocked_by": ["nope"]}]
        do("create_plan", project="WK", tasks=tasks)


def test_a_long_call_on_a_page_says_what_reads_the_rest(services, do, page):
    made = page("Stage")
    services.comments.add(made.id, f"@{do.agent.id} " + "word " * 200)
    assert do("my_work")["mentioned_you"][0]["comment"].endswith("more characters: `read_wiki`)")


def test_a_page_in_the_trash_is_gone(services, do, page):
    made = page("Stage")
    services.wiki.delete(made.id)
    for tool, given in (("read_wiki", {"page": made.id}), ("add_comment", {"id": made.id, "body": "Hi"})):
        with pytest.raises(ToolError, match="not found"):
            do(tool, **given)


def test_each_tool_says_which_reads_the_other_kind(do, page, add):
    made, task = page("Stage"), add("Work")
    with pytest.raises(ToolError, match="read_wiki"):
        do("get_task", id=made.id)
    with pytest.raises(ToolError, match="get_task"):
        do("read_wiki", page=task.id)


def test_no_tool_writes_on_a_page(do, page, add, stored):
    made, task, before = page("Stage", "Text"), add("Work"), None
    before = stored()
    for tool, given in {
        "update_tasks": {"tasks": [{"id": made.id, "version": 1, "title": "Mine"}]},
        "trash_tasks": {"tasks": [{"id": made.id, "version": 1}]},
        "claim_task": {"id": made.id, "version": 1},
        "ask_human": {"id": made.id, "question": "Why?"},
        "attach_text": {"id": made.id, "filename": "a.txt", "content": "A"},
        "link_tasks": {"add": [{"task": task.id, "blocked_by": made.id}]},
    }.items():
        with pytest.raises(ToolError, match="wiki"):
            do(tool, **given)
    assert stored() == before


def test_the_pm_comments_on_any_page_and_a_teammate_on_none(services, do, agent, page, add):
    made = page("Stage")
    do("add_comment", id=made.id, body="Is this still so?")
    assert services.comments.newest(made.id, 1)[0][0].changes["body"] == "Is this still so?"
    agent.task = add("Of dev-bot", assignee_id=agent.agent.id).id
    session = agent.gateway.session(agent.credentials_on(agent.task))
    assert json.loads(session.call("read_wiki", {"page": made.id}))["page"]["title"] == "Stage"
    with pytest.raises(ToolError, match="only the PM comments"):
        session.call("add_comment", {"id": made.id, "body": "No"})


def test_a_call_on_a_page_reaches_the_pm_as_a_page(do, page, call_on):
    made = page("Stage")
    do("my_work")
    assert "mentioned" not in do("has_work").get("new", [])
    call_on(made.id)
    assert "mentioned" in do("has_work")["new"]
    mine = do("my_work")
    assert mine["mentioned_you"][0]["page"] == {"id": made.id, "title": "Stage"}
    assert "task" not in mine["mentioned_you"][0]


def test_whatever_happens_to_pages_no_list_and_no_count_of_work_changes(
    db, services, do, agent, page, add, wrote, work_of, call_on, client_lists
):
    """The pages are written by a person and by the PM, edited more often than a feed is long, moved, confirmed, put in
    the trash and brought back."""
    task = add("Work", assignee_id=agent.agent.id)
    wrote("A person's")
    keep = page("Kept", "0")
    do("my_work")
    before, lists = work_of(), client_lists()
    with acting(actor_ref(do.agent), "assistant"):
        by_pm = services.wiki.add(keep.project_id, "By the PM", f"See #{task.id}", parent_id=keep.id)
    services.wiki.confirm(by_pm.id, by_pm.version)
    for i in range(60):
        services.wiki.update(keep.id, text=f"{i}")
    services.wiki.move(by_pm.id, None)
    services.comments.add(keep.id, "Just a word")
    services.attachments.add(keep.id, "a.txt", b"A")
    services.wiki.delete(by_pm.id)
    assert (work_of(), client_lists()) == (before, lists)
    services.wiki.restore(by_pm.id)
    call_on(keep.id, agent.agent.id)
    assert (work_of(), client_lists()) == (before, lists)


@pytest.fixture
def client_lists(db, files_dir, static_dir, clock):
    """What the web shows of work, over the same database."""
    from orylunex.services import build_services
    from orylunex.tasks.models import Page, TaskSearch

    def read():
        s = build_services(db, files_dir, clock=clock)
        return {
            "tasks": [t.id for t in s.task_queries.query(TaskSearch(status="all"), Page(limit=200))],
            "stats": s.task_queries.stats(s.task_queries.today()),
            "counts": s.projects.task_counts(),
            "timeline": [b.task.id for b in s.timeline_queries.build(None).bars],
            "recent": [e.id for e, _ in s.task_queries.recent_activity(50, timedelta(days=2))],
            "trash": s.task_queries.trash_count(),
        }

    return read
