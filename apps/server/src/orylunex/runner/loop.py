"""The runner at work: asks what is ready, starts what may start, and follows each run to its end. One thread decides
everything; the others only put what they hear in its queue."""

import signal
import time
import traceback
from collections.abc import Callable
from contextlib import suppress
from queue import Empty, Queue

from orylunex.core.machine import on_this_machine
from orylunex.runner import choose, quota
from orylunex.runner.asking import LONGEST_WAIT, Asking
from orylunex.runner.choose import WORK, Member, Start, View
from orylunex.runner.commits import GitError
from orylunex.runner.ending import TeamEndsError, is_disk_full, unforeseen
from orylunex.runner.git import OutError, Repo
from orylunex.runner.guard import StuckError
from orylunex.runner.merging import Code
from orylunex.runner.notes import end_taken, pass_notes
from orylunex.runner.outside import Outside
from orylunex.runner.owner import Owner
from orylunex.runner.places import WaitsError
from orylunex.runner.probe import logged_in
from orylunex.runner.runs import BusyError, Live, NotNowError, Runs
from orylunex.runner.server import AT_THE_END, Client, NotFoundError, PausedError, RefusedError, UnavailableError
from orylunex.runner.state import State, Store
from orylunex.runner.status import idle_line
from orylunex.runner.team import Team
from orylunex.runner.telling import Telling

