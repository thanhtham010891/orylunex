"""Benchmark of the main requests.

Seeds a new database in a temp folder (never data/, deleted at the end) with N tasks in 10 projects, shaped like those
of an org in use: descriptions of 200 characters to 3 KB, 20 KB for one task in 50, each with a one-step task list (half
ticked); 10 history events a task, spread over the last 90 days; a dependency on one task in four; an attachment on one
in ten (its row only); one in ten in progress with an agent; and a daily schedule with 3N/10 past runs. Nothing is
random: two runs seed the same rows, but for the times of the events, which end now.
Then times each request (median of a few calls, after a warm-up) through FastAPI's TestClient, and the main tools of
an agent of the first project through AgentGateway (its barriers included), and compares them with bench-budget.json.

    uv run python scripts/server/bench.py [N]        N defaults to 10000, the org size of the budgets
    uv run python scripts/server/bench.py 10000 --json  machine-readable output

Timings vary from one machine to another: run it by hand (there is no CI yet), before and after a change, on the
same machine. It is not part of the pre-commit hook; the cost test (tests/test_cost.py) is.
"""

import json
import os
import sqlite3
import statistics
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.repository import ActorRepository
from orylunex.app import create_app
from orylunex.core.text import search_key

os.environ["ORYLUNEX_BACKUPS_KEPT"] = "0"  # no copy of the database beside the timed calls
os.environ.setdefault("ORYLUNEX_SLOW_REQUEST_MS", "60000")  # the log would print every timed call
BUDGET = Path(__file__).parents[2] / "apps" / "server" / "bench-budget.json"
NOW = "2026-12-01T09:00:00+00:00"
LOCAL = "http://localhost"  # a host name the app answers to (config.allowed_hosts)


NAME, PASSWORD = "bench", "only for this temp database"
KEY_HEADER = "X-Orylunex-Key"


@contextmanager
def signed_in(app: FastAPI) -> Iterator[TestClient]:
    """The app served to its admin, who signs in as the web UI does; set up first on a new database."""
    with TestClient(app, base_url=LOCAL) as client:
        accounts = AccountService(AccountRepository(app.state.db), ActorRepository(app.state.db))
        if not accounts.is_set_up():
            accounts.setup(NAME, PASSWORD)
        answer = client.post("/api/session", json={"name": NAME, "password": PASSWORD})
        client.headers[KEY_HEADER] = answer.raise_for_status().json()["key"]
        yield client


PROSE = (
    "The importer reads each file once, checks its header against the list of known columns, and keeps the lines it"
    " cannot read in a report for the person who sent it.\n\nWhat done means: a file of ten thousand lines is read in"
    " under a minute, a wrong line never stops the ones after it, and the same file sent twice changes nothing.\n\n"
)
RARE = "pelican"  # a word of the descriptions of one task in 100: a search for it reads the text of every other
AGENTS = 3
EVENTS_PER_TASK = 10
HISTORY = timedelta(days=90)


