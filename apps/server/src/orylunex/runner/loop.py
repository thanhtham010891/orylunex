"""The runner at work: asks what is ready, starts what may start, and follows each run to its end. One thread decides
everything; the others only put what they hear in its queue."""

import signal
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from queue import Empty, Queue
from typing import Any

from orylunex.core.machine import on_this_machine
from orylunex.runner import choose, quota
from orylunex.runner.choose import Start
from orylunex.runner.git import GitError, Repo
from orylunex.runner.orbitfile import Team
from orylunex.runner.owner import Owner
from orylunex.runner.places import StuckError, UncommittedError, WaitsError
from orylunex.runner.runs import BusyError, Live, Runs
from orylunex.runner.server import Client, NotFoundError, RefusedError, UnavailableError
from orylunex.runner.state import State, Store, Talk
from orylunex.runner.status import idle_line, status_lines
from orylunex.runner.streams import follow
from orylunex.runner.telling import Telling

ASK_EVERY, ASK_EVERY_WITH_STREAM = 30, 300
SAY_EVERY = 60
SAY_STEPS_EVERY = 2
PAUSE_GRACE = 120
STOP_GRACE = 30
KILL_AFTER = 10
LONGEST_WAIT = 60
ASIDE = 60
"""Seconds before a start that found its folder busy is tried again."""
PAUSED = "The team's runner: the agents of this project were paused. Commit what you have on this branch, then stop."
STOPPING = "The team's runner: the team is being stopped. Commit what you have on this branch, then stop."