SAY_EVERY = 60
SAY_STEPS_EVERY = 2
PAUSE_GRACE = 120
STOP_GRACE = 30
KILL_AFTER = 10
ASIDE = 60
"""Seconds before a start that found its folder busy is tried again."""
LONG = 20
"""Seconds of `setup` after which nothing more starts in the same round."""
BUSY_ROUNDS = 5
"""How many times in a row, before its task is stuck."""
PAUSED = "The team's runner: the agents of this project were paused."
STOPPING = "The team's runner: the team is being stopped."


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
        outside: Outside | None = None,
    ):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        self.client = client or Client(team.server, team.lead, is_here=on_this_machine(team.server))
        self.events: Queue[tuple[str, str]] = Queue()
        self.failed = ""  # why the team stops by itself, and the code of that for the web app
        self.failed_code = "unknown"
        self.idle = ""  # why nothing runs
        self.sandbox_holds: Callable[[], bool] = lambda: True  # start.Watch
        self._outside = outside or Outside()
        self._at_once = False  # whether its sessions get no time to commit then
        self._claude = claude
        self._clock, self._steady = clock, steady
        self._store = store
        self._paused_at: float | None = None
        self._aside: dict[tuple[str, int | None], float] = {}  # what found its folder busy, and until when
        self._lost: dict[int | None, int] = {}  # by task: how many runs in a row Orylunex ended
        self._busy: dict[int, int] = {}  # by task: how many times in a row
        self.asking = Asking(team, state, owner, self.client, steady)
        self._telling = Telling(team, state, self.client, self.asking.closed, steady, LONGEST_WAIT)
        self.runs = Runs(
            repo,
            team,
            state,
            owner,
            store.folder,
            self.client,
            claude=claude,
            save=self._save,
            closed=self.asking.closed,
            steady=steady,
            gate=self._outside.gate,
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
        if self.asking.refused and not self.failed:
            self.failed, self.failed_code = self.asking.refused, self.asking.code
        return view

    def listen(self) -> None:
        self.asking.listen(self.events)

    def take(self, kind: str, value: str) -> None:
        if kind == "ring":
            self.asking.due = True
        elif kind in ("open", "closed"):
            self.asking.stream = kind == "open"
        elif self._outside.heard(self, kind, value):
            self._save()

    # ---------------- one round ----------------

    def tick(self) -> None:
        self._follow_runs()
        self.ask()
        view = self.view
        if view is None or self.failed:
            return
        self.runs.end_strangers(choose.members(view, self.team))
        self._look(view)
        unfinished = {m["id"] for m in view["milestones"]}
        if self.runs.places.base.look(set(view["finished"]), unfinished, wait=self._outside.is_reading()):
            self._outside.milestone_finished()
        self._pause(view)
        pass_notes(view, self.runs.live, self.client, self.asking)
        end_taken(view, self.runs, self._steady())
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
        if self.asking.closed() or self.view is not view or not self.sandbox_holds():
            return
        may = quota.allowance(self.state.quota, self.team.quota, self._clock())
        self._aside = {k: until for k, until in self._aside.items() if until > self._steady()}
        running, held = self.runs.running(), self.code.unreported
        self.runs.places.installing = 0
        chosen = choose.choose(self.state, self.team, view, running, may, self._clock(), self._aside, held)
        for start in chosen:
            self._begin(start, view)
            slow = self.runs.places.installing > LONG
            self.asking.due |= slow  # what is so now is asked first
            if self.asking.closed() or slow:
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
        waits = self.state.task(task_id).waits_owner or (worker, task_id) in self._aside
        if waits or at_work >= (1 if may.single else self.team.limits.sessions):
            return ""
        start = Start(worker, WORK, task_id, milestone=self.state.task(task_id).milestone)
        try:
            self.runs.launch(start, lambda: None, self._member(start, view), view, commits_only=True)
        except WaitsError:
            self._wait_for_owner(start, view)
        except NotNowError:
            return ""
        except (BusyError, OutError) as exc:
            return self._found_busy(start, exc)
        except (StuckError, GitError, OSError, ValueError) as exc:
            return str(exc)
        return ""

    # ---------------- starting ----------------

    def _member(self, start: Start, view: View) -> Member:
        return choose.members(view, self.team)[start.agent]

    def _begin(self, start: Start, view: View) -> None:
        def note() -> None:
            choose.begin(self.state, start, view, self._clock())

        try:
            self._telling.of(self.runs.launch(start, note, self._member(start, view), view), "running")
            self.owner.over(f"busy:{start.task}")
            self.owner.forget(start.task or 0)  # what it waited for is no longer so
            self._busy.pop(start.task or 0, None)
        except WaitsError:
            self._wait_for_owner(start, view)
        except NotNowError:
            return
        except (BusyError, OutError) as exc:
            if never := self._found_busy(start, exc):
                self._stick(start, view, StuckError(never))
        except UnavailableError as exc:
            self.asking.no_answer(exc)
        except (NotFoundError, RefusedError, PausedError):
            self.asking.due = True  # it changed hands, or was paused, meanwhile
            self._aside[(start.agent, start.task)] = self._steady() + 1
        except (StuckError, GitError, OSError, ValueError) as exc:  # ValueError: a name no program can be given
            self._stick(start, view, exc)
        self._save()

    def _found_busy(self, start: Start, why: Exception) -> str:
        """Its folder is tried again after a while. Gives why it is no more, for a task found busy again and again."""
        self._aside[(start.agent, start.task)] = self._steady() + ASIDE
        self.owner.once(str(why), f"busy:{start.task}", task=start.task)
        rounds = self._busy.pop(start.task or 0, 0) + isinstance(why, BusyError)
        if start.task is None or rounds < BUSY_ROUNDS:
            self._busy[start.task or 0] = rounds
            return ""
        return f"{why}: end it"

    def _wait_for_owner(self, start: Start, view: View) -> None:
        """Until an answer of an admin, or until somebody does something about the task."""
        if start.task is not None:
            task = self.state.task(start.task)
            task.waits_owner = True
            task.waited = choose.as_it_is(view, start.task, start.turn)

    def _stick(self, start: Start, view: View, why: Exception) -> None:
        if is_disk_full(why):  # no task is to blame
            raise why
        if start.task is None:
            self.state.lead.end, self.state.lead.after = "again", self._clock() + choose.LEAD_RETRY_AFTER[-1]
            self.owner.say(f"{view['name']} cannot start: {why}", bad=True)
            return
        tip, said = self.runs.places.tip_of(start.task), why.said if isinstance(why, StuckError) else ""
        choose.stick(self.state, view, start.task, start.turn, str(why), tip, said)
        self._say_stuck(start.task)

    def _say_stuck(self, task_id: int) -> None:
        stuck = self.state.task(task_id).stuck or {}
        then = "Comment on it, or change it, to try again" if stuck["only_person"] else "The PM is told"
        self.owner.say(f"task {task_id} is stuck: {stuck['reason']}", task=task_id, bad=True, then=then)

    def _tell_people(self) -> None:
        """Of the tasks that nobody but a person moves on now."""
        for task_id in choose.for_people(self.state):
            if not (self.state.task(task_id).stuck or {})["only_person"]:
                words = f"task {task_id} is stuck, and the PM left it so"
                self.owner.say(words, task=task_id, bad=True, then="Comment on it, or change it")
            self._save()
        self._telling.people(self.view, self.code.for_people())

    # ---------------- runs under way ----------------

    def _follow_runs(self) -> None:
        now = self._steady()
        self.runs.watch()
        for live in list(self.runs.live):
            quota.note(self.state.quota, live.run.outcome.windows)
            asked = self.runs.stopping.get(live.talk)
            if live.run.over or (asked is not None and now - asked > KILL_AFTER):
                self._end(live)
            elif now - live.told > (SAY_STEPS_EVERY if self._telling.has_news(live) else SAY_EVERY):
                self._telling.of(live, "running")

    def _end(self, live: Live) -> None:
        start, name = live.start, self.state.name(live.start.agent)
        end = self.runs.end(live, self._clock())
        if not self.asking.closed() and not self.runs.close(live.session) and self.asking.last:
            self.asking.no_answer(UnavailableError("Orylunex does not answer"))
        if end == "key":
            self.failed = f"{live.run.outcome.why}: the team works on the subscription only. Log in with claude /login"
            end, self._at_once, self.failed_code = "cut", True, "key"
        elif end == "error" and not logged_in(self._claude, self.runs.env(live.place.tree.path)):
            self.failed = "Claude Code is not logged in any more: log in with claude /login, then start again"
            end, self.failed_code = "cut", "login"  # it counts against no task
        if live.commits_only:
            if end != "cut":
                self.state.task(start.task or 0).leftover = "asked"
            self.owner.say("committed" if end != "cut" else "was cut off", who=name, task=start.task)
            self._save()
            return
        view = self._ask_now()
        if view is not None and view["changes_left"] <= 0:
            end = "cut"
        self._lost[start.task] = self._lost.get(start.task, 0) + 1 if live.lost else 0
        if self._lost[start.task] > 1 and not live.to_stop and end == "cut":  # once is chance, twice a failure
            end = "error"
        if live.to_stop and end == "ok":
            end = "asked"
        tip = self.runs.places.tip_of(start.task) if start.task is not None else ""
        said = choose.settle(self.state, self.team, start, end, view, self._clock(), tip)
        bad = end == "error" or said.startswith("stuck")
        self.owner.say("ended" if said == "ended" else f"ended: {said}", who=name, task=start.task, bad=bad)
        self._save()
        self.asking.due = True
        if said.startswith("stuck") and start.task is None:
            self._telling.send(start, live.talk, "stuck", live.steps.last())
        else:
            self._telling.of(live, "failed" if bad else "ended")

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
            self.owner.say(f"task {task_id}: {exc}", task=task_id, bad=True)
        else:
            if left:
                words = f"task {task_id} is closed with commits that are not merged: they stay on its branch"
                self.owner.say(words, task=task_id)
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
            self.runs.ask_to_stop(PAUSED)
        elif self._steady() - self._paused_at > PAUSE_GRACE:
            for live in self.runs.live:
                self.runs.stop(live, "cut")

    def _say_status(self, view: View, why: str) -> None:
        """One line when nothing goes on, and again only when it says something else."""
        if self.runs.live or view["paused"]:
            self.idle = ""
            return
        line = idle_line(self.state, view, why, self._clock())
        if line != self.idle:
            self.idle = line
            self.owner.say(line)

    # ---------------- from start to end ----------------

    def run(self) -> None:
        """Until a Stop, which is an interrupt, or an end of its own. However it ends, no session is left behind."""
        try:
            while not self.failed:
                self._outside.before_a_round()
                self.tick()
                self._outside.after_a_round(self)
                self._hear()
        except KeyboardInterrupt:
            pass
        except TeamEndsError as exc:
            self.failed, self.failed_code = str(exc), exc.kind
        except Exception as exc:
            self.owner.trace(traceback.format_exc())
            self.failed_code, self.failed = unforeseen(exc)
            self._at_once = self.failed_code != "disk"
        self.stop()

    def _hear(self) -> None:
        try:
            self.take(*self.events.get(timeout=1))
            while True:
                self.take(*self.events.get_nowait())
        except Empty:
            pass

    def stop(self) -> None:
        """The running sessions get a while to end by themselves; an interrupt meanwhile ends them at once."""
        try:
            self._outside.stopping(self)
            if self.runs.live:
                self.owner.say(f"stopping: {len(self.runs.live)} sessions end within {STOP_GRACE} seconds")
            self.runs.ask_to_stop(STOPPING)
            until = self._steady() + (0 if self._at_once else STOP_GRACE)
            while any(not r.run.over for r in self.runs.live) and self._steady() < until:
                time.sleep(0.2)
        except KeyboardInterrupt:
            pass
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, signal.SIG_IGN)
        self.runs.end_all(KILL_AFTER)  # first: what is asked of Orylunex below can take long
        self._outside.stopped()
        self.asking.last, self.client.timeout = True, AT_THE_END
        with suppress(OSError):  # said below
            self._save()
        for live in list(self.runs.live):
            try:
                self._end(live)
            except Exception as exc:  # the others are ended all the same
                words, name = f"its end: {type(exc).__name__}: {exc}", self.state.name(live.start.agent)
                self.owner.say(words, who=name, task=live.start.task, bad=True)
        with suppress(Exception):  # the sessions are ended by now: nothing may fail here
            self._telling.people(self.view, self.code.for_people())
        try:
            self._save()
        except OSError as exc:
            self.owner.say(f"the state could not be saved: {exc}", bad=True)
