"""What an agent reaches: its projects, and nothing else.
The org of these tests: projects AA and CC, project ZU (not a member), tasks in Home, a page in each wiki, and links,
mentions, history and questions across them. The agent is the PM of AA and CC, or a teammate of both in a session on a
task of AA, which reaches AA only. Everything of ZU and of Home is named "Zulu" or "Homeonly", and the agent of ZU
"zulu-bot", so that a leak shows in any text; CC is "Charlie"."""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import pytest
from assistant_support import SameDatabase, executor_of, features_of
from teammates import add_teammate

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.core.db import Database
from orylunex.dependencies.service import OUTSIDE_BLOCKER, OUTSIDE_CYCLE
from orylunex.proposals.models import Basis
from orylunex.services import build_services

NEVER = 9999  # an id nothing ever had
UNUSED_CODE = "QQ"
LEAKS = {
    "pm": re.compile(r"zulu|homeonly|\bZU\b", re.IGNORECASE),
    "teammate": re.compile(r"zulu|homeonly|charlie|\bZU\b|\bCC\b", re.IGNORECASE),
}


class Clock:
    def __call__(self):
        return datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@dataclass
class Org:
    db: Database
    services: object
    call: object
    agent_id: int
    ids: dict = field(default_factory=dict)
    role: str = "pm"

    def outside_tasks(self):
        return {
            self.ids[k] for k in ("b1", "b2", "home", "page_b", *(["c1", "page_c"] if self.role == "teammate" else []))
        }

    def questions_not_mine(self):
        """The questions whose id the agent may never see: those not sent to it as its PM."""
        return set(self.ids["questions"]) - {self.ids["q_to_me"]}


def become_teammate(db, actor_id, project_id):
    sql = (
        "INSERT INTO actor_projects (actor_id, project_id, role, about, model) VALUES (?, ?, 'teammate', 'W', 'sonnet')"
    )
    db.query(sql, (actor_id, project_id))


