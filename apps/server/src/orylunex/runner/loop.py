"""The runner at work: asks what is ready, starts what may start, and follows each run to its end. One thread decides
everything; the others only put what they hear in its queue."""

import signal
import time
import traceback
import uuid
from collections.abc import Callable
from contextlib import suppress
from queue import Empty, Queue

from orylunex.core.machine import on_this_machine
from orylunex.runner import choose, quota
from orylunex.runner.asking import ASK_EVERY, LONGEST_WAIT, Asking
from orylunex.runner.choose import WORK, Member, Start, View
from orylunex.runner.git import GitError, Repo
from orylunex.runner.merging import Code
from orylunex.runner.orbitfile import Team
from orylunex.runner.owner import Owner
from orylunex.runner.places import StuckError, WaitsError
from orylunex.runner.runs import BusyError, Live, Runs
from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import State, Store, Talk
from orylunex.runner.status import idle_line, status_lines
from orylunex.runner.telling import Telling

SAY_EVERY = 60
SAY_STEPS_EVERY = 2
PAUSE_GRACE = 120
STOP_GRACE = 30
KILL_AFTER = 10
ASIDE = 60
"""Seconds before a start that found its folder busy is tried again."""
RENEW_EVERY, RENEW_AGAIN = 300, 60
"""Seconds: the token of a session lives for 15 minutes."""
PAUSED = "The team's runner: the agents of this project were paused."
STOPPING = "The team's runner: the team is being stopped."
COMMIT_AND_STOP = "Commit what is whole on this branch, then stop."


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
        client: Client | None = None,
        clock: Callable[[], float] = time.time,
        steady: Callable[[], float] = time.monotonic,
    ):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        self.client = client or Client(team.server, team.lead, is_here=on_this_machine(team.server))
        self.events: Queue[tuple[str, str]] = Queue()
        self.failed = ""  # why the team stops by itself
        self._clock, self._steady = clock, steady
        self._store = store
        self._paused_at: float | None = None
        self._aside: dict[tuple[str, int | None], float] = {}  # what found its folder busy, and until when
        self._status = ""
        self.asking = Asking(team, state, owner, self.client, steady)
        self._telling = Telling(team, state, self.client, self.asking.closed, steady, LONGEST_WAIT)
        self.runs = Runs(
            repo, team, state, owner, store.folder, self.client, claude=claude, save=self._save, steady=steady
        )
        self.code = Code(repo, state, owner, self.runs.places, self.client, steady)

    def _save(self) -> None:
        self._store.save(self.state)

    # ---------------- what Orylunex says ----------------

    @property
    def view(self) -> View | None:
        return self.asking.view

    def ask(self) -> None:
        if self.asking.is_due():
            self._ask_now()

    def _ask_now(self) -> View | None:
        view = self.asking.now()
        if view is not None:
            self.code.unreported = set(view["team"]["unreported"])
        self.failed = self.failed or self.asking.refused
        return view

    def listen(self) -> None:
        self.asking.listen(self.events)

    def take(self, kind: str, value: str) -> None:
        if kind == "ring":
            self.asking.due = True
        elif kind in ("open", "closed"):
            self.asking.stream = kind == "open"
        elif value.strip() == "status":
            for line in status_lines(self.state, self.team, self._clock()):
                self.owner.write(line)
        elif self.owner.answer(value):
            self._save()

    # ---------------- one round ----------------

    def tick(self) -> None:
        self._follow_runs()
        self.ask()
        view = self.view
        if view is None or self.failed:
            return
        self._end_strangers(view)
        self._look(view)
        self.runs.places.say_unmerged({m["id"] for m in view["milestones"]})
        self._pause(view)
        self._pass_notes(view)
        if self.asking.closed():
            return
        try:
            self.code.tell_unmerged()
            self._work_on_code(view)
        except UnavailableError as exc:
            self.asking.no_answer(exc)
        except PausedError:
            self.asking.due = True
        except RefusedError:
            self._ask_now()
        if self.asking.closed() or self.view is not view:
            return
        may = quota.allowance(self.state.quota, self.team.quota, self._clock())
        self._aside = {k: until for k, until in self._aside.items() if until > self._steady()}
        running, held = self.runs.running(), self.code.unreported
        chosen = choose.choose(self.state, self.team, view, running, may, self._clock(), self._aside, held)
        for start in chosen:
            self._begin(start, view)
            if self.asking.closed():
                break
        self._tell_people()
        self._say_status(view, may.why)

    def _look(self, view: View) -> None:
        """Takes in what the answer shows, and says what became of the tasks."""
        stuck = {i for i, t in self.state.tasks.items() if t.stuck is not None}
        waiting = {i for i, t in self.state.tasks.items() if t.waited is not None}
        for task_id in choose.observe(self.state, view):
            self.owner.forget(task_id)
            self._finished(task_id)
        if any(self.state.task(i).stuck is None for i in stuck):
            self.owner.ask_again()
        for task_id in waiting:
            if self.state.task(task_id).waited is None:
                self.owner.forget(task_id)
        if not view["paused"]:
            at_work = [r.task for r in self.runs.running()]
            for start in choose.worn_out(self.state, self.team, view, at_work, self.runs.places.tip_of):
                self._say_stuck(start.task or 0)
                self._save()

    def _end_strangers(self, view: View) -> None:
        """The session of a teammate that was dismissed: every call it makes is refused. Its branch stays."""
        team = choose.members(view, self.team)
        for live in self.runs.live:
            if live.start.agent not in team and live.talk not in self.runs.stopping:
                self.owner.say(f"{self.state.name(live.start.agent)} left the team: its session ends")
                self.runs.stop(live, "cut")

    # ---------------- the code of the tasks ----------------

    def _work_on_code(self, view: View) -> None:
        at_work = {r.task for r in self.runs.running() if r.task is not None}
        for task_id in self.code.report(view, at_work, self._ask_for_commit):
            self._say_stuck(task_id)
        if not view["paused"] and self.code.merge(view, at_work):
            self._ask_now()  # tasks were closed, or given back
        self._save()

    def _ask_for_commit(self, task_id: int, worker: str) -> str:
        """Starts the teammate who left something uncommitted once more, if something may start now. Gives why that
        can never be, if so."""
        view = self.view
        may = quota.allowance(self.state.quota, self.team.quota, self._clock())
        at_work = sum(r.task is not None for r in self.runs.running())
        if view is None or view["paused"] or not may.start or self.state.service.get("after", 0) > self._clock():
            return ""
        if at_work >= (1 if may.single else self.team.limits.sessions) or self.state.task(task_id).waits_owner:
            return ""
        start = Start(worker, WORK, task_id, milestone=self.state.task(task_id).milestone)
        try:
            self.runs.launch(start, lambda: None, self._member(start, view), view, commits_only=True)
        except WaitsError:
            self._wait_for_owner(start, view)
        except BusyError as exc:
            self.owner.once(str(exc), f"busy:{worker}:{task_id}")
        except (StuckError, GitError, OSError) as exc:
            return str(exc)
        return ""

    # ---------------- starting ----------------

    def _member(self, start: Start, view: View) -> Member:
        return choose.members(view, self.team)[start.agent]

    def _begin(self, start: Start, view: View) -> None:
        def note() -> None:
            choose.begin(self.state, start, view, self._clock())

        busy = f"busy:{start.agent}:{start.task}"
        try:
            self._tell(self.runs.launch(start, note, self._member(start, view), view), "running")
            self.owner.over(busy)
        except WaitsError:
            self._wait_for_owner(start, view)
        except BusyError as exc:
            self._aside[(start.agent, start.task)] = self._steady() + ASIDE
            self.owner.once(str(exc), busy)
        except UnavailableError as exc:
            self.asking.no_answer(exc)
        except (NotFoundError, RefusedError, PausedError):
            self.asking.due = True  # it changed hands, or was paused, meanwhile
            self._aside[(start.agent, start.task)] = self._steady() + 1
        except (StuckError, GitError, OSError) as exc:
            self._stick(start, view, str(exc))
        self._save()

    def _wait_for_owner(self, start: Start, view: View) -> None:
        """Until an answer in the terminal, or until somebody does something about the task."""
        if start.task is not None:
            task = self.state.task(start.task)
            if not task.waits_owner:
                self._tell_stuck(start.task, start.agent)  # people see on the web, too, that it waits for them
            task.waits_owner = True
            task.waited = choose.as_it_is(view, start.task, start.turn)

    def _stick(self, start: Start, view: View, reason: str) -> None:
        if start.task is None:
            self.state.lead.end, self.state.lead.after = "again", self._clock() + choose.LEAD_RETRY_AFTER[-1]
            self.owner.say(f"the lead cannot start: {reason}")
            return
        choose.stick(self.state, view, start.task, start.turn, reason, self.runs.places.tip_of(start.task))
        self._say_stuck(start.task)

    def _say_stuck(self, task_id: int) -> None:
        stuck = self.state.task(task_id).stuck or {}
        then = "comment on it, or change it, to try again" if stuck["only_person"] else "the lead is told"
        self.owner.say(f"task {task_id} is stuck: {stuck['reason']}. {then[0].upper()}{then[1:]}")

    def _tell_people(self) -> None:
        """Of the stuck tasks that nobody but a person moves on now."""
        for task_id in choose.for_people(self.state):
            if not (self.state.task(task_id).stuck or {})["only_person"]:
                self.owner.say(f"task {task_id} is stuck, and the lead left it so: comment on it, or change it")
            self._tell_stuck(task_id)
            self._save()

    # ---------------- runs under way ----------------

    def _ask_to_stop(self, why: str) -> None:
        for live in self.runs.live:
            with suppress(OSError):  # it is ended a little later anyway
                live.inbox.put(0, f"{why} {COMMIT_AND_STOP if live.start.kind == WORK else 'Stop.'}")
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
            if live.session is not None and now - live.renewed > RENEW_EVERY and not self.asking.closed():
                self._renew(live, live.session)

    def _renew(self, live: Live, session: int) -> None:
        live.renewed = self._steady()
        try:
            self.client.renew(session)
        except NotFoundError:
            self.owner.say(f"{self.state.name(live.start.agent)}: Orylunex ended its session")
            self.runs.stop(live, "cut")
        except (UnavailableError, PausedError, RefusedError):
            live.renewed -= RENEW_EVERY - RENEW_AGAIN

    def _has_news(self, live: Live) -> bool:
        """Whether its steps changed since they were said. Not while Orylunex does not answer: the run is said each
        minute anyway."""
        return live.steps.changes != live.told_steps and self._steady() >= self._telling.quiet_until

    def _end(self, live: Live) -> None:
        start, name = live.start, self.state.name(live.start.agent)
        end = self.runs.end(live, self._clock())
        about = f"task {start.task}" if start.task is not None else self.team.project
        if not self.asking.closed():
            self.runs.close(live.session)
        if end == "key":
            self.failed = f"{live.run.outcome.said}: the team works on the subscription only. Log in with claude /login"
            end = "cut"
        if live.commits_only:
            if end != "cut":
                self.state.task(start.task or 0).leftover = "asked"
            self.owner.say(f"{name}: committed, {about}")
            self._save()
            return
        view = self._ask_now()
        if view is not None and view["changes_left"] <= 0:
            end = "cut"
        if live.to_stop and end == "ok":
            end = "asked"
        tip = self.runs.places.tip_of(start.task) if start.task is not None else ""
        said = choose.settle(self.state, self.team, start, end, view, self._clock(), tip)
        self.owner.say(f"{name}: ended, {about}: {said}")
        self._save()
        self.asking.due = True
        if said.startswith("stuck") and start.task is None:
            self._telling.send(start, live.talk, "stuck", live.steps.last())
        else:
            self._tell(live, "failed" if end == "error" or said.startswith("stuck") else "ended")

    def _finished(self, task_id: int) -> None:
        """A task that is finished or trashed: nothing goes on there, and its worktree goes once it is merged."""
        for live in self.runs.live:
            if live.start.task == task_id:
                self.runs.stop(live, "cut")
                self.state.task(task_id).closed = False  # looked at again once nothing works there
                return
        try:
            left = self.runs.places.drop(task_id)
        except (GitError, OSError) as exc:
            self.owner.say(f"task {task_id}: {exc}")
        else:
            if left:
                self.owner.say(f"task {task_id} is closed with commits that are not merged: they stay on its branch")
                self.state.task(task_id).unmerged = left
        self._save()

    def _pause(self, view: View) -> None:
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

    def _pass_notes(self, view: View) -> None:
        """What people wrote on a task since its run began goes to the session at work on it."""
        rows = {t["id"]: t["turn"] for m in view["team"]["teammates"] for t in m["tasks"]}
        for live in self.runs.live:
            task_id, turn = live.start.task, rows.get(live.start.task or 0, 0)
            if task_id is None or live.commits_only or self._steady() < max(self.asking.not_before, live.notes_after):
                continue
            after = max(live.start.turn, live.inbox.last)
            if turn <= after or live.asked_for == turn:
                continue
            try:
                live.inbox.add(self.client.notes(task_id, after))
                live.asked_for = turn
            except (NotFoundError, RefusedError, PausedError):
                live.asked_for = turn
            except UnavailableError:  # only this waits: whether Orylunex answers at all, `ask` finds out
                live.notes_after = self._steady() + ASK_EVERY
            except OSError:
                return

    # ---------------- telling ----------------

    def _tell(self, live: Live, state: str) -> None:
        """Orylunex shows it on the task's card. Nothing depends on it."""
        live.told, live.told_steps = self._steady(), live.steps.changes
        if not live.commits_only:
            self._telling.send(live.start, live.talk, state, live.steps.last())

    def _tell_stuck(self, task_id: int, agent: str = "") -> None:
        """On the card of a task that needs a person, under who has it or had it last."""
        task = self.state.task(task_id)
        rows = {t["id"]: m["agent"] for m in (self.view or {})["team"]["teammates"] for t in m["tasks"]}
        whose = agent or rows.get(task_id) or next(reversed(task.last), "")
        if whose:
            talk = task.talks.setdefault(whose, Talk(str(uuid.uuid4()), begun=False))
            self._telling.send(Start(whose, WORK, task_id), talk.id, "stuck")

    def _say_status(self, view: View, why: str) -> None:
        """One line when nothing goes on, and again only when it says something else."""
        if self.runs.live or view["paused"]:
            self._status = ""
            return
        line = idle_line(self.state, view, len(self.owner.questions), why)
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
                self.owner.say(f"{live.start.kind} {live.start.task or ''}: {type(exc).__name__}: {exc}")
        try:
            self._save()
        except OSError as exc:
            self.owner.say(f"the state could not be saved: {exc}")
