"""What a runner asks, against `orylunex mcp --transport http` in a process of its own, while this one writes in the
same file as the web app does."""

import itertools
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import date
from types import SimpleNamespace

import pytest

from orylunex.actors.models import actor_ref
from orylunex.actors.roster import Wanted
from orylunex.assistant import watch
from orylunex.core.db import Database
from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError
from orylunex.runner.team import Lead
from orylunex.services import build_services

TALK = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def world(tmp_path):
    path = tmp_path / "o.db"
    db = Database(path)
    services = build_services(db, tmp_path / "files")
    project = services.projects.add("Web", color="blue", code="WEB")
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "orylunex.cli", "--db", str(path), "mcp", "--transport", "http", "--port", str(port)],
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"

    def agent(name="pm", projects=None):
        """The PM of WEB, or of `projects` (ids)."""
        led = [project.id] if projects is None else projects
        made = services.actors.add_agent(name, dict.fromkeys(led, "pm"))
        client = Client(url, Lead(made.actor.public_id, made.token, "opus"))
        client.actor = made.actor
        return client

    def add(title, **fields):
        return services.tasks.add(title, **{"project_id": project.id, **fields})

    def mates(*names):
        """The teammates of the project, as its PM makes them."""
        wanted = [Wanted(None, n, None, "Codes", "sonnet") for n in names]
        return services.roster.set_team(project.id, wanted).team

    made = SimpleNamespace(db=db, services=services, project=project, agent=agent, add=add, server=server, url=url)
    made.mates = mates
    end = time.monotonic() + 20
    while time.monotonic() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield made
    server.kill()
    server.wait()
    db.close()


def test_nginx_is_told_to_pass_each_ring_on(world):
    """It would fill a buffer first, and the runner gives up a stream that stays silent."""
    dev = world.agent("dev-bot")
    with dev._open("/agent/events", {"project": "WEB", "after": ""}, 10) as stream:
        assert stream.headers["X-Accel-Buffering"] == "no"


def listen(client, after, project="WEB"):
    """The rings, in a queue; then how the stream ended."""
    heard = queue.Queue()

    def follow():
        try:
            for cursor in client.rings(project, after):
                heard.put(cursor)
            heard.put("end")
        except (RefusedError, NotFoundError, UnavailableError) as exc:
            heard.put(type(exc).__name__)

    threading.Thread(target=follow, daemon=True).start()
    return heard


def quiet(heard, seconds=1.6):
    with pytest.raises(queue.Empty):
        heard.get(timeout=seconds)


def test_a_write_of_the_web_app_rings_and_what_changes_nothing_does_not(world):
    pm = world.agent("pm")
    (ann,) = world.mates("ann")
    task = world.add("Build", assignee_id=ann.id)
    before = pm.ready("WEB")
    assert [t["id"] for t in before["team"]["teammates"][0]["tasks"]] == [task.id]
    heard = listen(pm, before["cursor"])
    quiet(heard)
    pm.session(TALK, {"project": "WEB", "actor": ann.id, "task": task.id, "step": "work", "state": "running"})
    quiet(heard)
    began = time.monotonic()
    world.services.comments.add(task.id, "Use blue")
    assert heard.get(timeout=5) == pm.ready("WEB")["cursor"] != before["cursor"]
    assert time.monotonic() - began < 2.5
    world.services.projects.set_agents_paused(world.project.id, True)
    assert heard.get(timeout=5) == pm.ready("WEB")["cursor"]
    assert listen(pm, "0" * 12).get(timeout=5)  # changed between the two requests


def test_a_stream_ends_with_its_agent_and_gives_way_to_a_new_one(world):
    dev, idle = world.agent("dev"), world.agent("idle", projects=[])
    first = listen(dev, dev.ready("WEB")["cursor"])
    quiet(first, 1.2)
    second = listen(dev, dev.ready("WEB")["cursor"])
    assert first.get(timeout=5) == "end"
    assert listen(idle, "").get(timeout=5) == "NotFoundError"
    wrong = Client(world.url, Lead(dev.actor.public_id, "oryl_wrong", "opus"))
    assert listen(wrong, "").get(timeout=5) == "RefusedError"
    world.services.actors.set_disabled(dev.actor.public_id, True)
    assert second.get(timeout=5) == "end"
    world.services.actors.set_access(dev.actor.public_id, projects={})
    other = world.agent("other")
    third = listen(other, other.ready("WEB")["cursor"])
    quiet(third, 1.2)
    world.services.actors.set_access(other.actor.public_id, projects={})
    assert third.get(timeout=5) == "end"  # it has nothing to start there any more


