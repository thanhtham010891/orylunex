"""What a runner asks, against `orylunex mcp --transport http` in a process of its own, while this one writes in the
same file as the web app does."""

import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from orylunex.actors.models import actor_ref
from orylunex.assistant import watch
from orylunex.core.db import Database
from orylunex.runner.orbitfile import TeamAgent
from orylunex.runner.server import Client, NotFoundError, RefusedError, UnavailableError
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

    def agent(name, role="developer", projects=None):
        made = services.actors.add_agent(name, {project.id: role} if projects is None else projects)
        client = Client(url, TeamAgent(made.actor.public_id, name, "develop", made.token))
        client.actor = made.actor
        return client

    def add(title, **fields):
        return services.tasks.add(title, **{"project_id": project.id, **fields})

    made = SimpleNamespace(db=db, services=services, project=project, agent=agent, add=add, server=server, url=url)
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


def listen(client, after):
    """The rings, in a queue; then how the stream ended."""
    heard = queue.Queue()

    def follow():
        try:
            for cursor in client.rings("WEB", after):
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
    dev = world.agent("dev")
    task = world.add("Build", assignee_id=dev.actor.id)
    before = dev.ready("WEB")
    assert [t["id"] for t in before["tasks"]] == [task.id]
    heard = listen(dev, before["cursor"])
    quiet(heard)
    other = world.services.projects.add("Other", color="red", code="OTH")
    world.services.tasks.add("Elsewhere", project_id=other.id)
    dev.session(TALK, {"project": "WEB", "task": task.id, "step": "develop", "state": "running"})
    quiet(heard)
    began = time.monotonic()
    world.services.comments.add(task.id, "Use blue")
    assert heard.get(timeout=5) == dev.ready("WEB")["cursor"] != before["cursor"]
    assert time.monotonic() - began < 2.5
    late = listen(world.agent("dev-2"), "0" * 12)  # changed between the two requests
    assert late.get(timeout=5)
    world.services.projects.set_agents_paused(world.project.id, True)
    assert heard.get(timeout=5) == dev.ready("WEB")["cursor"]


def test_a_stream_ends_with_its_agent_and_gives_way_to_a_new_one(world):
    dev, viewer = world.agent("dev"), world.agent("look", "viewer")
    first = listen(dev, dev.ready("WEB")["cursor"])
    quiet(first, 1.2)
    second = listen(dev, dev.ready("WEB")["cursor"])
    assert first.get(timeout=5) == "end"
    assert listen(viewer, "").get(timeout=5) == "NotFoundError"
    wrong = Client(world.url, TeamAgent(dev.actor.public_id, "dev", "develop", "oryl_wrong"))
    assert listen(wrong, "").get(timeout=5) == "RefusedError"
    world.services.actors.set_disabled(dev.actor.public_id, True)
    assert second.get(timeout=5) == "end"
    other = world.agent("other")
    third = listen(other, other.ready("WEB")["cursor"])
    quiet(third, 1.2)
    world.services.actors.set_access(other.actor.public_id, projects={world.project.id: "viewer"})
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
    dev, lead = world.agent("dev"), world.agent("lead")
    task = world.add("Build", assignee_id=dev.actor.id)
    before = dev.ready("WEB")["tasks"][0]["turn"]
    text = 'Use "blue",\nnot red 🎨'
    event = world.services.comments.add(task.id, text)
    as_lead = build_services(world.db, world.db._path.parent / "files", via="assistant", actor=actor_ref(lead.actor))
    as_lead.comments.add(task.id, "Another agent's")
    (note,) = dev.notes(task.id, before)
    assert (note["event"], note["text"], note["by_a_person"]) == (event.id, text, True)
    assert dev.ready("WEB")["tasks"][0]["turn"] == event.id
    assert dev.notes(task.id, event.id) == []
    with pytest.raises(NotFoundError):
        lead.notes(task.id, 0)


