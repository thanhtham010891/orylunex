"""Starting and ending the runs: the text, the files and the lock of each, and what its end changes in the state."""

import os
import shutil
import signal
import time
import uuid
from collections.abc import Callable, Container
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from orylunex.core.files import private_folder
from orylunex.runner import facts, quota
from orylunex.runner.choose import Member, Running, Start, View
from orylunex.runner.commits import GitError
from orylunex.runner.gate import Gate
from orylunex.runner.git import Repo
from orylunex.runner.inbox import Inbox
from orylunex.runner.interrupts import whole
from orylunex.runner.leftover import end_leftovers, who_holds
from orylunex.runner.owner import Owner
from orylunex.runner.places import Place, Places, place_name
from orylunex.runner.processes import (
    Processes,
    holders,
    processes,
    started_at,
)
from orylunex.runner.server import Client, NotFoundError, PausedError, RefusedError, UnavailableError
from orylunex.runner.session import NO_MCP, Run, command, environment, extra_text, mcp, settings, write_files
from orylunex.runner.state import Lock, State, Talk
from orylunex.runner.steps import Steps
from orylunex.runner.team import Team

RESUMES = 3
LOOK_EVERY = 1
RENEW_EVERY, RENEW_AGAIN = 300, 60
"""Seconds: the token of a session lives for 15 minutes."""
KEEP_LOGS_DAYS = 30
SERVICE_WAITS = (60, 300, 900, 1800)
COMMIT = """\
You handed task {task} over and left work that is not committed: for whoever has it now, it does not exist. Look at \
`git status`: commit what belongs to the task on this branch, and undo the rest. Change nothing in Orylunex, then \
stop."""
COMMIT_AND_STOP = "Commit what is whole on this branch, then stop."
AGAIN = {
    "work": "Your last session on this stopped, and the task is still yours: finish what is left, then assign it to"
    " whoever should have it next.\n\n",
    "lead": "Your last session ended, and what is in `my_work` still waits for you.\n\n",
}
RESUMED = "You go on with this work, from where your session was. Read what is new on the task first.\n\n"
INSTALLED = "The packages you added are installed: go on.\n\n"


@dataclass
class Live:
    """A run under way."""

    start: Start
    run: Run
    place: Place
    lock: Lock
    session: int | None  # its number in Orylunex, None for one that only commits
    files: Path
    talk: str
    began: float  # on the clock that stops while the machine sleeps
    inbox: Inbox
    steps: Steps
    commits_only: bool = False
    renewed: float = 0  # when its token was last renewed
    to_stop: bool = False  # it was told to stop
    taken: float = 0  # when it was told that a person took its task
    lost: bool = False  # Orylunex ended its session
    told: float = 0  # when it was last said to the server
    told_steps: int = 0  # and how many changes of its steps it had then
    asked_for: int = 0  # the turn its notes were last asked for
    notes_after: float = 0  # not asked again before, as Orylunex gave none


class BusyError(Exception):
    """Something still works in that folder."""


class NotNowError(Exception):
    """No session may start now."""