class Runner:
    def __init__(
        self,
        repo: Repo,
        team: Team,
        store: Store,
        state: State,
        owner: Owner,
        *,
        claude: str = "claude",
        clients: dict[str, Client] | None = None,
        clock: Callable[[], float] = time.time,
        steady: Callable[[], float] = time.monotonic,
    ):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        if clients is None:
            is_here = on_this_machine(team.server)
            clients = {a.id: Client(team.server, a, is_here=is_here) for a in team.agents}
        self.clients = clients
        self.events: Queue[tuple[str, str]] = Queue()
        self.answers: dict[str, dict[str, Any]] = {}
        self.failed = ""  # why the team stops by itself
        self._clock, self._steady = clock, steady
        self._store = store
        self._asked = 0.0
        self._due = set(self.clients)
        self._streams: set[str] = set()
        self._wait, self._server_after = 0, 0.0
        self._refused: set[str] = set()
        self._paused_at: float | None = None
        self._aside: dict[tuple[str, str, int | None], float] = {}  # what found its folder busy, and until when
        self._status = ""
        self._telling = Telling(team, self.clients, self._closed_to, steady, LONGEST_WAIT)
        self.runs = Runs(
            repo, team, state, owner, store.folder, self.clients, claude=claude, save=self._save, steady=steady
        )

    def _save(self) -> None:
        self._store.save(self.state)

    # ---------------- what Orylunex says ----------------

    def ask(self) -> None:
        """Asks again for the agents that need it. Not answered: later, twice as long each time."""
        if self._steady() < self._server_after:
            return
        every = ASK_EVERY_WITH_STREAM if len(self._streams) == len(self.clients) - len(self._refused) else ASK_EVERY
        if self._steady() - self._asked >= every:
            self._due = set(self.clients)
            self._asked = self._steady()
        for agent_id in sorted(self._due - self._refused):
            if self._ask_one(agent_id) is None and self._steady() < self._server_after:
                return
            self._due.discard(agent_id)

    def _ask_one(self, agent_id: str) -> dict[str, Any] | None:
        name = self.team.agent(agent_id).name
        try:
            found = self.clients[agent_id].ready(self.team.project)
        except UnavailableError as exc:
            self._no_answer(exc)
            return None
        except NotFoundError:
            self.answers.pop(agent_id, None)
            self.owner.once(f"{name} cannot work in {self.team.project}: give it a role there", f"role:{agent_id}")
            return None
        except RefusedError:
            self.answers.pop(agent_id, None)
            self._refused.add(agent_id)
            self.owner.say(f"Orylunex refuses the token of {name}: write a new orbit file")
            for live in [r for r in self.runs.live if r.start.agent == agent_id]:
                self.runs.stop(live, "cut")
            return None
        self._wait = 0
        self.owner.over("server")
        if agent_id == self.team.pm.id and "pm" not in found:
            self.answers.pop(agent_id, None)
            self.owner.once(
                f"{name} is not the PM of {self.team.project} any more: give it that role", f"role:{agent_id}"
            )
            return None
        self.owner.over(f"role:{agent_id}")
        self.answers[agent_id] = found
        spent = f"{name} made all its changes of the day (--max-changes of orylunex mcp): it waits"
        self.owner.stands(spent if found["changes_left"] <= 0 else "", f"changes:{agent_id}")
        return found

    def _no_answer(self, exc: UnavailableError) -> None:
        """Nothing is asked for a while, twice as long each time."""
        self._wait = min(max(1, self._wait * 2), LONGEST_WAIT)
        self._server_after = self._steady() + self._wait
        self.owner.once(f"{exc}: asked again until it does", "server")

    def listen(self) -> None:
        """A thread per agent follows its stream, and rings the queue."""
        for agent_id, client in self.clients.items():
            asked = partial(self._cursor, agent_id)
            what = (client, self.team.project, agent_id, asked, self.events, LONGEST_WAIT)
            threading.Thread(target=follow, args=what, daemon=True).start()

    def _cursor(self, agent_id: str) -> str:
        return str(self.answers.get(agent_id, {}).get("cursor", ""))

    def take(self, kind: str, value: str) -> None:
        if kind == "ring":
            self._due.add(value)
        elif kind == "open":
            self._streams.add(value)
        elif kind == "closed":
            self._streams.discard(value)
        elif value.strip() == "status":
            for line in status_lines(self.state, self.team, self._clock()):
                self.owner.write(line)
        elif self.owner.answer(value):
            self._save()

    # ---------------- one round ----------------

    def tick(self) -> None:
        self._follow_runs()
        self.ask()
        view = choose.project_view(self.answers)
        if view is None or self.failed:
            return
        self._look(view)
        self.runs.places.say_unmerged({m["id"] for m in view["milestones"]})
        self._pause(view)
        self._pass_notes()
        gone = choose.without_merge_status(self.team, self.answers)
        if self._steady() < self._server_after or self._missing() or self.owner.stands(gone, "merge_status"):
            return
        may = quota.allowance(self.state.quota, self.team.quota, self._clock())
        self._aside = {k: until for k, until in self._aside.items() if until > self._steady()}
        chosen = choose.choose(
            self.state, self.team, self.answers, self.runs.running(), may, self._clock(), self._aside
        )
        for start in chosen:
            self._begin(start)
            if self._steady() < self._server_after:
                break
        self._say_status(view, may.why)

    def _look(self, view: dict[str, Any]) -> None:
        """Takes in what the answers show, and says what became of the tasks."""
        stuck = {i for i, t in self.state.tasks.items() if t.stuck is not None}
        waiting = {i for i, t in self.state.tasks.items() if t.waited is not None}
        for task_id in choose.observe(self.state, self.team, self.answers):
            self.owner.forget(task_id)
            self._finished(task_id)
        if any(self.state.task(i).stuck is None for i in stuck):
            self.owner.ask_again()
        for task_id in waiting:
            if self.state.task(task_id).waited is None:
                self.owner.forget(task_id)
        if not view["paused"]:
            for start in choose.worn_out(self.state, self.team, self.answers, [r.task for r in self.runs.running()]):
                self._say_stuck(start, (self.state.task(start.task or 0).stuck or {})["reason"])
                self._save()

    def _missing(self) -> bool:
        """An agent that has not answered yet: what it holds would look like nobody's."""
        return bool(set(self.clients) - self._refused - set(self.answers) and self._wait)

    def _begin(self, start: Start) -> None:
        def note() -> None:
            choose.begin(self.state, start, self.answers, self._clock())

        actors = {i: a["actor"] for i, a in self.answers.items()}
        try:
            self._tell(self.runs.launch(start, note, actors), "running")
            self.owner.over(f"busy:{start.agent}:{start.task}")
        except WaitsError:
            self._wait_for_owner(start)
        except UncommittedError:
            self._ask_for_commit(start, actors)
        except BusyError as exc:
            self._aside[(start.agent, start.step, start.task)] = self._steady() + ASIDE
            self.owner.once(str(exc), f"busy:{start.agent}:{start.task}")
        except UnavailableError as exc:
            self._server_after = self._steady() + LONGEST_WAIT
            self.owner.once(str(exc), "server")
        except (NotFoundError, RefusedError):
            self._due.add(start.agent)  # it changed hands meanwhile
        except (StuckError, GitError, OSError) as exc:
            self._stick(start, str(exc))
        self._save()

    def _wait_for_owner(self, start: Start) -> None:
        """Until an answer in the terminal, or until somebody does something about the task."""
        if start.task is not None:
            task = self.state.task(start.task)
            if not task.waits_owner:
                self._tell_stuck(start)  # people see on the web, too, that it waits for them
            task.waits_owner = True
            task.waited = choose.as_it_is(self.answers[start.agent], start.task, start.turn)

    def _ask_for_commit(self, start: Start, actors: dict[str, int]) -> None:
        """The developer who left something uncommitted is told once; then the task is stuck."""
        task = self.state.task(start.task or 0)
        wrote = next((k.rsplit(":", 1)[0] for k in reversed(task.talks) if k.endswith(":develop")), "")
        known = any(a.id == wrote for a in self.team.agents)
        if task.asked_commit or not known:
            self._stick(start, "its branch has no new commit, or its worktree has uncommitted work")
            return

        developer = Start(wrote, "develop", start.task, milestone=start.milestone)
        try:
            self.runs.launch(developer, lambda: None, actors, commits_only=True)
        except WaitsError:
            self._wait_for_owner(start)
        except (BusyError, StuckError, GitError, OSError) as exc:
            self._stick(start, str(exc))

    def _stick(self, start: Start, reason: str) -> None:
        name = self.team.agent(start.agent).name
        if start.task is None:
            self.state.pm.end, self.state.pm.after = "again", self._clock() + choose.PM_RETRY_AFTER[-1]
            self.owner.say(f"{name} cannot start: {reason}")
            return
        choose.stick(self.state, start.task, self.answers[start.agent], start.turn, reason)
        self._say_stuck(start, reason)

    def _say_stuck(self, start: Start, reason: str) -> None:
        self.owner.say(f"task {start.task} is stuck: {reason}. Comment on it, or move it, to try again")
        self._tell_stuck(start)

    # ---------------- runs under way ----------------

    def _ask_to_stop(self, text: str) -> None:
        for live in self.runs.live:
            with suppress(OSError):  # it is ended a little later anyway
                live.inbox.put(0, text)
            live.to_stop = True

    def _follow_runs(self) -> None:
        now = self._steady()
        self.runs.end_overdue()
        for live in list(self.runs.live):
            quota.note(self.state.quota, live.run.outcome.windows)
            asked = self.runs.stopping.get(live.talk)
            if live.run.over or (asked is not None and now - asked > KILL_AFTER):
                self._end(live)
            elif now - live.told > (SAY_STEPS_EVERY if self._has_news(live) else SAY_EVERY):
                self._tell(live, "running")

    def _has_news(self, live: Live) -> bool:
        """Whether its steps changed since they were said. Not while Orylunex does not answer: the run is said each
        minute anyway."""
        return live.steps.changes != live.told_steps and self._steady() >= self._telling.quiet_until

    def _end(self, live: Live) -> None:
        start, name = live.start, self.team.agent(live.start.agent).name
        end = self.runs.end(live, self._clock())
        about = f"task {start.task}" if start.task is not None else self.team.project
        if end == "key":
            self.failed = f"{live.run.outcome.said}: the team works on the subscription only. Log in with claude /login"
            end = "cut"
        if live.commits_only:
            self.state.task(start.task or 0).asked_commit = end != "cut"
            self.owner.say(f"{name}: commit {about}: ended")
            self._save()
            return
        answer = self._ask_one(start.agent) if start.agent not in self._refused else None
        if answer is not None and answer["changes_left"] <= 0:
            end = "cut"
        if live.to_stop and end == "ok":
            end = "asked"
        said = choose.settle(self.state, self.team, start, end, answer, self._clock())
        self.owner.say(f"{name}: {start.step} {about}: {said}")
        self._save()
        self._due = set(self.clients)  # its hand-over is somebody else's work
        if said.startswith("stuck"):
            self._tell_stuck(start, live)
        else:
            self._tell(live, "failed" if end == "error" else "ended")

    def _finished(self, task_id: int) -> None:
        """A task that is finished or trashed: nothing goes on there, and its worktree goes once it is merged."""
        for live in self.runs.live:
            if live.start.task == task_id:
                self.runs.stop(live, "cut")
                self.state.task(task_id).closed = False  # looked at again once nothing works there
                return
        try:
            self.runs.places.drop(task_id)
        except (GitError, OSError) as exc:
            self.owner.say(f"task {task_id}: {exc}")
        self._save()

    def _pause(self, view: dict[str, Any]) -> None:
        if not view["paused"]:
            if self._paused_at is not None:
                self.owner.say("the agents of the project go on")
            self._paused_at = None
            return
        if self._paused_at is None:
            self._paused_at = self._steady()
            self.owner.say("the agents of the project are paused")
            self._ask_to_stop(PAUSED)
        elif self._steady() - self._paused_at > PAUSE_GRACE:
            for live in self.runs.live:
                self.runs.stop(live, "cut")

    def _pass_notes(self) -> None:
        """What people wrote on a task since its run began goes to the session at work on it."""
        for live in self.runs.live:
            start = live.start
            answer = self.answers.get(start.agent)
            if start.task is None or live.commits_only or answer is None:
                continue
            if self._steady() < max(self._server_after, live.notes_after):
                continue
            row = next((t for t in answer["tasks"] if t["id"] == start.task), None)
            after = max(start.turn, live.inbox.last)
            if row is None or row["turn"] <= after or live.asked_for == row["turn"]:
                continue
            try:
                live.inbox.add(self.clients[start.agent].notes(start.task, after))
                live.asked_for = row["turn"]
            except (NotFoundError, RefusedError):
                live.asked_for = row["turn"]
            except UnavailableError:  # only this waits: whether Orylunex answers at all, `ask` finds out
                live.notes_after = self._steady() + ASK_EVERY
            except OSError:
                return

    # ---------------- telling ----------------

    def _closed_to(self, agent_id: str) -> bool:
        """Orylunex does not answer now, or refuses this agent."""
        return self._steady() < self._server_after or agent_id in self._refused

    def _tell(self, live: Live, state: str) -> None:
        """Orylunex shows it on the task's card. Nothing depends on it."""
        live.told, live.told_steps = self._steady(), live.steps.changes
        if not live.commits_only:
            self._telling.send(live.start, live.talk, state, live.steps.last())

    def _tell_stuck(self, start: Start, live: Live | None = None) -> None:
        if live is not None:
            self._telling.send(start, live.talk, "stuck", live.steps.last())
            return
        talks = self.state.task(start.task or 0).talks
        talk = talks.setdefault(f"{start.agent}:{start.step}", Talk(str(uuid.uuid4()), begun=False))
        self._telling.send(start, talk.id, "stuck")

    def _say_status(self, view: dict[str, Any], why: str) -> None:
        """One line when nothing goes on, and again only when it says something else."""
        if self.runs.live or view["paused"]:
            self._status = ""
            return
        line = idle_line(self.state, view, len(self.owner.questions), why, self.answers.get(self.team.pm.id, {}))
        if line != self._status:
            self._status = line
            self.owner.say(line)

    # ---------------- from start to end ----------------

    def run(self) -> None:
        """Until Ctrl-C, or until the team cannot go on. However it ends, no session is left behind."""
        try:
            while not self.failed:
                self.tick()
                self._hear()
        except KeyboardInterrupt:
            pass
        except Exception as exc:
            self.owner.write(traceback.format_exc())
            self.failed = f"the team stopped on an error it does not know ({type(exc).__name__}: {exc})"
        self.stop()

    def _hear(self) -> None:
        try:
            self.take(*self.events.get(timeout=1))
            while True:
                self.take(*self.events.get_nowait())
        except Empty:
            pass

    def stop(self) -> None:
        """The running sessions get a while to end by themselves; a second Ctrl-C ends them at once."""
        try:
            if self.runs.live:
                self.owner.say(f"stopping: {len(self.runs.live)} sessions end within {STOP_GRACE} seconds")
            self._ask_to_stop(STOPPING)
            until = self._steady() + (0 if self.failed else STOP_GRACE)
            while any(not r.run.over for r in self.runs.live) and self._steady() < until:
                time.sleep(0.2)
        except KeyboardInterrupt:
            pass
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, signal.SIG_IGN)
        for live in list(self.runs.live):
            with suppress(Exception):  # ended below all the same
                if not live.run.over:
                    self.runs.stop(live, "cut")
        for live in list(self.runs.live):
            try:
                self._end(live)
            except Exception as exc:  # the others are ended all the same
                self.owner.say(f"{live.start.step} {live.start.task or ''}: {type(exc).__name__}: {exc}")
        try:
            self._save()
        except OSError as exc:
            self.owner.say(f"the state could not be saved: {exc}")