def build_org(tmp_path, role="pm"):
    clock = Clock()
    db = Database(":memory:")
    base = build_services(db, tmp_path / "files", clock=clock)
    a = base.projects.add("Alpha", color="blue", code="AA")
    b = base.projects.add("Zulu project", color="red", code="ZU")
    c = base.projects.add("Charlie", color="teal", code="CC")
    if role == "pm":
        made = base.actors.add_agent("agent-bot", {a.id: "pm", c.id: "pm"})
        agent, token = made.actor, made.token
        become_teammate(db, agent.id, b.id)
        alpha_pm = agent
    else:
        agent, token = add_teammate(db, base, "agent-bot", a.id, b.id, c.id), None
        alpha_pm = base.actors.add_agent("alpha-pm", {a.id: "pm"}).actor
    other = add_teammate(db, base, "zulu-bot", b.id)
    # A teammate of AA who is the PM of ZU: its questions, answers and activity there are outside.
    mate = base.actors.add_agent("mate-bot", {b.id: "pm"}).actor
    become_teammate(db, mate.id, a.id)

    by_agents = build_services(db, tmp_path / "files", clock=clock, via="assistant").tasks  # of one that is gone

    def add(title, project, **fields):
        return by_agents.add(title, project_id=project, **fields)

    a1 = add("Alpha one", a.id, start_date=date(2026, 12, 14), due=date(2026, 12, 16), tags=["alphatag"])
    b1 = add("Zulu one", b.id, start_date=date(2026, 12, 14), due=date(2026, 12, 18), assignee_id=other.id)
    a2 = add("Alpha two", a.id, start_date=date(2026, 12, 17), due=date(2026, 12, 21), description=f"After #{b1.id}")
    b2 = add("Zulu two", b.id, description=f"See #{a1.id}", tags=["zulutag"])
    c1 = add("Charlie one", c.id)
    home = base.tasks.add("Homeonly task", assignee_id=agent.id)
    gone = add("Alpha gone", a.id)
    # A1 → B1 → A2: B1 follows A1, A2 follows B1 (a date conflict in AA whose blocker is in ZU).
    base.dependencies.add(b1.id, a1.id)
    base.dependencies.add(a2.id, b1.id)
    base.dependencies.add(b2.id, a2.id)
    base.dependencies.add(a1.id, gone.id)
    base.tasks.delete(gone.id)
    base.tasks.purge(gone.id)
    as_agent = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(agent))
    as_agent.questions.ask(b1.id, "Zulu question?")
    as_agent.questions.ask(a1.id, "Alpha question?")
    as_zulu = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(other))
    as_mate = build_services(db, tmp_path / "files", clock=clock, via="assistant", actor=actor_ref(mate))
    as_zulu.questions.ask(b1.id, "Zulu team question?", recipient_id=mate.id)
    q_zu_answered = as_zulu.questions.ask(b1.id, "Zulu answered question?", recipient_id=mate.id).id
    as_mate.questions.answer(q_zu_answered, "Zulu answer", answered_by=mate.id)
    as_mate.comments.add(b1.id, "Zulu mate comment")
    q_to_pm = as_mate.questions.ask(a1.id, "Alpha team question?", recipient_id=alpha_pm.id).id
    attachments = {
        "att_a": base.attachments.add(a1.id, "alpha.txt", b"alpha").id,
        "att_b": base.attachments.add(b1.id, "zulu.txt", b"zulu").id,
        "att_c": base.attachments.add(c1.id, "charlie.txt", b"charlie").id,
        "att_home": base.attachments.add(home.id, "homeonly.txt", b"homeonly").id,
    }
    base.comments.add(b1.id, "Zulu comment")
    page_a = base.wiki.add(a.id, "Alpha page", f"See #{a1.id} and #{b1.id}", ["alphatag"])
    page_b = base.wiki.add(b.id, "Zulu page", f"See #{a1.id} and #{page_a.id}", ["alphatag"])
    page_c = base.wiki.add(c.id, "Charlie page", f"See #{page_a.id}", ["alphatag"])
    base.wiki.update(page_a.id, text=f"See #{a1.id}, #{b1.id} and #{page_b.id}")
    attachments["att_page_b"] = base.attachments.add(page_b.id, "zulu-page.txt", b"zulu").id
    base.comments.add(page_b.id, f"@{agent.id} Zulu comment on a page")
    proposals = []
    for code, project, by, blocker in (("ZU", b.id, mate, a1.id), ("AA", a.id, alpha_pm, a2.id)):
        goal = {
            "ref": "m",
            "title": f"{project} goal",
            "type": "milestone",
            "due": "2026-12-23",
            "blocked_by": [blocker],
        }
        call = {"project": code, "tasks": [goal]}
        proposals.append(
            base.proposals.propose(
                project, by.id, "create_plan", call, "Zulu why" if code == "ZU" else "Alpha why", Basis()
            )[0].id
        )
    # The agent leaves ZU: its questions about ZU tasks stay in the database.
    base.actors.set_access(agent.public_id, projects={a.id: role, c.id: role})
    if token is None:
        _, token = base.callers.open(alpha_pm.id, agent.id, a.id, "work", a1.id)

    def features(database, actor):
        return features_of(
            build_services(
                database,
                tmp_path / "files",
                clock=clock,
                via="assistant",
                actor=actor_ref(actor),
                executor=executor_of(database, tmp_path / "files", clock),
            )
        )

    gateway = AgentGateway(SameDatabase(db), 5000, features, clock)
    credentials = Credentials(agent.public_id, token)

    def call(tool, **arguments):
        return gateway.session(credentials).call(tool, arguments)

    call.gateway, call.credentials = gateway, credentials
    statuses = {f"st_{k}": base.projects.statuses(p.id)[0].id for k, p in (("a", a), ("b", b), ("c", c))}
    ids = {
        "a": a.id,
        "b": b.id,
        "c": c.id,
        "a1": a1.id,
        "a2": a2.id,
        "b1": b1.id,
        "b2": b2.id,
        "c1": c1.id,
        "home": home.id,
        "gone": gone.id,
        "page_a": page_a.id,
        "page_b": page_b.id,
        "page_c": page_c.id,
        "other": other.id,
        "mate": mate.id,
        "q_to_me": q_to_pm if role == "pm" else None,
        "questions": [r[0] for r in db.query("SELECT id FROM questions")],
        "proposals": proposals,
        **statuses,
        **attachments,
    }
    return Org(db, base, call, agent.id, ids, role)


@pytest.fixture
def org(tmp_path):
    made = build_org(tmp_path)
    yield made
    made.db.close()


