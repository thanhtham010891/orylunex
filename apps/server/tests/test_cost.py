"""What a request costs as the org grows.

Two orgs are seeded with bulk SQL: the same small objects (a small project, a new schedule, a short trash) and a
large rest that grows tenfold, from SMALL to LARGE tasks (each with EVENTS_PER_TASK history events, and as many runs of
an old schedule). For each request we
count, after one warm-up call (caches of settings and holidays change the first count):

- statements run: the same in both orgs. A difference means one query per object (N+1);
- rows read into Python: the same in both orgs for a flat request; for an aggregate, at most 10 % more (which
  rows a page of the org holds differs a little between orgs; loading in proportion to the org would be 10x);
- for **flat** requests, SQLite's virtual machine steps too: at LARGE within 10 % of SMALL. A flat request returns
  objects whose size does not change, so its work must not change either.

The tools of an agent are measured the same way: the agent is a member of the small project only, so what the
barriers of assistant/access add (the memberships read at each call, the `IN` of the
member projects, the check of the answer) must not grow with the rest of the org.

Ratios are compared, never absolute numbers, so a new SQLite version does not break the test. A known break is an
`xfail(strict=True)` naming the requirement that fixes it: the mark must go when the fix lands.
"""

import json
import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from signing import make_app, sign_in, signed_in

from orylunex.core.sqlfuncs import count_queries
from orylunex.core.text import search_key

SCRIPT = {"X-Requested-With": "test"}
SMALL, LARGE = 100, 1000
EVENTS_PER_TASK = 20
FLAT_STEPS_RATIO = 1.10
ROWS_RATIO = 1.10
NOW = "2026-12-01T09:00:00+00:00"
# A host name the app answers to: module fixtures start before the autouse one that allows `testserver`.
LOCAL = "http://localhost"
DESCRIPTION = "Steps:\n\n- [x] one\n- [ ] two"


@dataclass
class Org:
    client: TestClient
    ids: dict[str, int]
    path: Path
    agent: tuple[str, str]  # the id and the token of an agent of the small project


