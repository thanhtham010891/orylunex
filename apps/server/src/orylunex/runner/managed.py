"""A team that is started on the web: `python -m orylunex.runner.managed`, a child of the program that manages the
orbits. It gets its configuration and its commands through its input, and says what it does through its output
(pipe.py). It opens no database, and uses nothing of the user's git.

Comes in, first: `begin` with `project`, `number`, `server`, `lead` (`id`, `token`), `text` (the configuration),
`folders` (where Orylunex keeps its data), `copy` (the id of the copy of the repository), `decided` (workspace.py),
`answers` (by the key of a question, `true` or `false`), `asked` (the questions that are open: `key`, `title`, `tasks`,
`waits`), `socket` and `pressed` (whether a person started it just now). Later: `stop`, `fetch`, `answer` (`key`,
`yes`) and `may-start` (`id`, `yes`, `why`). The end of the input is a `stop`.

Goes out: `state`, `said` (`text`, `who`, `task`, and `bad`, `then` or `step`, `failed`,
`how`: a line of the log), `asks`, `closed`,
`may-start` (`id`), `gives-back`, and `ended` last, with a fixed `code`."""

import json
import os
import shutil
import sys
import time
import traceback
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from queue import Empty, Queue
from typing import Any

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder
from orylunex.core.machine import on_this_machine
from orylunex.core.orbit_config import WORKSPACES, check, places, within
from orylunex.runner import start
from orylunex.runner.carried import Carried
from orylunex.runner.commits import GitError
from orylunex.runner.copy import Fetch, Follower
from orylunex.runner.ending import TeamEndsError, unforeseen
from orylunex.runner.gate import Gate
from orylunex.runner.leftover import end_leftovers
from orylunex.runner.loop import Runner
from orylunex.runner.made import Made, Standing
from orylunex.runner.outside import Outside
from orylunex.runner.owner import plain
from orylunex.runner.pipe import LONGEST, Out, Reports, Stopper, listen
from orylunex.runner.probe import ClaudeAwayError, logged_in
from orylunex.runner.processes import this_one, whole_paths
from orylunex.runner.server import Client
from orylunex.runner.session import environment
from orylunex.runner.shown import Shown
from orylunex.runner.state import LOCK, OldStateError, Store, held, lock_of
from orylunex.runner.team import Lead, Team, managed
from orylunex.runner.workspace import Workspace

AGAIN_AFTER = (60, 300, 900, 1800)
"""Seconds before the sandbox is tried again when Claude does not answer."""


def main() -> int:
    source, out = _own_ends()
    stopper = Stopper()
    ended: tuple[str, str, dict[str, Any]] = ("stopped", "", {})
    with suppress(KeyboardInterrupt):
        ended = _until_it_ends(source, out, stopper)
        stopper.stopping()
    code, why, about = ended
    out.send("ended", code=code, why=plain(why), about=about)
    out.close()
    sys.stderr.flush()
    os._exit(0)  # the thread that reads the input holds it: Python would wait for that


def _until_it_ends(source: int, out: Out, stopper: Stopper) -> tuple[str, str, dict[str, Any]]:
    lines = os.fdopen(source, "rb")  # never closed: that waits for the thread that reads it
    try:
        code, why = _Managed(json.loads(lines.readline(LONGEST)), lines, out, stopper).work()
    except TeamEndsError as exc:
        return exc.kind, str(exc), exc.about
    except OldStateError as exc:
        return "state", str(exc), {}
    except Exception as exc:
        if isinstance(exc, InvalidError | GitError):
            return "unknown", str(exc), {}
        sys.stderr.write(out.hidden(traceback.format_exc()))
        return *unforeseen(exc), {}
    return code, why, {}


def _own_ends() -> tuple[int, Out]:
    """The two pipes under numbers that no process this one starts inherits. In their place: no input, and the log of
    the service for whatever prints."""
    source, target = os.dup(0), os.dup(1)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.dup2(2, 1)
    os.close(nothing)
    return source, Out(target)