def answer_of(call, tool, arguments):
    """The text the agent reads: the answer, or the refusal."""
    try:
        return call(tool, **arguments)
    except ToolError as refused:
        return f"ERROR {refused}"


TASK_LISTS = {"blocked_by", "task_ids", "blocks", "mentions", "mentioned_in"}


def task_ids_in(value, key=None):
    """The task ids of an answer: the id of anything with a title, and the task references by key."""
    if isinstance(value, dict):
        if "title" in value and isinstance(value.get("id"), int):
            yield value["id"]
        for k, v in value.items():
            if k in ("task", "blocker") and isinstance(v, int):
                yield v
            yield from task_ids_in(v, k)
    elif isinstance(value, list):
        for item in value:
            if key in TASK_LISTS and isinstance(item, int):
                yield item
            else:
                yield from task_ids_in(item, key)


def references_in(value, key=None):
    """(kind, id) of every status, attachment and actor an answer names, and the key of every project id it holds."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "status_id" and isinstance(v, int):
                yield "status", v
            elif k in ("project_id", "projects_id"):
                yield "project_id", k
            elif k in ("assignee", "by", "actor", "from", "to", "pm", "asker", "answered_by") and isinstance(v, dict):
                if "name" in v:
                    yield "actor", v.get("id")
            elif k == "question_id":
                yield "question", v
            yield from references_in(v, k)
        if key == "statuses" and isinstance(value.get("id"), int):
            yield "status", value["id"]
        if key == "attachments" and isinstance(value.get("id"), int):
            yield "attachment", value["id"]
        if key in ("team", "you") and isinstance(value.get("id"), int):
            yield "actor", value["id"]
    elif isinstance(value, list):
        for item in value:
            yield from references_in(item, key)


def member_task_count(org):
    """The active tasks of the agent's projects now: the most any total or count of left-out tasks may say."""
    ids = (org.ids["a"], org.ids["c"] if org.role == "pm" else None)
    return org.db.query("SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL AND project_id IN (?, ?)", ids)[0][0]


def counts_in(value):
    """Every `total` and `tasks_left_out` of an answer: counts of tasks."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("total", "tasks_left_out") and isinstance(v, int):
                yield k, v
            yield from counts_in(v)
    elif isinstance(value, list):
        for item in value:
            yield from counts_in(item)


def assert_nothing_outside(org, text, what):
    """No code, name or title of ZU, of Home or of zulu-bot; no id of their tasks, statuses, attachments or of
    zulu-bot; no project id at all; no count of tasks larger than the agent's projects hold."""
    # A code the agent gave, said back in its refusal, is its own input: an unused code gets the same refusal.
    unechoed = re.sub(r"^(ERROR .*)Project [A-Za-z0-9-]+ not found", r"\1Project ? not found", text)
    assert not LEAKS[org.role].search(unechoed), (what, text[:500])
    if text.startswith("ERROR"):
        return
    answer = json.loads(text)
    seen = set(task_ids_in(answer))
    assert not seen & org.outside_tasks(), (what, text[:500])
    outside = {
        ("status", org.ids["st_b"]),
        ("attachment", org.ids["att_b"]),
        ("attachment", org.ids["att_home"]),
        ("attachment", org.ids["att_page_b"]),
        ("actor", org.ids["other"]),
    }
    if org.role == "teammate":
        outside |= {("status", org.ids["st_c"]), ("attachment", org.ids["att_c"])}
    outside |= {("question", q) for q in org.questions_not_mine()}
    named = set(references_in(answer))
    assert not named & outside, (what, named & outside, text[:500])
    assert not {ref for ref in named if ref[0] == "project_id"}, (what, text[:500])
    most = member_task_count(org)
    assert all(count <= most for _key, count in counts_in(answer)), (what, most, text[:500])


