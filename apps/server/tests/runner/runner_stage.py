"""A runner with real git, real processes and a fake `claude`; Orylunex is a small world in memory."""

import json
import sys
import time
from pathlib import Path

from runner_world import World

from orylunex.assistant.session_texts import session_text
from orylunex.runner.loop import Runner
from orylunex.runner.owner import Owner
from orylunex.runner.server import RefusedError, UnavailableError
from orylunex.runner.state import Store


class FakeClient:
    """Answers for one agent; a session of the fake `claude` hands over by leaving a file."""

    def __init__(self, agent, world, handed):
        self.agent, self.world, self.handed = agent, world, handed
        self.down = self.refused = self.mute = False
        self.waiting, self.told, self.steps = [], [], []

    def ready(self, _project):
        if self.down:
            raise UnavailableError("down")
        if self.refused:
            raise RefusedError
        for path in self.handed.iterdir():
            path.unlink()
            if path.name == "pm":
                self.world.pm_works()
            elif path.name.endswith("-back"):
                self.world.pass_on(int(path.name.removesuffix("-back")), back=True)
            else:
                self.world.pass_on(int(path.name))
        return self.world.answers()[self.agent]

    def session_text(self, step, *, task=None, project=""):
        return session_text(step, project, task)

    def notes(self, _task, after):
        return [n for n in self.waiting if n["event"] > after]

    def session(self, talk, about):
        self.told.append((talk, about["task"], about["state"]))
        if self.mute:
            raise UnavailableError("no answer")
        for step in about.get("steps", []):
            if (shown := (step["state"], step["text"])) not in self.steps:
                self.steps.append(shown)


class Stage:
    def __init__(self, tmp_path, repo, team, milestones):
        self.folder = tmp_path / "fake"
        (self.folder / "handed").mkdir(parents=True)
        source = Path(__file__).with_name("fake_claude.py").read_text()
        self.claude = self.folder / "claude"
        self.claude.write_text(f"#!{sys.executable}\n{source}")
        self.claude.chmod(0o755)
        self.repo, self.team, self.world = repo, team, World(team, milestones)
        self.said = []
        self.store = Store(tmp_path / "state")
        self.start()

    def start(self):
        state, _ = self.store.load()
        state.base = state.base or self.repo.commit_of("main")
        self.clients = {a.id: FakeClient(a.id, self.world, self.folder / "handed") for a in self.team.agents}
        owner = Owner(state, self.said.append)
        self.runner = Runner(
            self.repo, self.team, self.store, state, owner, claude=str(self.claude), clients=self.clients
        )
        self.state = state

    def plan(self, **steps):
        (self.folder / "plan.json").write_text(json.dumps(steps))

    def calls(self):
        path = self.folder / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def until(self, true, seconds=20):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "\n".join(self.said)
            self.runner.tick()
            time.sleep(0.02)