class _Managed:
    def __init__(self, begin: dict[str, Any], lines: Any, out: Out, stopper: Stopper):
        out.hide([str(begin["lead"]["token"])])
        self._begin, self._out, self._stopper = begin, out, stopper
        self._gate = Gate(lambda number: out.send("may-start", id=number), lambda: out.send("gives-back"))
        self._events: Queue[tuple[str, str]] = Queue()  # of the runner, once it is there
        self._shown: dict[str, Any] = {}
        listen(iter(lambda: lines.readline(LONGEST), b""), self._take, stopper)

    def _take(self, said: dict[str, Any]) -> None:
        """From the thread that reads the input."""
        kind = said.get("kind")
        if kind == "stop":
            self._stopper.ask()
        elif kind == "may-start":
            self._gate.answered(int(said.get("id", 0)), yes=said.get("yes") is True, why=str(said.get("why", "")))
            self._hear("look", "")
        elif kind == "fetch":
            self._hear("fetch", "")
        elif kind == "answer":
            self._hear("yes" if said.get("yes") is True else "no", str(said.get("key", "")))

    def _hear(self, kind: str, value: str) -> None:
        self._events.put((kind, value))

    # ---------------- the start ----------------

    def work(self) -> tuple[str, str]:
        """Until it is stopped, or cannot go on: the code of why, and the words."""
        team = self._team()
        named = (team.programs.git or "git", team.programs.node or "node", *team.setup[:1])
        _refuse_inside(team, start.claude_of(team), *(shutil.which(name) or "" for name in named))
        claude, version = start.programs(team)
        store = Store(team.path)
        with held(store.folder / LOCK, f"{this_one()}\nmanaged") as alone:
            private_folder(lock_of(team).parent)
            with held(lock_of(team)) as only:
                if not alone or not only:
                    raise TeamEndsError(f"orbit works for {team.project} already, perhaps in a terminal", "locked")
                carried = Carried(team, store)
                with carried.alone():
                    return self._work(team, store, carried, claude, version)

    def _team(self) -> Team:
        begin = self._begin
        found = check(str(begin["text"]), [str(p) for p in begin["folders"]])
        if found.configuration is None:
            wrong = [{"text": p.text, "key": p.key, "line": p.line} for p in found.problems]
            raise TeamEndsError("the configuration is not right", "configuration", problems=wrong)
        made = found.configuration
        self._out.hide([str(begin["lead"]["token"]), *(os.environ.get(name, "") for name in made.env)])
        team = managed(
            made,
            number=int(begin["number"]),
            project=str(begin["project"]),
            server=str(begin["server"]),
            lead=Lead(str(begin["lead"]["id"]), str(begin["lead"]["token"]), made.lead_model),
            folders=tuple(str(p) for p in begin["folders"]),
            socket=str(begin.get("socket", "")),
        )
        for name in [n for n in os.environ if n.startswith("GIT_") or n.startswith("SSH_")]:
            del os.environ[name]
        os.environ["PATH"] = _path(team, os.environ.get("PATH", os.defpath))
        return team

    def _work(self, team: Team, store: Store, carried: Carried, claude: str, version: str) -> tuple[str, str]:
        state, unreadable = carried.load()
        if self._begin.get("pressed") is True and state.service:
            state.service["after"] = 0  # whoever pressed Start wants it tried now
        given = {str(k): v is True for k, v in self._begin.get("answers", {}).items()}
        owner = Reports(state, self._out, given, lambda: store.save(state))
        if unreadable:
            words = f"the state could not be read: it is kept as {store.folder}/state.unreadable.json"
            owner.say(words, bad=True)
        end_leftovers(store.folder / "locks", owner.say)  # first: they work unwatched
        self._step("project")
        client = Client(team.server, team.lead, is_here=on_this_machine(team.server))
        view = start.check_project(client, team, self._stopper.look)
        self._step("login")
        if not logged_in(claude, environment(team, team.worktrees, os.environ)):
            raise TeamEndsError("Claude Code is not logged in: log in with claude /login, then start again", "login")
        workspace = Workspace(team, store, str(self._begin["copy"]), self._begin.get("decided", {}), owner.say)
        self._step("copy" if workspace.copy.is_there() else "first-copy")
        repo, state = workspace.ready(state, self._wait)
        state.server = team.server
        owner.state = state
        owner.goes_on_with(self._begin.get("asked", []))
        store.save(state)
        carried.mark(state.copy, owner.say)
        follower = (
            Standing(workspace.copy, owner) if isinstance(workspace.copy, Made) else Follower(workspace.copy, owner)
        )
        shown = Shown(store.folder, workspace.copy.path, follower)
        outside = _OnTheWeb(self._gate, follower, shown, self._show, self._stopper)
        if workspace.unread is not None:
            follower.cannot(workspace.unread)
            follower.read_at = shown.last_read()
        runner = Runner(repo, team, store, state, owner, claude=claude, client=client, outside=outside)
        runner.events = self._events
        runner.runs.recover()
        repo.ignore_private_folder()
        start.introduce(team, view, owner)
        self._step("sandbox")
        self._hold_sandbox(runner, version, claude)
        store.save(state)
        runner.sandbox_holds = start.Watch(team, runner, claude).holds
        runner.listen()
        runner.run()
        return (runner.failed_code, runner.failed) if runner.failed else ("stopped", "")

    def _wait(self, fetch: Fetch) -> None:
        while not fetch.over():
            self._stopper.look()
            time.sleep(0.1)

    def _hold_sandbox(self, runner: Runner, version: str, claude: str) -> None:
        """It takes a place as a session does, and waits as long as Claude is away."""
        tries = 0
        while True:
            self._stopper.look()
            if not start.has_to_try(runner.team, runner.state, version):
                return
            while not self._gate.take():
                self._show({"doing": "starting", "step": "sandbox", "waits": self._gate.why})
                self._stopper.look()
                time.sleep(0.2)
            try:
                start.hold_sandbox(runner.team, runner, claude, version)
                return
            except ClaudeAwayError as exc:
                until = time.time() + AGAIN_AFTER[min(tries, len(AGAIN_AFTER) - 1)]
                if exc.outcome.limit is not None:
                    with suppress(TypeError, ValueError):
                        until = max(until, float(exc.outcome.limit.get("resetsAt") or 0))
                tries += 1
            finally:
                self._gate.give_back()
            self._show({"doing": "starting", "step": "sandbox", "waits": "claude", "until": int(until)})
            while time.time() < until:
                self._stopper.look()
                time.sleep(0.5)

    # ---------------- what it shows ----------------

    def _step(self, name: str) -> None:
        self._stopper.look()
        self._show({"doing": "starting", "step": name})

    def _show(self, state: dict[str, Any]) -> None:
        if state != self._shown:
            self._shown = state
            self._out.send("state", **state)


