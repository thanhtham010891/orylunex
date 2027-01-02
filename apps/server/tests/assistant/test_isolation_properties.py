"""Isolation as properties: Hypothesis makes an org (projects with codes, an agent the PM of some of them and a teammate
in others, which it reaches in a session on a task there only, tasks in Home and in projects, dependencies and mentions
across projects, history with renames, a project deleted and tasks restored into Home, questions of the agent) and a
sequence of tool calls with ids and codes drawn from every project. Invariants, for every call:

1. no answer or error carries a task id, code, name or title of a project the agent is not a member of, or of Home,
   beyond the counts of blockers elsewhere (a refusal may say back the code the agent gave: an unused code gets the
   same);
2. a call naming an outside task fails exactly like the same call naming an id nobody ever had;
3. no call changes anything of a task outside the agent's projects.

Task ids start at 1001, so that an id in a text is never another number of it (a version, a count)."""

import json
import re
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from assistant_support import SameDatabase, executor_of, features_of
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_isolation import task_ids_in

from orylunex.actors.models import actor_ref
from orylunex.assistant.errors import ToolError
from orylunex.assistant.gateway import AgentGateway, Credentials
from orylunex.core.db import Database
from orylunex.core.errors import ConflictError
from orylunex.services import build_services

FIRST_TASK = 1001
NEVER = 1999  # as wide as the ids of the tasks: a text naming it is as long
UNUSED_CODE = "QQ"
CODES = ["AA", "BB", "CC", "DD"]
NAMES = {"AA": "Alder", "BB": "Birch", "CC": "Cedar", "DD": "Dogwood"}
ROLES = ["none", "teammate", "pm"]
NEW_TEAMMATE = {"name": "zoe", "about": "Works", "model": "sonnet"}

NEW_MILESTONE = {"title": "Goal", "type": "milestone", "due": "2026-12-23"}


class Clock:
    def __call__(self):
        return datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@dataclass
class World:
    db: Database
    call: Any
    members: dict[str, str]  # code -> role, of what it reaches: a PM's projects, or the one of its session
    project_ids: dict[str, int]
    tasks: list[int]
    titles: dict[int, set[str]] = field(default_factory=dict)  # every title a task had

    def inside(self) -> set[int]:
        """The tasks of the agent's projects, those in the trash included (it trashes some)."""
        ids = tuple(self.project_ids[c] for c in self.members)
        rows = self.db.query(f"SELECT id FROM tasks WHERE project_id IN ({','.join('?' * len(ids))})", ids)
        return {r["id"] for r in rows}

    def outside(self) -> set[int]:
        return set(self.tasks) - self.inside()

    def leaks(self) -> re.Pattern[str]:
        """The words that name something outside: the titles of outside tasks, the codes and names of the projects
        the agent is not a member of."""
        words = {t for task in self.outside() for t in self.titles[task]}
        words |= {c for c in CODES if c in self.project_ids and c not in self.members}
        words |= {NAMES[c] for c in self.project_ids if c not in self.members}
        return re.compile(r"\b(" + "|".join(sorted(words)) + r")\b")

    def outside_rows(self) -> list[Any]:
        """Everything a write could change of the outside tasks."""
        ids = tuple(sorted(self.outside()))
        marks = ",".join("?" * len(ids))
        queries = [
            f"SELECT t.*, c.title, c.description, c.tags FROM tasks t JOIN contents c ON c.id = t.content_id"
            f" WHERE t.id IN ({marks}) ORDER BY t.id",
            f"SELECT * FROM events WHERE task_id IN ({marks}) ORDER BY id",
            f"SELECT * FROM task_dependencies WHERE task_id IN ({marks}) OR blocked_by_id IN ({marks})"
            " ORDER BY task_id, blocked_by_id",
            f"SELECT * FROM questions WHERE task_id IN ({marks}) ORDER BY id",
            f"SELECT * FROM attachments WHERE task_id IN ({marks}) ORDER BY id",
        ]
        rows = []
        for sql in queries:
            params = ids * sql.count(f"IN ({marks})")
            rows.append([tuple(r) for r in self.db.query(sql, params)])
        return rows