def test_the_check_of_the_sweep_sees_every_kind_of_leak(org):
    """The sweep is as good as its check: each leak planted in an answer is seen, and a clean answer passes."""
    i = org.ids
    clean = {
        "tasks": [{"id": i["a1"], "title": "Alpha one", "status_id": i["st_a"], "assignee": {"id": 1, "name": "Me"}}],
        "total": 1,
    }
    assert_nothing_outside(org, json.dumps(clean), "clean")
    planted = [
        {"tasks": [{"id": i["b1"], "title": "Alpha one"}]},
        {"blocked_by": [i["home"]]},
        {"task": {"status_id": i["st_b"]}},
        {"statuses": [{"id": i["st_b"], "name": "Open"}]},
        {"attachments": [{"id": i["att_b"], "name": "a.txt"}]},
        {"history": [{"by": {"id": i["other"], "name": "x"}}]},
        {"team": [{"id": i["other"], "name": "x"}]},
        {"projects": [{"pm": {"id": i["other"], "name": "x"}}]},
        {"questions_for_you": [{"question_id": i["questions"][0]}]},
        {"tasks": [{"id": i["a1"], "title": "Alpha one", "project_id": i["a"]}]},
        {"total": member_task_count(org) + 1},
        {"note": "Zulu"},
    ]
    for answer in planted:
        with pytest.raises(AssertionError):
            assert_nothing_outside(org, json.dumps(answer), answer)


def sweep_arguments(org, tool_names):
    """Every id of AA and CC, every id of ZU and Home, every code and filter, every assignee."""
    i = org.ids
    tasks = [i[k] for k in ("a1", "a2", "c1", "b1", "b2", "home", "gone")] + [NEVER]
    pages = [i[k] for k in ("page_a", "page_b", "page_c")]
    statuses = [i[k] for k in ("st_a", "st_b", "st_c")]
    attachments = [i[k] for k in ("att_a", "att_b", "att_c", "att_home", "att_page_b")]
    codes = ["AA", "CC", "ZU", UNUSED_CODE]
    filters = [None, ["AA"], ["AA", "CC"], ["AA", "ZU"], ["ZU"]]
    assignees = [org.agent_id, 1, i["other"]]

    def projects(arguments, chosen):
        return arguments if chosen is None else {**arguments, "projects": chosen}

    calls = {
        "overview": [{}],
        "find_tasks": [projects({"status": "all"}, f) for f in filters]
        + [{"assignee": a} for a in assignees]
        + [{"status_id": s} for s in statuses]
        + [{"text": "zulu"}, {"overdue": True}],
        "get_task": [{"id": t} for t in [*tasks, *pages]],
        "read_wiki": [{"page": t} for t in [*pages, *tasks]]
        + [{"project": code} for code in codes]
        + [{"project": code, "text": "page"} for code in codes],
        "write_page": [{"project": code, "title": "New"} for code in codes]
        + [{"project": "AA", "title": "New", at: t} for t in [*pages, *tasks] for at in ("below", "before")]
        + [{"page": t, "version": 1, "title": "Renamed", "why": "Told so"} for t in [*pages, *tasks]],
        "trash_page": [{"page": t, "version": 1, "why": "Told so"} for t in [*pages, *tasks]],
        "get_plan": [{"project": code} for code in codes],
        "get_brief": [{"project": code} for code in codes],
        "team_status": [{"project": code} for code in codes],
        "project_health": [{"project": code} for code in codes],
        "answer_question": [{"question_id": q, "answer": "Yes"} for q in [*i["questions"], NEVER]]
        + [{"question_id": q, "pass_to_owner": True} for q in [*i["questions"], NEVER]],
        "my_work": [projects({}, f) for f in filters],
        "get_proposal": [{"id": p} for p in [*i["proposals"], NEVER]],
        "has_work": [{}],
        "recent_activity": [projects({"hours": 48}, f) for f in filters],
        "read_attachment": [{"task": t, "attachment": a} for t in [*tasks, *pages] for a in attachments],
        "create_tasks": [
            {"project": code, "tasks": [{"title": "New", "assignee_id": a}]} for code in codes for a in assignees
        ]
        + [{"project": code, "tasks": [{"title": "New", "blocks": [t]}]} for code in codes for t in tasks],
        "update_tasks": [{"tasks": [{"id": t, "version": 1, "title": "Renamed"}]} for t in [*tasks, *pages]]
        + [{"tasks": [{"id": i["a1"], "version": 1, "status_id": s}]} for s in statuses]
        + [{"tasks": [{"id": i["a1"], "version": 1, "assignee_id": a}]} for a in assignees]
        + [{"tasks": [{"id": i["a2"], "version": 1, "status": "done"}]}],
        "link_tasks": [
            {"add": [{"task": t, "blocked_by": u}]} for t in [*tasks[:4], i["home"]] for u in tasks if t != u
        ]
        + [{"remove": [{"task": i["a2"], "blocked_by": i["b1"]}]}],
        "claim_task": [{"id": t, "version": 1} for t in tasks],
        "post_report": [{"project": code, "title": "Week", "body": "Fine"} for code in codes],
        "ask_human": [{"id": t, "question": "Why?"} for t in tasks],
        "add_comment": [{"id": t, "body": "Seen"} for t in [*tasks, *pages]],
        "attach_text": [{"id": t, "filename": "n.txt", "content": "x"} for t in tasks],
        "create_plan": [
            {"project": code, "tasks": [{"ref": "r", "title": "T", "blocked_by": [t]}], "dry_run": True}
            for code in codes
            for t in tasks
        ],
        "shift_followers": [
            {"task": t, "old_date": "2026-12-16", "new_date": "2026-12-17", "dry_run": True} for t in tasks
        ],
        "trash_tasks": [{"tasks": [{"id": t, "version": 1}]} for t in [*tasks, *pages]],
        "set_brief": [{"project": code, "brief": "Another", "why": "Told so"} for code in codes],
        "set_team": [
            {"project": code, "team": [{"name": "zoe", "about": "Works", "model": "sonnet"}]} for code in codes
        ]
        + [{"project": "AA", "team": [{"id": a, "about": "Works", "model": "sonnet"}]} for a in [*assignees, NEVER]],
    }
    missing = set(tool_names) - set(calls)
    assert not missing, f"Add the new tools to the sweep: {sorted(missing)}"
    return [(tool, arguments) for tool in tool_names for arguments in calls[tool]]