class _OnTheWeb(Outside):
    def __init__(
        self,
        gate: Gate,
        follower: Follower,
        shown: Shown,
        show: Callable[[dict[str, Any]], None],
        stopper: Stopper,
    ):
        self.gate: Gate = gate
        self.follower, self._shown, self._show, self._stopper = follower, shown, show, stopper

    def before_a_round(self) -> None:
        self._stopper.look()
        self.follower.look()

    def after_a_round(self, runner: Runner) -> None:
        if self.follower.news:
            self._follow_base(runner)
        self.gate.after_a_round()
        self._shown.write(runner)
        self._report(runner, "running" if runner.runs.live else "waiting")

    def _follow_base(self, runner: Runner) -> None:
        """New commits are asked about as they come: the next task that starts would go on without them."""
        self.follower.news = False
        try:
            runner.runs.places.base.follow()
        except (GitError, OSError) as exc:
            runner.owner.once(f"the new commits of the base branch: {exc}", "base", bad=True)
        else:
            runner.owner.over("base")
            own = sorted(runner.repo.repositories(runner.state.base))
            words = f"the files of {', '.join(own)} are not there for the team: orbit reads no submodules"
            runner.owner.stands(words if own else "", "submodules")

    def heard(self, runner: Runner, kind: str, value: str) -> bool:
        if kind == "fetch":
            self.follower.due = True
            runner.state.passed_over.clear()  # what was refused of the base branch is asked again
        elif kind in ("yes", "no") and isinstance(runner.owner, Reports):
            runner.owner.heard(value, yes=kind == "yes")
            self.follower.news = True  # it may have been about the base branch
        return kind in ("fetch", "yes", "no", "look")

    def milestone_finished(self) -> None:
        self.follower.due = True  # whoever approved it may have merged it before

    def is_reading(self) -> bool:
        return self.follower.is_reading

    def stopping(self, runner: Runner) -> None:
        self._stopper.stopping()
        self.follower.ask_to_end()
        with suppress(Empty):  # an answer that is not looked at yet is not lost
            while True:
                self.heard(runner, *runner.events.get_nowait())
        self._report(runner, "stopping")

    def stopped(self) -> None:
        self.follower.cancel()

    def _report(self, runner: Runner, doing: str) -> None:
        state, view, live = runner.state, runner.view, runner.runs.live
        windows = {name: state.quota[name] for name in ("five_hour", "seven_day") if name in state.quota}
        self._show(
            {
                "doing": doing,
                "sessions": [{"agent": state.name(r.start.agent), "task": r.start.task} for r in live],
                "usage": {name: {k: w.get(k) for k in ("used", "until")} for name, w in windows.items()},
                "waits": "" if live else self.gate.why or runner.idle.removeprefix("nothing runs; "),
                "paused": view is not None and view["paused"],
                "silent": runner.asking.silent,  # Orylunex does not answer
                "unread": self.follower.unread,
                "account": {"quota": dict(state.quota), "away": state.service.get("after", 0)},
            }
        )
        if isinstance(runner.owner, Reports):
            runner.owner.sync()


def _path(team: Team, path: str) -> str:
    """Where programs are looked for: the folder of Node first, and none that a session writes in."""
    found = whole_paths(path).split(os.pathsep)
    if team.programs.node:
        found.insert(0, str(Path(team.programs.node).parent))
    return os.pathsep.join(p for p in dict.fromkeys(found) if p and not _is_changed(team, p))


def _is_changed(team: Team, path: str) -> bool:
    return any(within(places(path), places(folder)) for folder in (WORKSPACES, str(team.repository)))


def _refuse_inside(team: Team, *programs: str) -> None:
    """They run outside the sandbox."""
    for program in filter(None, programs):
        if _is_changed(team, program):
            raise TeamEndsError(f"{program} is in a folder that the team changes: name another one", "programs")


if __name__ == "__main__":
    sys.exit(main())