class Runs:
    def __init__(
        self,
        repo: Repo,
        team: Team,
        state: State,
        owner: Owner,
        folder: Path,
        client: Client,
        *,
        claude: str,
        save: Callable[[], None],
        closed: Callable[[], bool] = lambda: False,
        steady: Callable[[], float] = time.monotonic,
        gate: Gate | None = None,
    ):
        self.repo, self.team, self.state, self.owner, self.client = repo, team, state, owner, client
        self.places = Places(repo, team, state, owner)
        self.places.meanwhile, self.places.save, self.places.outputs = self.watch, save, folder / "logs"
        self._looked = 0.0  # when the processes were last looked at
        self.gate = gate  # asked before each session, when others share the account
        self._closed = closed  # whether Orylunex does not answer now
        self.stopping: dict[str, float] = {}  # by talk: when a run was asked to end
        self.live: list[Live] = []
        self._claude, self._save, self._steady = claude, save, steady
        self._locks, self._files, self._logs = folder / "locks", folder / "runs", folder / "logs"
        for path in (self._locks, self._files, self._logs):
            private_folder(path)

    def running(self) -> list[Running]:
        return [Running(r.start.agent, r.start.task) for r in self.live]

    def env(self, tree: Path) -> dict[str, str]:
        return environment(self.team, tree, os.environ) | self.places.identity

    # ---------------- starting ----------------

    def launch(
        self, start: Start, note: Callable[[], None], who: Member, view: View, *, commits_only: bool = False
    ) -> Live:
        """Starts a run. `note` puts its start in the state, saved before anything runs. Raises what `Places` does,
        BusyError, NotNowError, and what the server's client raises."""
        name = place_name(start)
        lock = Lock(self._locks / f"{name}.lock")
        if not lock.take():
            raise BusyError(f"{name}: {who_holds(lock)} still works there ({lock.path})")
        if self.gate is not None and not self.gate.take():
            lock.free()
            raise NotNowError
        self.places.lock, self.owner.about = lock, start.task
        files, noted, session = self._files / uuid.uuid4().hex, False, None
        talk, resume = "", False
        try:
            lock.note("")
            env = self.env(self.team.worktrees / name)
            place = self.places.commit_place(start.task or 0) if commits_only else self.places.of(start, env)
            token, tools, text = "", NO_MCP, COMMIT.format(task=start.task)
            if not commits_only:  # last of what can fail: from here on, the code of the task is not known
                opened = self.client.open_session(self.team.project, start.kind, who.actor, start.task)
                session, token, tools = opened.number, opened.token, mcp(self.team, opened.agent, opened.token)
                text = self._text(start, place, opened.text, view)
            talk, resume = self._talk(start)
            inbox = Inbox(files / "inbox")
            write_files(files, settings(self.team, self.repo, place.tree, inbox.folder), tools)
            last = self.state.task(start.task).last.get(start.agent) if start.task is not None else None
            installed = last is not None and last.install
            note()
            noted = not commits_only
            self._save()
            if resume and not commits_only:
                text = (INSTALLED if installed else RESUMED) + text
            args = command(
                self._claude, text, who.model, talk, resume=resume, files=files, team=self.team, kind=start.kind
            )
            self._drop_old_logs()
            log = self._logs / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{talk[:8]}.log"
            step = partial(self._did, who.name, start.task)
            steps = Steps(self.team, place.tree.path, token, step)
            with whole():
                run = Run(args, place.tree.path, env, log, lock.fd or 0, steps)
                now = self._steady()
                live = Live(start, run, place, lock, session, files, talk, now, inbox, steps, commits_only, now)
                self.live.append(live)
                with suppress(OSError):  # only the start after a kill reads it
                    lock.note(f"{run.process.pid} {started_at(run.process.pid)}")
        except BaseException:
            if any(r.talk == talk for r in self.live):  # it runs: it is ended with the others
                raise
            if noted:
                self._never_began(start)
            self.close(session)
            shutil.rmtree(files, ignore_errors=True)
            lock.free()
            if self.gate is not None:
                self.gate.give_back()
            raise
        finally:
            self.places.lock, self.owner.about = None, None
        self.owner.say("commits what is left" if commits_only else "starts", who=who.name, task=start.task)
        return live

    def _did(self, who: str, task: int | None, text: str, failed: bool, how: str) -> None:
        self.owner.step(text, who, task, failed=failed, how=how)

    def end_strangers(self, team: Container[str]) -> None:
        """The session of a teammate that was dismissed: every call it makes is refused. Its branch stays."""
        for live in self.live:
            if live.start.agent not in team and live.talk not in self.stopping:
                name = self.state.name(live.start.agent)
                self.owner.say("left the team: its session ends", who=name, task=live.start.task)
                self.stop(live, "cut")

    def close(self, session: int | None) -> bool:
        """The token of a session opens nothing any more. Best-effort: it ends by itself within a quarter of an hour.
        False when Orylunex does not answer."""
        if session is not None:
            try:
                self.client.end_session(session)
            except UnavailableError:
                return False
            except (NotFoundError, PausedError, RefusedError):
                pass
        return True

    def _drop_old_logs(self) -> None:
        """A log can be 10 MB, and each run leaves one."""
        long_ago = time.time() - KEEP_LOGS_DAYS * 86400
        at_work = {r.run.log for r in self.live}  # old too, after a long sleep of the machine
        for log in set(self._logs.glob("*.log")) - at_work:
            with suppress(OSError):  # it goes another time
                if log.lstat().st_mtime < long_ago:
                    log.unlink()

    def _never_began(self, start: Start) -> None:
        """Its start was noted and it did not run: it counts for nothing, and is not taken for one at work."""
        if start.task is None:
            self.state.lead.end = "cut"
            return
        task = self.state.task(start.task)
        task.last[start.agent].end = "cut"
        task.runs = max(0, task.runs - 1)
        talk = task.talks.get(start.agent)
        if talk is not None and not talk.resumed:
            talk.begun = False

    def ask_to_stop(self, why: str) -> None:
        for live in self.live:
            with suppress(OSError):  # it is ended a little later anyway
                live.inbox.put(0, f"{why} {'Stop.' if live.start.task is None else COMMIT_AND_STOP}")
            live.to_stop = True

    def stop(self, live: Live, why: str, now: Processes | None = None) -> None:
        if live.talk not in self.stopping:
            self.stopping[live.talk] = self._steady()
            live.run.stop(why, now)

    def end_all(self, within: float) -> None:
        """Ends every session, with `within` seconds for all of them together. What they did is looked at after it."""
        now, until = processes(), self._steady() + within
        for live in self.live:
            with suppress(Exception):  # ended below all the same
                if not live.run.over:
                    self.stop(live, "cut", now)
        while any(not r.run.over for r in self.live) and self._steady() < until:
            time.sleep(0.1)
        for live in self.live:
            with suppress(Exception):  # it is tried once more when its end is noted
                live.run.kill()

    def watch(self) -> None:
        """What the runs need whatever else goes on: what they started is noted, their tokens are renewed, and those
        over their time are told to end."""
        look = bool(self.live) and self._steady() - self._looked >= LOOK_EVERY
        if look:
            self._looked, now = self._steady(), processes()
        for live in self.live:
            if look:
                live.run.look(now)
            if not live.run.over and self._steady() - live.began > self.team.limits.minutes * 60:
                self.stop(live, "ok")
            if live.session is not None and self._steady() - live.renewed > RENEW_EVERY and not self._closed():
                self._renew(live, live.session)

    def _renew(self, live: Live, session: int) -> None:
        live.renewed = self._steady()
        try:
            self.client.renew(session)
        except NotFoundError:
            if not live.run.over:
                name = self.state.name(live.start.agent)
                self.owner.say("Orylunex ended its session", who=name, task=live.start.task)
                live.lost = True
                self.stop(live, "cut")
        except (UnavailableError, PausedError, RefusedError):
            live.renewed -= RENEW_EVERY - RENEW_AGAIN

    def _text(self, start: Start, place: Place, told: str, view: View) -> str:
        if start.task is None:
            known = facts.of_lead(self.repo, self.team, self.state, place, view)
        else:
            known = facts.of_work(self.repo, self.team, self.state, place, start.task, start.milestone)
        return AGAIN[start.kind] * start.again + told + extra_text(self.team, start.kind, known)

    def _talk(self, start: Start) -> tuple[str, bool]:
        """The Claude Code session of the run, and whether it goes on with one the teammate had on this task. The
        lead's is always new."""
        if start.task is None:
            return str(uuid.uuid4()), False
        talks = self.state.task(start.task).talks
        known = talks.get(start.agent)
        if known is not None and not known.begun:
            known.begun = True
            return known.id, False
        if known is not None and known.resumed < RESUMES:
            known.resumed += 1
            return known.id, True
        talks[start.agent] = Talk(str(uuid.uuid4()))
        return talks[start.agent].id, False

    # ---------------- ending ----------------

    def end(self, live: Live, now: float) -> str:
        """Ends a run that is over, or ends it now. Gives how it ended, for `choose.settle`; or "key". Interrupted, it
        is still one of the `live`, to be ended again."""
        outcome = live.run.end()
        self.live.remove(live)
        if self.gate is not None:
            self.gate.give_back()
        self.stopping.pop(live.talk, None)
        start, state = live.start, self.state
        say = partial(self.owner.say, who=state.name(start.agent), task=start.task)
        for text in live.steps.cut_off():
            self.owner.step(f"{text} (cut off)", state.name(start.agent), start.task, failed=False)
        quota.note(state.quota, outcome.windows)
        if live.run.log_lost:
            say(f"the log of this run is not whole: {live.run.log_lost}", bad=True)
        end = outcome.end
        if end == "limit":
            quota.limited(state.quota, outcome.limit, now)
            self.owner.say("the usage limit was reached: the team waits")
        elif end == "service":
            began = now - (self._steady() - live.began)
            if began >= state.service.get("at", 0):  # else it met the same failure as the one that was noted
                tries = int(state.service.get("tries", 0))
                wait = SERVICE_WAITS[min(tries, len(SERVICE_WAITS) - 1)]
                state.service = {"tries": tries + 1, "after": now + wait, "at": now}
            self.owner.say("Claude does not answer: the team waits, and tries again", bad=True)
        elif end == "ok":
            state.service = {}
        elif end == "error":
            steps = f"A click on #{start.task} shows its steps before that. " * (start.task is not None)
            where = f"{steps}All it did is in {live.run.log}"
            say(f"its session failed: {outcome.why}", bad=True, then=where)
        entry = {"agent": start.agent, "talk": live.talk, "tokens": outcome.tokens, "end": end}
        entry |= {"minutes": round((self._steady() - live.began) / 60, 1), "at": int(now)}
        if start.task is None:
            state.lead.log = [*state.lead.log[-199:], entry]
        else:
            try:
                self._end_of_task(live, entry, unknown=outcome.unknown_talk)
                if end == "ok" and not live.commits_only and self._wants_packages(live):
                    end = "install"
            except (GitError, OSError) as exc:  # met again, and told, when something next starts there
                self.owner.say(f"task {start.task}: {exc}", task=start.task, bad=True)
        if outcome.unknown_talk or end in ("limit", "service"):
            end = "cut"
        shutil.rmtree(live.files, ignore_errors=True)
        live.lock.free()
        if live.lock.take():
            live.lock.free()
        else:  # started too late to be seen: whoever has the lock has it from this session
            for pid in holders(live.lock.path):
                with suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGKILL)
        self._save()
        return end

    def _wants_packages(self, live: Live) -> bool:
        return self.places.packages_changed(live.place.tree, live.place.tree.path.name)

    def _end_of_task(self, live: Live, entry: dict[str, Any], *, unknown: bool) -> None:
        start = live.start
        task = self.state.task(start.task or 0)
        task.log.append(entry)
        self.places.tip_of(start.task or 0)  # the repository has its commits from now on
        if unknown:
            task.talks.pop(start.agent, None)
        last = task.last.get(start.agent)
        if last is not None and (taken := live.inbox.taken()):
            last.turn = max(last.turn, taken)

    # ---------------- what a killed runner left ----------------

    def recover(self) -> None:
        """Ends the sessions a killed runner left, each known by its lock; then the state holds what they did."""
        end_leftovers(self._locks, self.owner.say)
        shutil.rmtree(self._files, ignore_errors=True)
        private_folder(self._files)
        if self.state.merging:
            tip = self.repo.commit_of(self.state.merging)
            if tip is not None:
                self.state.tips[self.state.merging] = tip
            self.repo.unlock(self.state.merging)
            self.state.merging = ""