@st.composite
def worlds(draw, files: Path) -> World:
    clock = Clock()
    db = Database(":memory:")
    base = build_services(db, files, clock=clock)
    db.query("INSERT INTO sqlite_sequence (name, seq) VALUES ('tasks', ?)", (FIRST_TASK - 1,))
    codes = CODES[: draw(st.integers(2, 4))]
    roles = {code: draw(st.sampled_from(ROLES)) for code in codes}
    if all(role != "none" for role in roles.values()):
        roles[codes[-1]] = "none"  # something outside, always
    projects = {code: base.projects.add(f"{NAMES[code]} work", color="blue", code=code).id for code in codes}
    led = {code: "pm" for code, role in roles.items() if role == "pm"}
    helped = [code for code, role in roles.items() if role == "teammate"]
    at = draw(st.sampled_from([None, *helped]))  # the project of its session; None: its own token
    members = led if at is None else {at: "teammate"}
    made = base.actors.add_agent("prop-bot", {projects[code]: "pm" for code in led})
    for code in helped:
        db.query(
            "INSERT INTO actor_projects (actor_id, project_id, role) VALUES (?, ?, 'teammate')",
            (made.actor.id, projects[code]),
        )
    outside_codes = [c for c in codes if roles[c] == "none"]
    other = base.actors.add_agent("other-bot", {projects[c]: "pm" for c in codes if c not in led}).actor
    agent = made.actor
    world = World(db, None, members, projects, [])

    for n in range(draw(st.integers(3, 9))):
        where = draw(st.sampled_from([None, *codes]))
        title = f"Tq{n:02d}x"
        mentioned = draw(st.lists(st.sampled_from(world.tasks), max_size=2)) if world.tasks else []
        task = base.tasks.add(
            title,
            project_id=None if where is None else projects[where],
            description=" ".join(f"See #{m}" for m in mentioned),
            assignee_id=draw(st.sampled_from([None, agent.id, other.id])),
            start_date=date(2026, 12, 14),
            due=date(2026, 12, 18),
        )
        world.tasks.append(task.id)
        world.titles[task.id] = {title}
    if at is not None:
        own = base.tasks.add("Tq99x", project_id=projects[at], assignee_id=agent.id)
        world.tasks.append(own.id)
        world.titles[own.id] = {"Tq99x"}
    for task, blocker in draw(st.lists(st.tuples(*[st.sampled_from(world.tasks)] * 2), max_size=6)):
        with suppress(ValueError, ConflictError):  # a cycle, a task waiting for itself, a link made twice
            base.dependencies.add(task, blocker)
    for task in draw(st.lists(st.sampled_from(world.tasks), max_size=3, unique=True)):
        renamed = f"{next(iter(world.titles[task]))}r"
        base.tasks.update(task, title=renamed)
        world.titles[task].add(renamed)
    home = [t for t in world.tasks if db.query("SELECT project_id FROM tasks WHERE id = ?", (t,))[0][0] is None]
    if home and members and draw(st.booleans()):
        # The person files a task of Home into one of the agent's projects: its history from Home comes with it.
        filed = draw(st.sampled_from(home))
        base.tasks.update(filed, project_id=projects[draw(st.sampled_from(sorted(members)))])
    as_agent = build_services(db, files, clock=clock, via="assistant", actor=actor_ref(agent))
    for task in draw(st.lists(st.sampled_from(world.tasks), max_size=3, unique=True)):
        as_agent.questions.ask(task, f"About {sorted(world.titles[task])[0]}?")
    if draw(st.booleans()) and len(outside_codes) > 1:
        # A project deleted: its tasks go to the trash, and those restored land in Home.
        gone = outside_codes[-1]
        base.projects.delete(projects[gone])
        del projects[gone]
        trashed = [r["id"] for r in db.query("SELECT id FROM tasks WHERE deleted_at IS NOT NULL ORDER BY id")]
        for task in draw(st.lists(st.sampled_from(trashed), unique=True)) if trashed else []:
            base.tasks.restore(task)

    def features(database, actor):
        executor = executor_of(database, files, clock)
        return features_of(
            build_services(database, files, clock=clock, via="assistant", actor=actor_ref(actor), executor=executor)
        )

    gateway = AgentGateway(SameDatabase(db), 1000, features, clock)
    token = made.token
    if at is not None:
        _, token = base.callers.open(other.id, agent.id, projects[at], "work", own.id)
    credentials = Credentials(agent.public_id, token)

    def call(tool, arguments):
        try:
            return False, gateway.session(credentials).call(tool, arguments)
        except ToolError as refused:
            return True, str(refused)

    world.call = call
    return world


def version(world: World, task: int) -> int:
    rows = world.db.query("SELECT version FROM tasks WHERE id = ?", (task,))
    return rows[0]["version"] if rows else 1