@pytest.mark.parametrize("role", ["teammate", "pm"])
def test_isolation_sweep(tmp_path, role):
    """Every tool the agent is offered, called with everything of every project: nothing outside comes back. Each
    write runs on a fresh org, so that what one call changed is not what the next one sees."""
    probe = build_org(tmp_path / "probe", role)
    names = [tool.name for tool in probe.call.gateway.session(probe.call.credentials).tools()]
    reading = {t.name for t in probe.call.gateway.session(probe.call.credentials).tools() if not t.writes}
    try:
        for n, (tool, arguments) in enumerate(sweep_arguments(probe, names)):
            fresh = tool not in reading and not arguments.get("dry_run")
            org = build_org(tmp_path / f"w{n}", role) if fresh else probe
            try:
                assert_nothing_outside(org, answer_of(org.call, tool, arguments), (tool, arguments))
            finally:
                if org is not probe:
                    org.db.close()
    finally:
        probe.db.close()


def test_totals_and_counts_are_of_the_agent_s_projects(org):
    i = org.ids
    found = json.loads(org.call("find_tasks", status="all"))
    assert (found["total"], {t["id"] for t in found["tasks"]}) == (3, {i["a1"], i["a2"], i["c1"]})
    overview = json.loads(org.call("overview"))
    assert [(p["code"], p["role"], p["tasks"]) for p in overview["projects"]] == [
        ("AA", "pm", 2),
        ("CC", "pm", 1),
    ]
    a2 = json.loads(org.call("get_task", id=i["a2"]))
    assert (a2["blocked"], a2["blocked_by_outside"], a2["blocks_outside"]) == (True, 1, 1)
    assert "mentions" not in a2  # its mention of a ZU task is neither listed nor counted
    a1 = json.loads(org.call("get_task", id=i["a1"]))
    assert (a1["blocks_outside"], a1["mentioned_in_outside"]) == (1, 1)
    linked = [h["changes"]["task"] for h in a1["history"] if h["type"] == "dependency_added"]
    assert linked and all(task == {"outside": True} for task in linked)
    plan = json.loads(org.call("get_plan", project="AA"))
    assert ("conflicts" not in plan, plan["conflicts_with_outside"]) == (True, 1)
    work = json.loads(org.call("my_work"))
    assert [q["question"] for q in work["waiting_for_answer"]] == ["Alpha question?"]
    assert [p["name"] for p in overview["team"]] == ["Me", "agent-bot", "mate-bot"]


def same_text(first, second, first_id, second_id):
    """The texts are the same but for the number each names."""
    return re.sub(rf"\b{first_id}\b", "N", first) == re.sub(rf"\b{second_id}\b", "N", second)