def description(i: int) -> str:
    """The text of task `i`: its length goes evenly from 200 characters to 3 KB, and is 20 KB for one task in 50."""
    length = 20_000 if i % 50 == 0 else 200 + (i * 7919) % 2800
    step = "- [ ] step" if i % 2 else "- [x] step"
    text = f"{step}\n\n" + (PROSE * (length // len(PROSE) + 1))[:length]
    return f"{text} {RARE}" if i % 100 == 1 else text


def history(tasks: list[int], person: int, agents: list[tuple[int, str]]) -> Iterator[tuple[object, ...]]:
    """The events of `tasks`, oldest first: every task gets its first one, then every task its second, so the events of
    one task lie far apart, as those of a task worked on for weeks do."""
    count = len(tasks) * EVENTS_PER_TASK
    start, step = datetime.now(UTC) - HISTORY, HISTORY / count
    for k in range(count):
        task, turn = tasks[k % len(tasks)], k // len(tasks)
        agent, name = agents[task % len(agents)]
        kind, changes = "updated", {}
        if turn == 0:
            kind, changes = "created", {"title": f"Task {task} report"}
        elif turn % 3 == 1:
            kind, changes = "commented", {"body": PROSE[:200]}
        elif turn == 2:
            changes = {"assignee": {"from": None, "to": {"id": agent, "name": name, "kind": "agent"}}}
        elif turn % 3 == 2:
            changes = {"status": {"from": "open", "to": "in_progress"}}
        else:
            changes = {"priority": {"from": "low", "to": "medium"}}
        yield task, kind, json.dumps(changes), (start + k * step).isoformat(), agent if turn % 2 else person


def seed(folder: Path, n: int) -> dict[str, int]:
    static = folder / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    ids: dict[str, int] = {}
    with signed_in(create_app(folder / "b.db", static_dir=static, files_dir=folder / "files")) as c:
        projects = [c.post("/api/projects", json={"name": f"P{i}"}).json()["id"] for i in range(10)]
        rule = {"trigger": "after_completion", "frequency": "daily", "starts_on": "2026-12-01"}
        ids["schedule"] = c.post("/api/schedules", json={"title": "Daily", "rule": rule}).json()["id"]
        for i in range(AGENTS):
            made = c.post("/api/agents", headers={"X-Requested-With": "bench"}, json={"name": f"agent-{i}"})
            made.raise_for_status()
    ids["project"] = projects[0]
    conn = sqlite3.connect(folder / "b.db", isolation_level=None)
    conn.execute("BEGIN")
    person = conn.execute("SELECT MIN(id) FROM actors WHERE kind = 'human'").fetchone()[0]
    agents = conn.execute("SELECT id, name FROM actors WHERE kind = 'agent' ORDER BY id").fetchall()
    conn.executemany(  # as a PM makes them; a person gives no such role
        "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (?, ?, 'teammate')",
        [(agent, project) for agent, _ in agents for project in projects],
    )
    conn.executemany(
        # With the keys the app writes with a text (contents.repository).
        "INSERT INTO contents (id, kind, title, description, tags, created_at, search_text, title_key)"
        " VALUES (?, 'task', ?, ?, ?, ?, ?, ?)",
        (
            (
                f"bulk{i}",
                title,
                text,
                '["web"]' if i % 3 else "[]",
                NOW,
                f"{search_key(title)}\n{search_key(text)}",
                key,
            )
            for i in range(1, n + 1)
            for title, text in [(f"Task {i} report", description(i))]
            for key in [title.casefold()]
        ),
    )
    conn.execute(
        "INSERT INTO content_tags (tag_key, content_id)"
        " SELECT 'web', id FROM contents WHERE id LIKE 'bulk%' AND tags = '[\"web\"]'"
    )
    conn.execute(
        "INSERT INTO tasks (type, project_id, content_id, start_date, due, created_at, updated_at)"
        " SELECT 'normal', ?1 + CAST(substr(id, 5) AS INTEGER) % 10, id,"
        " '2027-0' || (1 + substr(id, 5) % 9) || '-01', '2027-0' || (1 + substr(id, 5) % 9) || '-15', ?2, ?2"
        " FROM contents WHERE id LIKE 'bulk%'",
        (projects[0], NOW),
    )
    tasks = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE content_id LIKE 'bulk%' ORDER BY id")]
    conn.executemany(
        "UPDATE tasks SET status = 'in_progress', assignee_id = ? WHERE id = ?",
        [(agents[k % len(agents)][0], task) for k, task in enumerate(tasks[::10])],
    )
    conn.executemany(
        "INSERT INTO attachments (task_id, filename, content_type, size, sha256, storage_key, created_at)"
        " VALUES (?, 'notes.txt', 'text/plain', 1000, ?, ?, ?)",
        [(task, f"{task:064x}", f"{task:032x}", NOW) for task in tasks[::10]],
    )
    conn.execute(
        "INSERT INTO task_dependencies (task_id, blocked_by_id, created_at)"
        " SELECT t.id, t.id - 1, ? FROM tasks t WHERE t.content_id LIKE 'bulk%' AND t.id % 4 = 0"
        " AND EXISTS (SELECT 1 FROM tasks b WHERE b.id = t.id - 1 AND b.content_id LIKE 'bulk%')",
        (NOW,),
    )
    content_id = conn.execute("SELECT content_id FROM schedules WHERE id = ?", (ids["schedule"],)).fetchone()[0]
    conn.execute(
        "WITH RECURSIVE seq(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM seq WHERE i < ?)"
        " INSERT INTO tasks (type, content_id, status, completed_at, due, schedule_id, run_no, created_at, updated_at)"
        " SELECT 'schedule', ?, 'done', ?, date('2010-01-01', '+' || i || ' days'), ?, 1000 + i, ?, ? FROM seq",
        (max(3 * n // 10, 1), content_id, NOW, ids["schedule"], NOW, NOW),
    )
    # Home, where those runs are, holds near a quarter of the events of the org: its feed sorts all of them.
    runs = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE schedule_id = ? ORDER BY id", (ids["schedule"],))]
    conn.executemany(
        "INSERT INTO events (task_id, type, changes, created_at, actor_id) VALUES (?, ?, ?, ?, ?)",
        history(tasks + runs, person, agents),
    )
    ids["task"] = conn.execute("SELECT id FROM tasks WHERE content_id = 'bulk' || ?", (n // 2 or 1,)).fetchone()[0]
    conn.execute("COMMIT")
    conn.close()
    return ids


def timed(call: Callable[[], object], repeat: int) -> float:
    call()  # warm-up
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        response = call()
        times.append((time.perf_counter() - start) * 1000)
        if response.status_code >= 300:
            raise RuntimeError(f"{response.status_code}: {response.text[:300]}")
    return statistics.median(times)


def run(n: int) -> dict[str, float]:
    with tempfile.TemporaryDirectory(prefix="orylunex-bench-") as tmp:
        return measure(Path(tmp), n)


def measure(folder: Path, n: int) -> dict[str, float]:
    ids = seed(folder, n)
    results: dict[str, float] = {}
    app = create_app(folder / "b.db", static_dir=folder / "static", files_dir=folder / "files")
    with signed_in(app) as c:
        reads = {
            "GET /tasks?limit=200": "/api/tasks?limit=200",
            "GET /tasks?project=P&limit=200": f"/api/tasks?project={ids['project']}&limit=200",
            "GET /tasks?q=report&limit=200": "/api/tasks?q=report&limit=200",
            f"GET /tasks?q={RARE}&limit=200": f"/api/tasks?q={RARE}&limit=200",
            "GET /tasks?sort=title&limit=200": "/api/tasks?sort=title&limit=200",
            "GET /tasks?tag=web&limit=200": "/api/tasks?tag=web&limit=200",
            "GET /tasks/{id}": f"/api/tasks/{ids['task']}",
            "GET /tags": "/api/tags",
            "GET /stats": "/api/stats",
            "GET /projects": "/api/projects",
            "GET /timeline?project=P": f"/api/timeline?project={ids['project']}",
            "GET /timeline": "/api/timeline",
            "GET /team": "/api/team",
            "GET /team?project=P": f"/api/team?project={ids['project']}",
            "GET /activity?limit=50": "/api/activity?limit=50",
            "GET /activity?project=P&limit=50": f"/api/activity?project={ids['project']}&limit=50",
            "GET /activity?project=none&limit=50": "/api/activity?project=none&limit=50",
            "GET /schedules": "/api/schedules",
            "GET /schedules/{id}": f"/api/schedules/{ids['schedule']}",
            "GET /trash": "/api/trash",
        }
        for label, path in reads.items():
            results[label] = timed(lambda path=path: c.get(path), repeat=7)
        version = {"v": c.get(f"/api/tasks/{ids['task']}").json()["version"]}

        def patch():
            response = c.patch(
                f"/api/tasks/{ids['task']}", json={"title": f"T {time.perf_counter()}", "version": version["v"]}
            )
            version["v"] = response.json()["version"]
            return response

        results["PATCH /tasks/{id}"] = timed(patch, repeat=15)
        results["POST /tasks"] = timed(lambda: c.post("/api/tasks", json={"title": "New"}), repeat=15)
        made = c.post(
            "/api/agents",
            headers={"X-Requested-With": "bench"},
            json={"name": "bench-bot", "projects": [{"project_id": ids["project"], "role": "pm"}]},
        ).json()
    results |= run_agent(folder, ids, made["agent"]["id"], made["token"])
    return results


class Answer:
    """A tool's answer, as `timed` reads a response."""

    status_code = 200


def run_agent(folder: Path, ids: dict[str, int], public_id: str, token: str) -> dict[str, float]:
    """The tools of an agent of the first project, through the gateway that `orylunex mcp` builds."""
    from orylunex.assistant.gateway import AgentGateway, Credentials
    from orylunex.assistant.policy import StdioPolicy
    from orylunex.cli import agent_features

    gateway = AgentGateway(StdioPolicy(folder / "b.db"), 200, agent_features(folder / "files"))
    credentials = Credentials(public_id, token)
    calls = {
        "agent overview": ("overview", {}),
        "agent find_tasks": ("find_tasks", {"limit": 50}),
        "agent find_tasks text=report": ("find_tasks", {"text": "report", "limit": 50}),
        "agent get_task": ("get_task", {"id": ids["task"]}),
        "agent get_plan": ("get_plan", {"project": "P0"}),
        "agent project_health": ("project_health", {"project": "P0"}),
        "agent my_work": ("my_work", {}),
        "agent has_work": (
            "has_work",
            {},
        ),  # after my_work, which marks all of it seen: nothing is new, the usual answer
    }

    def call(tool: str, arguments: dict[str, object]) -> Answer:
        gateway.session(credentials).call(tool, arguments)
        return Answer()

    try:
        return {label: timed(lambda c=c: call(*c), repeat=7) for label, c in calls.items()}
    finally:
        gateway.close()


def main(argv: list[str]) -> int:
    n = int(next((a for a in argv if not a.startswith("-")), "10000"))
    results = run(n)
    budget = json.loads(BUDGET.read_text())
    limits = budget["milliseconds"] if n == budget["tasks"] else {}
    over = {label: ms for label, ms in results.items() if label in limits and ms > limits[label]}
    if "--json" in argv:
        print(json.dumps({"tasks": n, "milliseconds": results, "over_budget": sorted(over)}, indent=2))
    else:
        if n != budget["tasks"]:
            print(f"(budgets are for {budget['tasks']} tasks; none checked at {n})")
        for label, ms in results.items():
            limit = limits.get(label)
            mark = "" if limit is None else f"  budget {limit:6.0f} ms" + ("  OVER" if label in over else "")
            print(f"{n:>6} | {label:<34} | {ms:7.1f} ms{mark}")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