def calls(world: World):
    """A tool call, its arguments drawn from every project: (tool, function of a task id to the arguments, task id)."""
    task = st.sampled_from([*world.tasks, NEVER])
    code = st.sampled_from([*world.project_ids, UNUSED_CODE])
    shapes = {
        "get_task": lambda t: {"id": t},
        "claim_task": lambda t: {"id": t, "version": version(world, t)},
        "add_comment": lambda t: {"id": t, "body": "Seen"},
        "ask_human": lambda t: {"id": t, "question": "Why?"},
        "update_tasks": lambda t: {"tasks": [{"id": t, "version": version(world, t), "priority": "high"}]},
        "trash_tasks": lambda t: {"tasks": [{"id": t, "version": version(world, t)}]},
        "shift_followers": lambda t: {"task": t, "old_date": "2026-12-18", "new_date": "2026-12-21", "dry_run": True},
        "attach_text": lambda t: {"id": t, "filename": "n.txt", "content": "x"},
    }
    by_task = st.tuples(st.sampled_from(sorted(shapes)), task).map(lambda c: (c[0], shapes[c[0]], c[1]))
    linked = st.tuples(task, task).map(
        lambda pair: ("link_tasks", lambda t, other=pair[1]: {"add": [{"task": t, "blocked_by": other}]}, pair[0])
    )
    by_code = code.flatmap(
        lambda c: st.sampled_from(
            [
                ("get_plan", lambda _t, c=c: {"project": c}, None),
                ("find_tasks", lambda _t, c=c: {"projects": [c], "status": "all"}, None),
                ("my_work", lambda _t, c=c: {"projects": [c]}, None),
                ("recent_activity", lambda _t, c=c: {"projects": [c], "hours": 48}, None),
                ("create_tasks", lambda _t, c=c: {"project": c, "tasks": [{"title": "New"}]}, None),
                ("create_tasks", lambda _t, c=c: {"project": c, "tasks": [NEW_MILESTONE], "why": "A goal"}, None),
                ("get_proposal", lambda _t: {"id": 1}, None),
                ("set_team", lambda _t, c=c: {"project": c, "team": [NEW_TEAMMATE]}, None),
                ("set_team", lambda _t, c=c: {"project": c, "team": []}, None),
                ("write_page", lambda _t, c=c: {"project": c, "title": "New"}, None),
                ("set_brief", lambda _t, c=c: {"project": c, "brief": "New", "why": "Told so"}, None),
                (
                    "create_plan",
                    lambda _t, c=c: {"project": c, "tasks": [{"ref": "r", "title": "P"}], "dry_run": True},
                    None,
                ),
            ]
        )
    )
    plain = st.sampled_from(
        [
            ("overview", lambda _t: {}, None),
            ("find_tasks", lambda _t: {"status": "all"}, None),
            ("my_work", lambda _t: {}, None),
            ("recent_activity", lambda _t: {"hours": 48}, None),
        ]
    )
    return st.one_of(by_task, linked, by_code, plain)


def check_answer(world: World, tool: str, arguments: dict[str, Any], error: bool, text: str) -> None:
    said = (tool, arguments, text[:400])
    unechoed = re.sub(r"Project [A-Za-z0-9-]+ not found", "Project ? not found", text) if error else text
    assert not world.leaks().search(unechoed), said
    if not error:
        assert not set(task_ids_in(json.loads(text))) & world.outside(), said


def same_but_for(first: str, second: str, first_id: int, second_id: int) -> bool:
    return re.sub(rf"\b{first_id}\b", "N", first) == re.sub(rf"\b{second_id}\b", "N", second)


def outside_code(world: World, arguments: dict[str, Any]) -> str | None:
    """The code of a project the agent is not a member of, if the call names one."""
    named = [arguments.get("project"), *(arguments.get("projects") or [])]
    found = [c for c in named if c in world.project_ids and c not in world.members]
    return found[0] if found else None


def with_code(arguments: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    changed: dict[str, Any] = json.loads(json.dumps(arguments).replace(f'"{old}"', f'"{new}"'))
    return changed


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(st.data())
def test_nothing_outside_is_seen_named_or_changed(data):
    with tempfile.TemporaryDirectory() as folder:
        world = data.draw(worlds(Path(folder)))
        try:
            for tool, arguments_for, task in data.draw(st.lists(calls(world), min_size=1, max_size=12)):
                outside = world.outside()
                before = world.outside_rows()
                arguments = arguments_for(task)
                error, text = world.call(tool, arguments)
                check_answer(world, tool, arguments, error, text)
                if task in outside:
                    # 2. As an id nobody had: the call failed, so the state is the same for the second one.
                    assert error, (tool, arguments, text)
                    never_error, never_text = world.call(tool, arguments_for(NEVER))
                    assert never_error and same_but_for(text, never_text, task, NEVER), (tool, text, never_text)
                code = outside_code(world, arguments)
                if code is not None:
                    # 2'. An outside code fails exactly like a code nobody has, but for the code said back.
                    assert error, (tool, arguments, text)
                    never_error, never_text = world.call(tool, with_code(arguments, code, UNUSED_CODE))
                    assert never_error and text.replace(code, UNUSED_CODE) == never_text, (tool, text, never_text)
                # 3. Nothing outside changed (the outside is the same set: a write cannot move a task out).
                assert world.outside() == outside
                assert world.outside_rows() == before, (tool, arguments)
        finally:
            world.db.close()