def test_a_proposal_elsewhere_fails_exactly_as_one_that_never_was(tmp_path):
    org = build_org(tmp_path)
    elsewhere, mine = org.ids["proposals"]
    first, second = (answer_of(org.call, "get_proposal", {"id": p}) for p in (elsewhere, NEVER))
    assert first.startswith("ERROR") and same_text(first, second, elsewhere, NEVER)
    assert json.loads(org.call("get_proposal", id=mine))["why"] == "Alpha why"
    assert [p["proposal"] for p in json.loads(org.call("my_work"))["proposals"]] == [mine]
    org.db.close()


SAME_ERROR = [
    ("get_task", lambda t: {"id": t}),
    ("read_attachment", lambda t: {"task": t, "attachment": 1}),
    ("update_tasks", lambda t: {"tasks": [{"id": t, "version": 1, "title": "X"}]}),
    ("link_tasks", lambda t: {"add": [{"task": t, "blocked_by": t + 0}]}),
    ("claim_task", lambda t: {"id": t, "version": 1}),
    ("ask_human", lambda t: {"id": t, "question": "Q?"}),
    ("add_comment", lambda t: {"id": t, "body": "B"}),
    ("attach_text", lambda t: {"id": t, "filename": "a.txt", "content": "x"}),
    ("create_plan", lambda t: {"project": "AA", "tasks": [{"ref": "r", "title": "T", "blocked_by": [t]}]}),
    ("create_tasks", lambda t: {"project": "AA", "tasks": [{"title": "T", "blocks": [t]}]}),
    ("shift_followers", lambda t: {"task": t, "old_date": "2026-12-16", "new_date": "2026-12-17", "dry_run": True}),
    ("trash_tasks", lambda t: {"tasks": [{"id": t, "version": 1}]}),
]


@pytest.mark.parametrize(("tool", "arguments"), SAME_ERROR, ids=[t for t, _ in SAME_ERROR])
@pytest.mark.parametrize("outside", ["b1", "home", "gone"])
def test_an_outside_task_fails_exactly_as_one_that_never_was(tmp_path, tool, arguments, outside):
    """Byte for byte, but for the number itself."""
    texts = []
    for n, task in enumerate([outside, NEVER]):
        org = build_org(tmp_path / str(n))
        try:
            given = arguments(org.ids[task] if isinstance(task, str) else task)
            if "add" in given:  # an AA task waits for the outside one
                given["add"][0]["task"] = org.ids["a1"]
            texts.append((answer_of(org.call, tool, given), org.ids[task] if isinstance(task, str) else task))
        finally:
            org.db.close()
    (first, first_id), (second, second_id) = texts
    assert first.startswith("ERROR"), first
    assert same_text(first, second, first_id, second_id), (first, second)


@pytest.mark.parametrize(
    "tool", ["find_tasks", "my_work", "recent_activity", "get_plan", "create_tasks", "create_plan"]
)
def test_an_outside_code_fails_exactly_as_one_that_never_was(tmp_path, tool):
    def given(code):
        return {
            "find_tasks": {"projects": [code]},
            "my_work": {"projects": [code]},
            "recent_activity": {"projects": [code]},
            "get_plan": {"project": code},
            "create_tasks": {"project": code, "tasks": [{"title": "T"}]},
            "create_plan": {"project": code, "tasks": [{"ref": "r", "title": "T"}], "dry_run": True},
        }[tool]

    org = build_org(tmp_path)
    try:
        outside, never = answer_of(org.call, tool, given("zu")), answer_of(org.call, tool, given("qq"))
    finally:
        org.db.close()
    assert outside.endswith("Project ZU not found"), outside
    assert outside.replace("ZU", "QQ") == never


@pytest.mark.parametrize("field", ["status_id", "assignee_id"])
def test_an_outside_status_or_actor_fails_as_one_that_never_was(org, field):
    outside = {"status_id": org.ids["st_b"], "assignee_id": org.ids["other"]}[field]
    texts = [
        answer_of(org.call, "update_tasks", {"tasks": [{"id": org.ids["a1"], "version": 1, field: value}]})
        for value in (outside, NEVER)
    ]
    assert same_text(texts[0], texts[1], outside, NEVER), texts