def test_the_server_stops_with_streams_open(world):
    dev = world.agent("dev")
    heard = listen(dev, dev.ready("WEB")["cursor"])
    quiet(heard, 1.2)
    began = time.monotonic()
    world.server.send_signal(signal.SIGTERM)
    world.server.wait(10)
    assert time.monotonic() - began < 3
    assert heard.get(timeout=5) in ("end", "UnavailableError")
    with pytest.raises(UnavailableError):
        dev.ready("WEB")


def test_notes_are_what_people_wrote_since(world):
    pm, dev = world.agent("pm"), world.agent("dev", projects=[])
    (ann,) = world.mates("ann")
    task = world.add("Build", assignee_id=ann.id)

    def turn():
        return pm.ready("WEB")["team"]["teammates"][0]["tasks"][0]["turn"]

    before = turn()
    text = 'Use "blue",\nnot red 🎨'
    event = world.services.comments.add(task.id, text)
    as_dev = build_services(world.db, world.db._path.parent / "files", via="assistant", actor=actor_ref(dev.actor))
    as_dev.comments.add(task.id, "Another agent's")
    (note,) = pm.notes(task.id, before)
    assert (note["event"], note["text"], note["by_a_person"]) == (event.id, text, True)
    assert turn() == event.id
    assert pm.notes(task.id, event.id) == []
    with pytest.raises(NotFoundError):
        dev.notes(task.id, 0)


SHA = "a" * 40


def test_a_session_from_its_start_to_its_code(world):
    pm = world.agent("pm")
    (ann,) = world.mates("ann")
    goal = world.add("Beta", type="milestone", due=date(2027, 3, 1))
    task = world.add("Build", assignee_id=ann.id)
    world.services.dependencies.add(goal.id, task.id)
    opened = pm.open_session("WEB", "work", ann.id, task.id)
    assert opened.agent == world.services.actors.get(ann.id).public_id and f"Task {task.id} is yours" in opened.text
    assert pm.open_session("WEB", "lead", pm.actor.id, None).text.startswith("You lead project WEB")
    pm.renew(opened.number)
    assert pm.ready("WEB")["team"]["unreported"] == [task.id]
    with pytest.raises(NotFoundError):  # its token is no runner's
        Client(world.url, Lead(opened.agent, opened.token, "opus")).ready("WEB")
    pm.end_session(opened.number)
    with pytest.raises(NotFoundError):
        pm.renew(opened.number)
    pm.code(task.id, SHA)
    world.services.tasks.update(task.id, assignee_id=pm.actor.id)
    assert pm.ready("WEB")["team"]["unreported"] == []
    with pytest.raises(NotFoundError):
        pm.begin_merge(999)
    with pytest.raises(NotFoundError):  # not closed
        pm.unmerged(task.id, SHA)
    world.services.tasks.complete(task.id)
    pm.unmerged(task.id, SHA)
    assert "are not merged" in str(world.services.comments.newest(task.id, 1)[0][0])


def test_a_paused_project_opens_no_session(world):
    pm = world.agent("pm")
    (ann,) = world.mates("ann")
    task = world.add("Build", assignee_id=ann.id)
    world.services.projects.set_agents_paused(world.project.id, True)
    with pytest.raises(PausedError):
        pm.open_session("WEB", "work", ann.id, task.id)


def shown(world):
    return [(s.actor_id, s.task_id, s.step, s.state) for s, _, _ in world.services.team.shown_sessions()]


def test_what_sessions_do_is_kept_and_only_from_their_pm(world):
    pm, dev = world.agent("pm"), world.agent("dev", projects=[])
    ann, bob = world.mates("ann", "bob")
    task = world.add("Build", assignee_id=ann.id)

    def say(client, talk, state, actor=ann.id, task_id=task.id, step="work"):
        about = {"project": "WEB", "actor": actor, "task": task_id, "step": step, "state": state}
        client.session(talk, about)

    say(pm, TALK, "running")
    assert shown(world) == [(ann.id, task.id, "work", "running")]
    assert next(p.state for p in world.services.team.presence() if p.actor_id == ann.id) == "working"
    say(dev, TALK, "ended")  # not its to say: nothing happens
    assert shown(world) == [(ann.id, task.id, "work", "running")]
    newer = TALK.replace("1", "2")
    say(pm, newer, "running")
    say(pm, TALK, "ended")  # the late end of the older one
    assert shown(world) == [(ann.id, task.id, "work", "running")]
    say(pm, newer, "stuck")
    assert shown(world) == [(ann.id, task.id, "work", "stuck")]
    for n in range(3):
        say(pm, TALK.replace("1", str(3 + n)), "stuck", pm.actor.id, None, "lead")
    assert len(world.db.query("SELECT 1 FROM agent_sessions WHERE task_id IS NULL")) == 1
    world.services.tasks.update(task.id, assignee_id=bob.id)
    assert shown(world) == [(pm.actor.id, None, "lead", "stuck")]
    say(pm, newer, "ended")  # after its hand-over
    assert world.db.query("SELECT state FROM agent_sessions WHERE id = ?", (newer,))[0][0] == "ended"


