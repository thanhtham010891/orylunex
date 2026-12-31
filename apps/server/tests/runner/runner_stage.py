"""A runner with real git, real processes and a fake `claude`; Orylunex is a small world in memory."""

import json
import sys
import time
from pathlib import Path

from runner_world import NUMBERS, World

from orylunex.assistant.session_texts import text_of
from orylunex.runner.loop import Runner
from orylunex.runner.owner import Owner
from orylunex.runner.server import NotFoundError, Opened, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import Store


class Heard(Owner):
    """What the runner says, as a list of lines, and what it asks: answered by the number of the question."""

    def __init__(self, state, said):
        super().__init__(state)
        self.lines, self.asked = said, []

    def say(self, text, *, who="", task=None, bad=False, then=""):
        self.lines.append(": ".join(filter(None, (who, text))) + f". {then}" * bool(then))

    def trace(self, text):
        self.lines.append(text)

    def _ask(self, digest, question, more):
        self.asked.append(digest)

    def answer(self, words):
        """`yes 1`, or `no 1`."""
        word, number = words.split()
        self.decide(self.asked[int(number) - 1], yes=word == "yes")


class FakeClient:
    """Orylunex as the runner of the lead sees it; a session of the fake `claude` hands over by leaving a file."""

    def __init__(self, world, handed):
        self.world, self.handed = world, handed
        self.down = self.refused = self.mute = False
        self.waiting, self.told, self.steps, self.unmerged_said, self.calls = [], [], [], [], []
        self.open, self.renewed, self.number, self.about = {}, [], 0, []

    def _answers(self):
        if self.down:
            raise UnavailableError("down")
        if self.refused:
            raise RefusedError

    def ready(self, _project):
        self._answers()
        for path in self.handed.iterdir():
            path.unlink()
            if path.name == "lead":
                self.world.pm_works()
            else:
                self.world.pass_on(int(path.name))
        return self.world.view()

    def notes(self, _task, after):
        return [n for n in self.waiting if n["event"] > after]

    def session(self, talk, about):
        self.told.append((talk, about["task"], about["state"]))
        self.about = [*self.about, about]
        if self.mute:
            raise UnavailableError("no answer")
        for step in about.get("steps", []):
            if (shown := (step["state"], step["text"])) not in self.steps:
                self.steps.append(shown)

    def open_session(self, project, kind, actor, task):
        self._answers()
        if self.world.paused:
            raise PausedError
        agent = next(a for a, n in NUMBERS.items() if n == actor)
        if task is not None and self.world.tasks.get(task, {}).get("agent") != agent:
            raise NotFoundError("not its task any more")
        self.number += 1
        self.open[self.number] = (kind, task)
        if task is not None:
            self.world.unreported.add(task)
        name = self.world.mates[agent][0] if agent in self.world.mates else "pm"
        return Opened(self.number, agent, f"oryl_s{self.number}", text_of(name, project, task))

    def renew(self, number):
        if number not in self.open:
            raise NotFoundError("ended")
        self.renewed.append(number)

    def end_session(self, number):
        self.open.pop(number, None)

    def code(self, task, commit):
        self._answers()
        self.calls.append(("code", task, commit))
        if task not in self.world.tasks:
            raise NotFoundError("finished")
        self.world.report(task, commit)

    def unmerged(self, task, commit):
        self.unmerged_said.append((task, commit))

    def begin_merge(self, proposal):
        self.calls.append(("begin", proposal))
        return {"begun": any(p == proposal for p, _ in self.world.closing.values())}

    def end_merge(self, proposal, **how):
        self._answers()
        self.calls.append(("end", proposal, *how))
        return self.world.end_merge(proposal, **how)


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
        self.client = FakeClient(self.world, self.folder / "handed")
        owner = Heard(state, self.said)
        self.runner = Runner(
            self.repo, self.team, self.store, state, owner, claude=str(self.claude), client=self.client
        )
        self.state = state

    def plan(self, **steps):
        (self.folder / "plan.json").write_text(json.dumps(steps))

    def calls(self):
        path = self.folder / "calls.jsonl"
        written = path.read_text() if path.exists() else ""
        # A long call is written in parts: what comes after the last line break is not whole yet.
        return [json.loads(line) for line in written.split("\n")[:-1]]

    def until(self, true, seconds=60):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "\n".join(self.said)
            self.runner.tick()
            time.sleep(0.02)

    def of(self, name):
        """The calls of `claude` for a teammate by name, for the lead, or to commit."""
        return [c for c in self.calls() if c["step"] == name]

    def live(self, task):
        return next((r for r in self.runner.runs.live if r.start.task == task), None)

    def at_work(self, *tasks):
        """Once these tasks have a session each, that began to work."""
        self.until(lambda: all(self.live(t) and self.live(t).run.outcome.windows for t in tasks))
        return [self.live(t) for t in tasks]

    def quiet(self):
        self.until(lambda: not self.runner.runs.live)

    def again(self, rounds=20):
        for _ in range(rounds):
            self.runner.asking.due = True
            self.runner.tick()