@pytest.mark.parametrize(
    "items",
    [
        # Refused for another reason first: a project it is not in, a milestone without a due date, a stale version.
        lambda actor, i: ("create_tasks", {"project": "ZU", "tasks": [{"title": "T", "assignee_id": actor}]}),
        lambda actor, i: (
            "create_tasks",
            {"project": "AA", "tasks": [{"title": "M", "type": "milestone"}, {"title": "T", "assignee_id": actor}]},
        ),
        lambda actor, i: (
            "update_tasks",
            {
                "tasks": [
                    {"id": i["a1"], "version": 99, "title": "Stale"},
                    {"id": i["a2"], "version": 1, "assignee_id": actor},
                ]
            },
        ),
    ],
)
def test_an_actor_outside_the_team_fails_at_the_same_point_as_one_that_never_was(org, items):
    """Whatever else the call gets wrong, an agent cannot tell an actor outside its team from no actor."""
    texts = [answer_of(org.call, *items(actor, org.ids)) for actor in (org.ids["other"], NEVER)]
    assert texts[0].startswith("ERROR"), texts
    assert same_text(texts[0], texts[1], org.ids["other"], NEVER), texts


def test_an_assignee_filter_of_another_project_finds_nothing_as_any_unused_id(org):
    assert org.call("find_tasks", assignee=org.ids["other"]) == org.call("find_tasks", assignee=NEVER)


def test_mention_probe(tmp_path):
    """An agent that writes `#id` of a ZU task, or of an id nobody had, into an AA task learns nothing from it."""
    seen = []
    for n, task in enumerate(["b2", "never"]):
        org = build_org(tmp_path / str(n))
        try:
            # An unused id as long as the ZU one: the history gives the description's length, the agent's own text.
            unused = int("9" * len(str(org.ids["b2"])))
            assert unused not in [org.ids[k] for k in ("a1", "a2", "b1", "b2", "c1", "home", "gone")]
            number = org.ids["b2"] if task == "b2" else unused
            org.call("update_tasks", tasks=[{"id": org.ids["a1"], "version": 1, "description": f"Probe #{number}"}])
            seen.append((org.call("get_task", id=org.ids["a1"]), number))
        finally:
            org.db.close()
    (first, first_id), (second, second_id) = seen
    # Only the mention is replaced: another number of the answer (an actor's id) may be the same as the task's.
    assert first.replace(f"#{first_id}", "#N") == second.replace(f"#{second_id}", "#N"), (first, second)


# ---------------- writes ----------------


def test_a_cycle_through_another_project_is_refused_without_naming_it(tmp_path):
    org = build_org(tmp_path)
    try:
        with pytest.raises(ToolError) as refused:
            org.call("link_tasks", add=[{"task": org.ids["a1"], "blocked_by": org.ids["a2"]}])
        assert (
            str(refused.value)
            == f"Nothing was changed. add {org.ids['a1']} blocked by {org.ids['a2']}: {OUTSIDE_CYCLE}"
        )
    finally:
        org.db.close()


def test_a_task_blocked_by_an_outside_task_says_so_without_naming_it(tmp_path):
    org = build_org(tmp_path)
    try:
        with pytest.raises(ToolError, match=OUTSIDE_BLOCKER) as refused:
            org.call("update_tasks", tasks=[{"id": org.ids["a2"], "version": 1, "status": "done"}])
        assert str(org.ids["b1"]) not in str(refused.value).replace(f"task {org.ids['a2']}", "")
    finally:
        org.db.close()


def test_followers_in_another_project_stop_a_shift(tmp_path):
    org = build_org(tmp_path)
    try:
        # ZU one (dated) and ZU two (no dates, behind AA two): both are in the way.
        with pytest.raises(ToolError, match="2 tasks that wait for it are in other projects"):
            org.call("shift_followers", task=org.ids["a1"], old_date="2026-12-16", new_date="2026-12-17", dry_run=True)
    finally:
        org.db.close()


def test_an_outside_follower_without_dates_still_stops_a_shift(tmp_path):
    """The walk would go through it to the AA task behind, and show that the hidden task waits for this one."""
    org = build_org(tmp_path)
    try:
        s, pm = org.services, org.agent_id
        first = s.tasks.add("Alpha first", project_id=org.ids["a"], assignee_id=pm, due=date(2026, 12, 16))
        hidden = s.tasks.add("Zulu undated", project_id=org.ids["b"], assignee_id=pm)
        last = s.tasks.add("Alpha last", project_id=org.ids["a"], assignee_id=pm, due=date(2026, 12, 18))
        s.dependencies.add(hidden.id, first.id)
        s.dependencies.add(last.id, hidden.id)
        with pytest.raises(ToolError, match=r"^Nothing was changed\. 1 tasks that wait for it are in other projects"):
            org.call("shift_followers", task=first.id, old_date="2026-12-16", new_date="2026-12-17", dry_run=True)
    finally:
        org.db.close()