def test_a_stuck_task_of_the_pm_is_kept_and_it_works_on_none(world):
    pm = world.agent("pm")
    task = world.add("Build", assignee_id=pm.actor.id)
    about = {"project": "WEB", "actor": pm.actor.id, "task": task.id, "step": "work"}
    pm.session(TALK, about | {"state": "running"})
    assert shown(world) == []
    pm.session(TALK, about | {"state": "stuck", "steps": [{"at": 1_790_000_000, "state": "failed", "text": "Why"}]})
    assert shown(world) == [(pm.actor.id, task.id, "work", "stuck")]
    assert [(t.id, t.reason) for t in world.services.team.sessions.stuck()] == [(task.id, "Why")]


def test_a_stuck_task_is_not_lost_while_the_file_is_busy(world):
    """It is said once: Orylunex waits for the file, or refuses it so that the runner says it again."""
    pm = world.agent("pm")
    task = world.add("Build", assignee_id=pm.actor.id)
    about = {"project": "WEB", "actor": pm.actor.id, "task": task.id, "step": "work", "state": "stuck"}
    with world.db.transaction():
        ends = threading.Thread(target=pm.session, args=(TALK, about))
        ends.start()
        ends.join(1.0)
        assert ends.is_alive()  # longer than the short write of the bookkeeping waits
    ends.join(10)
    assert [t.id for t in world.services.team.sessions.stuck()] == [task.id]


def test_the_steps_of_a_session_are_kept_until_it_ends(world):
    pm = world.agent("pm")
    (ann,) = world.mates("ann")
    task = world.add("Build", assignee_id=ann.id)
    about = {"project": "WEB", "actor": ann.id, "task": task.id, "step": "work"}
    team = world.services.team

    def texts():
        return [(s.state, s.text) for s in team.sessions.steps(TALK)]

    first, second = [{"at": 1_790_000_000 + n, "state": "done", "text": f"$ {n} ẫ"} for n in range(2)]
    pm.session(TALK, about | {"state": "running", "steps": [first]})
    pm.session(TALK, about | {"state": "running", "steps": [first, second]})
    assert texts() == [("done", "$ 0 ẫ"), ("done", "$ 1 ẫ")]
    pm.session(TALK, about | {"state": "stuck"})  # says nothing of them: they stay
    (shown_one, _, _) = team.shown_sessions()[0]
    assert (shown_one.id, shown_one.doing.text) == (TALK, "$ 1 ẫ")
    for wrong in ({"text": ""}, {"text": "x" * 301}, {"state": "maybe"}, {"at": -1}, {"more": 1}):
        pm.session(TALK, about | {"state": "running", "steps": [first | wrong]})  # refused whole
        assert shown(world)[0][3] == "stuck"
    pm.session(TALK, about | {"state": "ended", "steps": [first]})
    assert texts() == []


def test_twenty_streams_slow_no_call(world):
    """Each of the PM of a project of its own; the writes ring them in turn."""
    projects = [world.services.projects.add(f"Shop {n}", code=f"SH{n}") for n in range(20)]
    agents = [world.agent(f"pm-{n}", projects=[p.id]) for n, p in enumerate(projects)]
    for agent, project in zip(agents, projects, strict=True):
        listen(agent, agent.ready(project.code)["cursor"], project.code)
    stop = threading.Event()

    def write():
        for project in itertools.cycle(projects):
            if stop.is_set():
                return
            world.add("Another", project_id=project.id)
            time.sleep(0.05)

    writer = threading.Thread(target=write)
    writer.start()
    try:
        took = []
        for _ in range(40):
            began = time.monotonic()
            agents[0].ready("SH0")
            took.append(time.monotonic() - began)
            time.sleep(0.03)
    finally:
        stop.set()
        writer.join()
    assert sorted(took)[len(took) // 2] < 0.1
    assert watch.MAX_STREAMS >= 20