def seed(path: Path, n: int) -> dict[str, int]:
    """Objects through the API (their rules are not repeated here), then the bulk of the org with SQL."""
    static = path.parent / "static"
    static.mkdir(exist_ok=True)
    (static / "index.html").write_text("<html></html>")
    ids: dict[str, int] = {}
    app = make_app(path, static_dir=static, files_dir=path.parent / "files")
    with signed_in(app, base_url=LOCAL, headers={"X-Requested-With": "test"}) as c:
        big = [c.post("/api/projects", json={"name": f"Big {i}"}).json()["id"] for i in range(10)]
        made = c.post("/api/projects", json={"name": "Small", "description": "Old"}).json()
        ids["small_project"] = made["id"]
        c.patch(f"/api/projects/{made['id']}", json={"description": "", "version": made["version"]})
        ids["change"] = c.get(f"/api/projects/{made['id']}/history").json()[0]["id"]
        small = [
            c.post(
                "/api/tasks",
                json={
                    "title": f"Small {i}",
                    "project_id": ids["small_project"],
                    "start_date": "2027-01-04",
                    "due": "2027-01-08",
                    "description": DESCRIPTION,
                },
            ).json()["id"]
            for i in range(5)
        ]
        ids["small_task"] = small[0]
        attached = c.post(f"/api/tasks/{small[0]}/attachments", files={"file": ("notes.txt", b"Notes", "text/plain")})
        ids["attachment"] = attached.json()["id"]
        outside = c.post("/api/tasks", json={"title": "Blocker", "project_id": big[0], "due": "2027-01-01"}).json()
        mention = f"After #{small[0]} and #{outside['id']}"
        for task, text in ((small[1], mention), (small[0], f"Before #{small[1]}")):
            version = c.get(f"/api/tasks/{task}").json()["version"]
            assert c.patch(f"/api/tasks/{task}", json={"description": text, "version": version}).status_code == 200
        c.post(f"/api/tasks/{small[0]}/dependencies", json={"blocked_by_id": outside["id"]})
        c.post(f"/api/tasks/{small[1]}/dependencies", json={"blocked_by_id": small[0]})
        rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-01"}
        # In a big project, as the bulk of the org: Home stays the same in both orgs.
        old = {"title": "Old", "rule": rule, "project_id": big[0]}
        ids["old_schedule"] = c.post("/api/schedules", json=old).json()["id"]
        ids["new_schedule"] = c.post("/api/schedules", json={"title": "New", "rule": rule}).json()["id"]
        for i in range(3):
            trashed = c.post("/api/tasks", json={"title": f"Trashed {i}"}).json()["id"]
            c.delete(f"/api/tasks/{trashed}", params={"version": 1})
        wiki = f"/api/projects/{ids['small_project']}/wiki"
        page = c.post(wiki, json={"title": "Lights", "text": f"See #{small[0]}", "tags": ["web"]}).json()
        ids["page"] = page["id"]
        c.post(wiki, json={"title": "Below", "parent_id": page["id"]})
        edited = c.patch(f"/api/wiki/{page['id']}", json={"version": 1, "text": f"Read #{small[0]}"}).json()
        ids["old_text"] = edited["old_texts"][0]
        gone = c.post(wiki, json={"title": "Gone"}).json()["id"]
        c.delete(f"/api/wiki/{gone}", params={"version": 1})
        trashed_schedule = c.post("/api/schedules", json={"title": "Trashed", "rule": rule}).json()["id"]
        c.delete(f"/api/schedules/{trashed_schedule}")

    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("BEGIN")
    asked = "INSERT INTO questions (task_id, question, asked_at) VALUES (?, 'Which one?', ?)"
    ids["question"] = conn.execute(asked, (small[0], NOW)).lastrowid or 0
    conn.execute(
        "WITH RECURSIVE seq(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM seq WHERE i < ?)"
        " INSERT INTO contents (id, kind, title, description, tags, created_at, search_text, title_key)"
        " SELECT 'bulk' || i, 'task', 'Task ' || i || ' report', ?2, '[\"web\"]', ?3,"
        " 'task ' || i || ' report' || char(10) || ?4, 'task ' || i || ' report' FROM seq",
        (n, DESCRIPTION, NOW, search_key(DESCRIPTION)),
    )
    conn.execute("INSERT INTO content_tags (tag_key, content_id) SELECT 'web', id FROM contents WHERE id LIKE 'bulk%'")
    conn.execute(
        "INSERT INTO tasks (type, project_id, content_id, status, completed_at, start_date, due, created_at,"
        " updated_at)"
        " SELECT 'normal', ?1 + (CAST(substr(id, 5) AS INTEGER) % 10),"
        " id, CASE WHEN substr(id, 5) % 3 = 0 THEN 'done' ELSE 'open' END,"
        " CASE WHEN substr(id, 5) % 3 = 0 THEN ?2 END,"
        " '2027-0' || (1 + substr(id, 5) % 9) || '-01', '2027-0' || (1 + substr(id, 5) % 9) || '-15', ?2, ?2"
        " FROM contents WHERE id LIKE 'bulk%'",
        (big[0], NOW),
    )
    conn.execute(
        "INSERT INTO task_dependencies (task_id, blocked_by_id, created_at)"
        " SELECT t.id, t.id - 1, ?1 FROM tasks t WHERE t.content_id LIKE 'bulk%' AND t.id % 4 = 0"
        " AND EXISTS (SELECT 1 FROM tasks b WHERE b.id = t.id - 1 AND b.content_id LIKE 'bulk%')",
        (NOW,),
    )
    # Wikis of the big projects, a tenth of their tasks.
    conn.execute(
        "INSERT INTO contents (id, kind, title, tags, created_at, search_text, title_key)"
        " SELECT 'page' || substr(id, 5), 'task', 'Page', '[]', created_at, 'page', 'page' FROM contents"
        " WHERE id LIKE 'bulk%' AND substr(id, 5) % 10 = 0"
    )
    conn.execute(
        "INSERT INTO tasks (type, status, project_id, content_id, created_at, updated_at)"
        " SELECT 'page', 'none', ?1 + CAST(substr(id, 5) / 10 AS INTEGER) % 10, id, ?2, ?2 FROM contents"
        " WHERE id LIKE 'page%'",
        (big[0], NOW),
    )
    conn.execute(
        "INSERT INTO wiki_pages (page_id, position, edited_by, edited_at)"
        " SELECT id, 1, (SELECT MIN(id) FROM actors WHERE kind = 'human'), created_at FROM tasks"
        " WHERE content_id LIKE 'page%'"
    )
    # Comments, changes of status and of assignee in turn, by the person who signs in.
    conn.execute(
        "WITH RECURSIVE turn(k) AS (SELECT 0 UNION ALL SELECT k + 1 FROM turn WHERE k + 1 < ?1)"
        " INSERT INTO events (task_id, type, changes, created_at, actor_id)"
        " SELECT t.id, CASE k % 3 WHEN 0 THEN 'commented' ELSE 'updated' END,"
        ' CASE k % 3 WHEN 0 THEN \'{"text": "Noted"}\' WHEN 1 THEN \'{"status": {"from": "open", "to": "done"}}\''
        ' ELSE \'{"assignee": {"from": null, "to": null}}\' END,'
        " ?2, (SELECT MIN(id) FROM actors WHERE kind = 'human')"
        " FROM turn, tasks t WHERE t.content_id LIKE 'bulk%' ORDER BY k, t.id",
        (EVENTS_PER_TASK, NOW),
    )
    content_id = conn.execute("SELECT content_id FROM schedules WHERE id = ?", (ids["old_schedule"],)).fetchone()[0]
    conn.execute(
        "WITH RECURSIVE seq(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM seq WHERE i < ?)"
        " INSERT INTO tasks (type, project_id, content_id, status, completed_at, due, schedule_id, run_no,"
        " created_at, updated_at)"
        " SELECT 'schedule', ?, ?, 'done', ?, date('2020-01-01', '+' || i || ' days'), ?, 1000 + i, ?, ? FROM seq",
        (n, big[0], content_id, NOW, ids["old_schedule"], NOW, NOW),
    )
    ids["orbit_question"] = conn.execute(
        "INSERT INTO orbit_questions (project_id, key, title, waits, about, asked_at)"
        " VALUES (?, 'k', 'Asked', 1, ?, ?)",
        (ids["small_project"], json.dumps({"shown": "+x", "whole": True, "is_diff": True}), NOW),
    ).lastrowid
    conn.execute("COMMIT")
    conn.close()
    return ids