def test_the_text_of_a_step(world):
    dev = world.agent("dev")
    task = world.add("Build", assignee_id=dev.actor.id)
    assert f"on task {task.id} of project WEB" in dev.session_text("develop", task=task.id)
    with pytest.raises(NotFoundError):
        dev.session_text("plan", project="WEB")


def shown(world):
    return [(s.actor_id, s.task_id, s.step, s.state) for s, _, _ in world.services.team.shown_sessions()]


def test_what_sessions_do_is_kept_and_only_by_their_agent(world):
    dev, lead, pm = world.agent("dev"), world.agent("lead"), world.agent("pm", "pm")
    task = world.add("Build", assignee_id=dev.actor.id)
    me = dev.actor.id

    def say(client, talk, state, task_id=task.id, step="develop"):
        client.session(talk, {"project": "WEB", "task": task_id, "step": step, "state": state})

    say(dev, TALK, "running")
    assert shown(world) == [(me, task.id, "develop", "running")]
    assert next(p.state for p in world.services.team.presence() if p.actor_id == me) == "working"
    say(lead, TALK, "ended")  # not its own: nothing happens
    assert shown(world) == [(me, task.id, "develop", "running")]
    newer = TALK.replace("1", "2")
    say(dev, newer, "running")
    say(dev, TALK, "ended")  # the late end of the older one
    assert shown(world) == [(me, task.id, "develop", "running")]
    say(dev, newer, "stuck")
    assert shown(world) == [(me, task.id, "develop", "stuck")]
    for n in range(3):
        say(pm, TALK.replace("1", str(3 + n)), "running", None, "plan")
    assert len(world.db.query("SELECT 1 FROM agent_sessions WHERE task_id IS NULL")) == 1
    world.services.tasks.update(task.id, assignee_id=lead.actor.id)
    assert shown(world) == [(pm.actor.id, None, "plan", "running")]
    say(dev, newer, "ended")  # after its hand-over
    assert world.db.query("SELECT state FROM agent_sessions WHERE id = ?", (newer,))[0][0] == "ended"


def test_the_steps_of_a_session_are_kept_until_it_ends(world):
    dev = world.agent("dev")
    task = world.add("Build", assignee_id=dev.actor.id)
    about = {"project": "WEB", "task": task.id, "step": "develop"}
    team = world.services.team

    def texts():
        return [(s.state, s.text) for s in team.sessions.steps(TALK)]

    first, second = [{"at": 1_790_000_000 + n, "state": "done", "text": f"$ {n} ẫ"} for n in range(2)]
    dev.session(TALK, about | {"state": "running", "steps": [first]})
    dev.session(TALK, about | {"state": "running", "steps": [first, second]})
    assert texts() == [("done", "$ 0 ẫ"), ("done", "$ 1 ẫ")]
    dev.session(TALK, about | {"state": "stuck"})  # says nothing of them: they stay
    (shown_one, _, _) = team.shown_sessions()[0]
    assert (shown_one.id, shown_one.doing.text) == (TALK, "$ 1 ẫ")
    for wrong in ({"text": ""}, {"text": "x" * 301}, {"state": "maybe"}, {"at": -1}, {"more": 1}):
        dev.session(TALK, about | {"state": "running", "steps": [first | wrong]})  # refused whole
        assert shown(world)[0][3] == "stuck"
    dev.session(TALK, about | {"state": "ended", "steps": [first]})
    assert texts() == []


def test_twenty_streams_slow_no_call(world):
    agents = [world.agent(f"dev-{n}") for n in range(20)]
    for agent in agents:
        listen(agent, agent.ready("WEB")["cursor"])
    stop = threading.Event()

    def write():
        while not stop.is_set():
            world.add("Another")
            time.sleep(0.05)

    writer = threading.Thread(target=write)
    writer.start()
    try:
        took = []
        for _ in range(40):
            began = time.monotonic()
            agents[0].ready("WEB")
            took.append(time.monotonic() - began)
            time.sleep(0.03)
    finally:
        stop.set()
        writer.join()
    assert sorted(took)[len(took) // 2] < 0.1
    assert watch.MAX_STREAMS >= 20