@pytest.mark.parametrize("trashed", [True, False])
def test_the_limit_of_blockers_counts_only_what_the_agent_can_know_of(tmp_path, trashed):
    """An agent knows the blockers of its projects and counts those of other projects that are active
    (`blocked_by_outside`); one in the trash of another project must not show through the limit of 20."""
    org = build_org(tmp_path)
    try:
        s, pm = org.services, org.agent_id
        task = s.tasks.add("Alpha many", project_id=org.ids["a"], assignee_id=pm)
        for n in range(18):
            s.dependencies.add(task.id, s.tasks.add(f"Alpha blocker {n}", project_id=org.ids["a"], assignee_id=pm).id)
        outside = s.tasks.add("Zulu blocker", project_id=org.ids["b"])
        s.dependencies.add(task.id, outside.id)
        if trashed:
            s.tasks.delete(outside.id)
        nineteenth, twentieth = (
            s.tasks.add(f"Alpha more {n}", project_id=org.ids["a"], assignee_id=pm).id for n in range(2)
        )
        org.call("link_tasks", add=[{"task": task.id, "blocked_by": nineteenth}])
        known = json.loads(org.call("get_task", id=task.id))
        assert len(known["blocked_by"]) + known.get("blocked_by_outside", 0) == (19 if trashed else 20)
        last = answer_of(org.call, "link_tasks", {"add": [{"task": task.id, "blocked_by": twentieth}]})
        if trashed:
            assert not last.startswith("ERROR"), last
        else:
            assert last.endswith("A task can be blocked by at most 20 tasks"), last
    finally:
        org.db.close()


def test_with_its_own_token_a_project_where_it_is_a_teammate_is_outside(org):
    """It works there in the sessions of that project's PM only."""
    org.services.actors.set_access(org.services.actors.get(org.agent_id).public_id, projects={org.ids["a"]: "pm"})
    become_teammate(org.db, org.agent_id, org.ids["c"])
    for tool, arguments, text in (
        ("get_task", {"id": org.ids["c1"]}, f"Task {org.ids['c1']} not found"),
        ("add_comment", {"id": org.ids["c1"], "body": "B"}, f"Task {org.ids['c1']} not found"),
        ("get_plan", {"project": "CC"}, "Project CC not found"),
    ):
        with pytest.raises(ToolError, match=f"{text}$"):
            org.call(tool, **arguments)
    assert [p["code"] for p in json.loads(org.call("overview"))["projects"]] == ["AA"]


# ---------------- live membership ----------------


def test_the_memberships_are_read_at_each_request(org):
    i, actors = org.ids, org.services.actors
    public_id = actors.get(org.agent_id).public_id
    assert json.loads(org.call("get_task", id=i["a1"]))["title"] == "Alpha one"
    actors.set_access(public_id, projects={i["c"]: "pm"})
    with pytest.raises(ToolError, match=f"^Task {i['a1']} not found$"):
        org.call("get_task", id=i["a1"])
    actors.set_access(public_id, projects={})
    with pytest.raises(ToolError, match="There is no tool named create_tasks"):
        org.call("create_tasks", project="AA", tasks=[{"title": "T"}])
    actors.set_access(public_id, projects={i["a"]: "pm"})
    assert json.loads(org.call("create_tasks", project="AA", tasks=[{"title": "T"}]))["tasks"][0]["title"] == "T"
    org.services.projects.update(i["a"], code="AB")
    with pytest.raises(ToolError, match=r"^Project AA not found$"):
        org.call("get_plan", project="AA")
    assert "critical_path" in json.loads(org.call("get_plan", project="ab"))
    org.services.projects.delete(i["a"])
    with pytest.raises(ToolError, match=r"^Project AB not found$"):
        org.call("get_plan", project="AB")
    actors.set_disabled(public_id, True)
    with pytest.raises(Exception, match="Unknown agent id or wrong token"):
        org.call("overview")