def propose(org: Org) -> int:
    """A milestone after a small task, which waits for a person: seen by a trial of its call."""
    from orylunex.agents import agent_features
    from orylunex.assistant.gateway import AgentGateway, Credentials
    from orylunex.assistant.policy import StdioPolicy

    gateway = AgentGateway(StdioPolicy(org.path), 200, agent_features(org.path.parent / "files"))
    goal = {
        "ref": "m",
        "title": "Goal",
        "type": "milestone",
        "due": "2027-01-15",
        "blocked_by": [org.ids["small_task"]],
    }
    small = f"/api/tasks/{org.ids['small_task']}"
    version = org.client.get(small).json()["version"]
    assigned = org.client.patch(
        small, json={"assignee_id": org.ids["agent"], "version": version}, headers=SCRIPT
    )  # one it may see
    assert assigned.status_code == 200, assigned.text
    call = {"project": "SMALL", "tasks": [goal], "why": "The Brief asks for it"}
    try:
        return json.loads(gateway.session(Credentials(*org.agent)).call("create_plan", call))["proposal"]
    finally:
        gateway.close()


class Records(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture(scope="module")
def orgs(tmp_path_factory):
    """Both orgs, served with the slow-request log on for every request: it is what counts their queries."""
    opened: dict[int, Org] = {}
    clients = []
    saved = os.environ.get("ORYLUNEX_SLOW_REQUEST_MS")
    os.environ["ORYLUNEX_SLOW_REQUEST_MS"] = "0"
    for n in (SMALL, LARGE):
        folder = tmp_path_factory.mktemp(f"org{n}")
        ids = seed(folder / "org.db", n)
        app = make_app(folder / "org.db", static_dir=folder / "static", files_dir=folder / "files")
        client = TestClient(app, base_url=LOCAL)
        client.__enter__()
        sign_in(client)
        clients.append(client)
        made = client.post(
            "/api/agents",
            headers={"X-Requested-With": "test"},
            json={"name": "cost-bot", "projects": [{"project_id": ids["small_project"], "role": "pm"}]},
        ).json()
        opened[n] = Org(client, ids, folder / "org.db", (made["agent"]["id"], made["token"]))
        ids["agent"] = made["agent"]["actor_id"]
        ids["proposal"] = propose(opened[n])
    if saved is None:
        del os.environ["ORYLUNEX_SLOW_REQUEST_MS"]
    else:
        os.environ["ORYLUNEX_SLOW_REQUEST_MS"] = saved
    yield opened
    for client in clients:
        client.__exit__(None, None, None)


@dataclass
class Cost:
    statements: int
    rows: int
    steps: int


def measure(org: Org, path: str) -> Cost:
    path = path.format(**org.ids)
    assert org.client.get(path).status_code == 200  # warm-up
    db = org.client.app.state.db
    steps = 0

    def step() -> int:
        nonlocal steps
        steps += 1
        return 0

    records = Records()
    logger = logging.getLogger("orylunex.slow")
    logger.addHandler(records)
    db.set_progress_handler(step, 1)
    try:
        response = org.client.get(path)
    finally:
        db.set_progress_handler(None, 1)
        logger.removeHandler(records)
    assert response.status_code == 200, response.text
    (record,) = records.records
    *_, statements, rows = record.args
    return Cost(statements, rows, steps)


def known_break(*requirements: str):
    return pytest.mark.xfail(strict=True, reason=f"fixed by {', '.join(requirements)}")


# Requests whose answer does not change as the rest of the org grows.
FLAT = [
    pytest.param("/api/tasks/{small_task}", id="task"),
    pytest.param("/api/tasks?project={small_project}", id="tasks-of-small-project"),
    pytest.param("/api/tasks?project={small_project}&sort=manual", id="tasks-of-small-project-in-manual-order"),
    pytest.param("/api/timeline?project={small_project}", id="timeline-of-small-project"),
    pytest.param("/api/schedules/{new_schedule}", id="new-schedule"),
    pytest.param("/api/tasks/{small_task}/attachments", id="attachments"),
    pytest.param("/api/tasks/{small_task}/attachments/{attachment}", id="attachment"),
    pytest.param("/api/tasks/{small_task}/attachments/{attachment}/content", id="attachment-content"),
    pytest.param("/api/tasks/{small_task}/history", id="task-history"),
    pytest.param("/api/schedules/{new_schedule}/history", id="schedule-history"),
    pytest.param("/api/tasks/{small_task}/dependencies", id="dependencies"),
    pytest.param("/api/tasks/{small_task}/mentions", id="mentions"),
    pytest.param("/api/mentions?id={small_task}&id=999999", id="mentioned-tasks"),
    pytest.param("/api/mentions/pages?id={page}&id={small_task}", id="mentioned-pages"),
    pytest.param("/api/projects/{small_project}/wiki", id="wiki-of-small-project"),
    pytest.param("/api/projects/{small_project}/wiki/search?q=read", id="search-in-the-wiki-of-small-project"),
    pytest.param("/api/wiki/{page}", id="page"),
    pytest.param("/api/wiki/{page}/texts/{old_text}", id="old-text-of-a-page"),
    pytest.param("/api/trash/pages", id="pages-in-the-trash"),
    pytest.param("/api/questions/{question}", id="question"),
    pytest.param("/api/proposals", id="waiting-proposals"),  # 50 per project at most
    pytest.param("/api/proposals?project={small_project}", id="proposals-of-small-project"),
    pytest.param("/api/proposals/{proposal}", id="proposal"),
    pytest.param("/api/settings", id="settings"),
    pytest.param("/api/backups", id="backups"),
    pytest.param("/api/session", id="session"),
    pytest.param("/api/people/links", id="open-links"),
    pytest.param("/api/actors", id="actors"),
    pytest.param("/api/agents", id="agents"),  # 200 actors at most
    pytest.param("/api/projects/{small_project}", id="small-project"),
    pytest.param("/api/projects/{small_project}/team", id="agents-of-small-project"),
    pytest.param("/api/projects/{small_project}/reports", id="reports-of-small-project"),
    pytest.param("/api/projects/{small_project}/history", id="history-of-small-project"),
    pytest.param("/api/projects/{small_project}/orbit", id="orbit-now-of-small-project"),
    pytest.param("/api/projects/{small_project}/orbit/configuration", id="orbit-of-small-project"),
    pytest.param("/api/projects/{small_project}/orbit/log", id="logs-of-orbit-of-small-project"),
    pytest.param("/api/orbit/questions", id="questions-of-orbit"),
    pytest.param("/api/orbit/questions?project={small_project}", id="questions-of-orbit-of-small-project"),
    pytest.param("/api/orbit/questions/{orbit_question}", id="question-of-orbit"),
    pytest.param("/api/projects/{small_project}/history/{change}", id="old-description-of-small-project"),
    pytest.param("/api/activity?limit=50", id="newest-activity"),
    pytest.param("/api/activity?project={small_project}&limit=50", id="activity-of-small-project"),
    pytest.param("/api/activity?project=none&limit=50", id="activity-of-home"),
    pytest.param("/api/activity?kind=comments&limit=50", id="comments-activity"),
    pytest.param("/api/activity?kind=status&limit=50", id="status-activity"),
    pytest.param("/api/activity?kind=assigned&limit=50", id="assigned-activity"),
    pytest.param("/api/activity/latest", id="latest-activity"),
    pytest.param(
        "/api/team/sessions/{small_task}/steps", id="steps-of-a-session"
    ),  # 50 at most, in one row; of none here
]

# Requests that aggregate the org: SQLite does more work as it grows, Python must not.
AGGREGATE = [
    pytest.param("/api/tasks?limit=50", id="first-page-of-tasks"),
    pytest.param("/api/tasks?q=report&limit=50", id="first-page-of-a-text-search"),
    pytest.param("/api/tasks?tag=web&limit=50", id="first-page-of-a-tag"),
    pytest.param("/api/tasks?sort=title&limit=50", id="first-page-by-title"),
    pytest.param("/api/trash?limit=50", id="first-page-of-the-trash"),
    pytest.param("/api/trash/schedules?limit=50", id="first-page-of-trashed-schedules"),
    pytest.param("/api/stats", id="stats"),
    pytest.param("/api/tags", id="tags"),
    pytest.param("/api/projects", id="projects"),
    pytest.param("/api/projects/{small_project}/statuses/usage", id="status-usage-of-small-project"),
    pytest.param("/api/schedules", id="schedules"),
    pytest.param("/api/schedules?state=active&limit=1", id="count-of-active-schedules"),
    pytest.param("/api/questions?limit=50", id="waiting-questions"),
    pytest.param("/api/questions?project={small_project}&limit=1", id="count-of-questions-of-small-project"),
    pytest.param("/api/questions?project=none&limit=1", id="count-of-questions-of-home"),
    pytest.param("/api/questions/counts", id="count-of-questions-by-project"),
    pytest.param("/api/team", id="team"),
    pytest.param("/api/team?project={small_project}", id="team-in-small-project"),
    pytest.param("/api/team?project=none", id="team-in-home"),
    pytest.param("/api/schedules/{old_schedule}", id="old-schedule"),
]


# Requests whose answer grows with the org (the plan of every project, every run of a schedule): only N+1 is
# checked.
WHOLE_ORG = [
    pytest.param("/api/timeline", id="timeline"),
    pytest.param("/api/schedules/{old_schedule}/runs", id="runs-of-old-schedule"),
    # Presence, actionable counts and the PM's questions: the same for any number of agents
    # (tests/team/test_presence_route.py).
    pytest.param("/api/team/presence", id="presence"),
    pytest.param("/api/team/presence?project={small_project}", id="presence-of-small-project"),
    pytest.param("/api/team/sessions", id="agent-sessions"),
    pytest.param("/api/team/stuck", id="stuck-tasks"),
    pytest.param("/api/team/left-to-people?project={small_project}", id="left-to-people-of-small-project"),
]


@pytest.mark.parametrize("path", FLAT)
def test_flat_requests_cost_the_same_at_any_org_size(orgs, path):
    small, large = measure(orgs[SMALL], path), measure(orgs[LARGE], path)
    assert (large.statements, large.rows) == (small.statements, small.rows)
    assert large.steps <= small.steps * FLAT_STEPS_RATIO, f"{small.steps} -> {large.steps} SQLite steps"


@pytest.mark.parametrize("path", AGGREGATE)
def test_aggregates_do_no_python_work_per_row(orgs, path):
    small, large = measure(orgs[SMALL], path), measure(orgs[LARGE], path)
    assert large.statements == small.statements
    assert large.rows <= small.rows * ROWS_RATIO, f"{small.rows} -> {large.rows} rows read into Python"


@pytest.mark.parametrize("path", WHOLE_ORG)
def test_whole_org_requests_run_no_query_per_object(orgs, path):
    small, large = measure(orgs[SMALL], path), measure(orgs[LARGE], path)
    assert large.statements == small.statements


def test_every_get_route_is_measured():
    """A new GET route of the API joins one of the lists above."""
    snapshot = json.loads((Path(__file__).parent / "snapshots" / "openapi.json").read_text())
    routes = {re.sub(r"\{\w+\}", "{}", path) for path, ops in snapshot["paths"].items() if "get" in ops}
    measured = {re.sub(r"\{\w+\}", "{}", p.values[0].split("?")[0]) for p in [*FLAT, *AGGREGATE, *WHOLE_ORG]}
    a_file = {"/api/projects/{}/orbit/log/{}"}  # of the database only the project, as in the list of its runs
    # Files too, and settings: nothing of the database.
    settings = {"/api/speech", "/api/speech/files/{}", "/api/attachment-limits"}
    assert routes - measured == a_file | settings


def test_the_orgs_differ_in_size(orgs):
    """The check above means something only if the large org is really larger."""
    small, large = measure(orgs[SMALL], "/api/stats"), measure(orgs[LARGE], "/api/stats")
    assert large.steps > 5 * small.steps


def test_a_planted_n_plus_one_fails_the_check(orgs, monkeypatch):
    """The check itself works: a flat route that also reads every task is caught."""
    from orylunex.attachments.service import AttachmentService

    real_list = AttachmentService.list

    def list_and_read_every_task(self, task_id):
        self._tasks.list()
        return real_list(self, task_id)

    path = "/api/tasks/{small_task}/attachments"
    before = measure(orgs[SMALL], path), measure(orgs[LARGE], path)
    assert (before[0].statements, before[0].rows) == (before[1].statements, before[1].rows)
    monkeypatch.setattr(AttachmentService, "list", list_and_read_every_task)
    small, large = measure(orgs[SMALL], path), measure(orgs[LARGE], path)
    assert large.rows > small.rows
    assert large.steps > small.steps * FLAT_STEPS_RATIO


# ---------------- the tools of an agent ----------------

# Its calls, as an agent of the small project: none of them may grow with the projects it is not a member of.
AGENT_CALLS = [
    pytest.param("overview", {}, id="overview"),
    pytest.param("find_tasks", {"status": "all"}, id="find-tasks"),
    pytest.param("find_tasks", {"text": "report", "status": "all"}, id="find-tasks-by-text"),
    pytest.param("get_task", {"id": "{small_task}"}, id="get-task"),
    pytest.param("get_brief", {"project": "SMALL"}, id="get-brief"),
    pytest.param("read_wiki", {"page": "{page}"}, id="read-a-page"),
    pytest.param("read_wiki", {"project": "SMALL", "text": "read"}, id="search-the-wiki"),
    pytest.param("get_plan", {"project": "SMALL"}, id="get-plan"),
    pytest.param("get_proposal", {"id": "{proposal}"}, id="get-proposal"),
    pytest.param("my_work", {}, id="my-work"),
    pytest.param("has_work", {}, id="has-work"),
    pytest.param("ready", {"project": "SMALL"}, id="ready"),
    pytest.param("recent_activity", {"hours": 48}, id="recent-activity"),
    pytest.param("read_attachment", {"task": "{small_task}", "attachment": "{attachment}"}, id="read-attachment"),
    pytest.param("get_task", {"id": 999999}, id="get-task-outside"),
]


@pytest.fixture(scope="module")
def agents(orgs):
    """A gateway per org, as `orylunex mcp` builds it over the file."""
    from orylunex.assistant.gateway import AgentGateway, Credentials
    from orylunex.assistant.policy import StdioPolicy
    from orylunex.cli import agent_features

    sessions = {}
    for n, org in orgs.items():
        policy = StdioPolicy(org.path)
        gateway = AgentGateway(policy, 200, agent_features(org.path.parent / "files"))
        sessions[n] = (gateway, policy, Credentials(*org.agent))
        # Marks the history as seen: without a mark, has_work answers before it looks for what is new.
        gateway.session(sessions[n][2]).call("my_work", {})
    yield sessions
    for gateway, _, _ in sessions.values():
        gateway.close()


def measure_tool(orgs, agents, n: int, tool: str, arguments: dict) -> Cost:
    """One call (after a warm-up), its session included: each call authenticates and reads the memberships."""
    given = {k: int(v.format(**orgs[n].ids)) if isinstance(v, str) and "{" in v else v for k, v in arguments.items()}
    gateway, policy, credentials = agents[n]

    def call() -> str:
        try:
            session = gateway.session(credentials)
            return session.ask(tool, given) if tool == "ready" else session.call(tool, given)
        except Exception as exc:  # a refusal is an answer too (the outside task): its cost is measured the same
            return str(exc)

    assert "went wrong" not in call()  # warm-up
    db = policy.database(write=True)  # the connection of its calls: a pm of the small project writes
    steps = 0

    def step() -> int:
        nonlocal steps
        steps += 1
        return 0

    db.set_progress_handler(step, 1)
    try:
        with count_queries() as count:
            answer = call()
    finally:
        db.set_progress_handler(None, 1)
    assert "went wrong" not in answer, answer
    return Cost(count.statements, count.rows, steps)


@pytest.mark.parametrize(("tool", "arguments"), AGENT_CALLS)
def test_the_tools_of_an_agent_cost_the_same_at_any_org_size(orgs, agents, tool, arguments):
    small = measure_tool(orgs, agents, SMALL, tool, arguments)
    large = measure_tool(orgs, agents, LARGE, tool, arguments)
    assert (large.statements, large.rows) == (small.statements, small.rows)
    assert large.steps <= small.steps * FLAT_STEPS_RATIO, f"{small.steps} -> {large.steps} SQLite steps"
