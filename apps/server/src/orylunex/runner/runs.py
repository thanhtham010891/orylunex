"""Starting and ending the runs: the text, the files and the lock of each, and what its end changes in the state."""

import os
import shutil
import signal
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orylunex.core.files import private_folder
from orylunex.runner import quota
from orylunex.runner.choose import Running, Start
from orylunex.runner.git import GitError, Repo
from orylunex.runner.inbox import Inbox
from orylunex.runner.orbitfile import Team
from orylunex.runner.owner import Owner
from orylunex.runner.places import Place, Places, StuckError, place_name
from orylunex.runner.processes import descendants, kill_left, signal_group, started_at
from orylunex.runner.server import Client
from orylunex.runner.session import Run, command, environment, extra_text, mcp, settings, write_files
from orylunex.runner.state import Lock, State, Talk
from orylunex.runner.steps import Steps

RESUMES = 3
KEEP_LOGS_DAYS = 30
SERVICE_WAITS = (60, 300, 900, 1800)
COMMIT = """\
You left work on task {task} that is not committed, or committed nothing, and the task was handed over. Look at \
`git status`: commit what belongs to the task on this branch, and undo the rest. Change nothing in Orylunex, then \
stop."""
AGAIN = "Your last session on this stopped before handing over: finish what is left, then hand over.\n\n"
RESUMED = "You go on with this work, from where your session was. Read what is new on the task first.\n\n"
INSTALLED = "The packages you added are installed: go on.\n\n"


@dataclass
class Live:
    """A run under way."""

    start: Start
    run: Run
    place: Place
    lock: Lock
    files: Path
    talk: str
    began: float  # on the clock that stops while the machine sleeps
    inbox: Inbox
    steps: Steps
    commits_only: bool = False
    to_stop: bool = False  # it was told to commit and stop
    told: float = 0  # when it was last said to the server
    told_steps: int = 0  # and how many changes of its steps it had then
    asked_for: int = 0  # the turn its notes were last asked for
    notes_after: float = 0  # not asked again before, as Orylunex gave none


class BusyError(Exception):
    """Something still works in that folder."""


class Runs:
    def __init__(
        self,
        repo: Repo,
        team: Team,
        state: State,
        owner: Owner,
        folder: Path,
        clients: dict[str, Client],
        *,
        claude: str,
        save: Callable[[], None],
        steady: Callable[[], float] = time.monotonic,
    ):
        self.repo, self.team, self.state, self.owner, self.clients = repo, team, state, owner, clients
        self.places = Places(repo, team, state, owner)
        self.places.meanwhile = self.end_overdue
        self.stopping: dict[str, float] = {}  # by talk: when a run was asked to end
        self.live: list[Live] = []
        self._claude, self._save, self._steady = claude, save, steady
        self._locks, self._files, self._logs = folder / "locks", folder / "runs", folder / "logs"
        for path in (self._locks, self._files, self._logs):
            private_folder(path)
        self._identity = _identity(repo)

    def running(self) -> list[Running]:
        return [Running(r.start.agent, r.start.step, r.start.task) for r in self.live]

    def env(self, tree: Path) -> dict[str, str]:
        return environment(self.team, tree, os.environ) | self._identity

    # ---------------- starting ----------------

    def launch(
        self, start: Start, note: Callable[[], None], actors: dict[str, int], *, commits_only: bool = False
    ) -> Live:
        """Starts a run. `note` puts its start in the state, saved before anything runs. Raises what `Places` does,
        BusyError, and what the server's client raises."""
        agent = self.team.agent(start.agent)
        name = f"task-{start.task}" if commits_only else place_name(start)
        lock = Lock(self._locks / f"{name}.lock")
        if not lock.take():
            raise BusyError(f"{name}: something still works there ({lock.path})")
        self.places.lock, self.owner.about = lock, start.task
        files, noted = self._files / uuid.uuid4().hex, False
        try:
            lock.note("")
            env = self.env(self.team.worktrees / name)
            place = self.places.commit_place(start.task or 0) if commits_only else self.places.of(start, env)
            text = self._text(start, place, actors, commits_only=commits_only)
            talk, resume = self._talk(start, place)
            inbox = Inbox(files / "inbox")
            write_files(
                files,
                settings(self.team, self.repo, place.tree, place.branch, start.step, inbox.folder),
                mcp(self.team, agent, start.task),
            )
            note()
            noted = not commits_only
            if start.step == "merge":
                self.state.merging = place.branch or ""
            self._save()
            if resume and not commits_only:
                text = (INSTALLED if place.goes_on else RESUMED) + text
            args = command(self._claude, text, agent, talk, resume=resume, files=files, team=self.team, step=start.step)
            self._drop_old_logs()
            log = self._logs / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{start.step}-{talk[:8]}.log"
            steps = Steps(self.team, place.tree.path)
            run = Run(args, place.tree.path, env, log, lock.fd or 0, steps)
            live = Live(start, run, place, lock, files, talk, self._steady(), inbox, steps, commits_only)
            self.live.append(live)  # at once: whatever comes now, it is ended with the others
        except BaseException:
            if noted:
                self._never_began(start)
            shutil.rmtree(files, ignore_errors=True)
            lock.free()
            raise
        finally:
            self.places.lock, self.owner.about = None, None
        with suppress(OSError):  # only the start after a kill reads it
            lock.note(f"{run.process.pid} {started_at(run.process.pid)}")
        about = f"task {start.task}" if start.task is not None else self.team.project
        self.owner.say(f"{agent.name}: {'commit' if commits_only else start.step} {about}")
        return live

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
        if start.step == "merge":
            self.state.merging = ""
        if start.task is None:
            self.state.pm.end = "cut"
            return
        task = self.state.task(start.task)
        task.last[start.agent].end = "cut"
        task.runs = max(0, task.runs - 1)
        talk = task.talks.get(f"{start.agent}:{start.step}")
        if talk is not None and not talk.resumed:
            talk.begun = False

    def stop(self, live: Live, why: str) -> None:
        if live.talk not in self.stopping:
            self.stopping[live.talk] = self._steady()
            live.run.stop(why)

    def end_overdue(self) -> None:
        """Tells the runs over their time to end."""
        for live in self.live:
            if not live.run.over and self._steady() - live.began > self.team.limits.minutes * 60:
                self.stop(live, "ok")

    def _text(self, start: Start, place: Place, actors: dict[str, int], *, commits_only: bool) -> str:
        if commits_only:
            return COMMIT.format(task=start.task)
        text = self.clients[start.agent].session_text(start.step, task=start.task, project=self.team.project)
        people = [
            f"{a.name} (actor {actors[a.id]}): {_does(self.team, a.id)}" for a in self.team.agents if a.id in actors
        ]
        facts = place.facts | {
            "The team": "; ".join(people),
            "The status that hands a task to whoever merges": self.team.merge_status,
        }
        missing = [
            w for w, d in (("reviews", "review"), ("tests", "test")) if all(a.does != d for a in self.team.agents)
        ]
        if missing:
            facts["Skip a status when it comes"] = f"nobody {' or '.join(missing)} in this team"
        return (
            (AGAIN if start.again else "")
            + text
            + extra_text(self.team, start.step, facts, self.team.agent(start.agent).allowed_tools)
        )

    def _talk(self, start: Start, place: Place) -> tuple[str, bool]:
        """The Claude Code session of the run, and whether it goes on with one it had. The PM's and a merge's are
        always new, but a merge that waited for its packages."""
        if start.task is None:
            return str(uuid.uuid4()), False
        talks, key = self.state.task(start.task).talks, f"{start.agent}:{start.step}"
        known = talks.get(key)
        if known is not None and not known.begun:
            known.begun = True
            return known.id, False
        if known is not None and known.resumed < RESUMES and (start.step != "merge" or place.goes_on):
            known.resumed += 1
            return known.id, True
        talks[key] = Talk(str(uuid.uuid4()))
        return talks[key].id, False

    # ---------------- ending ----------------

    def end(self, live: Live, now: float) -> str:
        """Ends a run that is over, or ends it now. Gives how it ended, for `choose.settle`; or "key". Interrupted, it
        is still one of the `live`, to be ended again."""
        outcome = live.run.end()
        self.live.remove(live)
        self.stopping.pop(live.talk, None)
        start, state = live.start, self.state
        quota.note(state.quota, outcome.windows)
        if live.run.log_lost:
            self.owner.say(
                f"{self.team.agent(start.agent).name}: the log of this run is not whole: {live.run.log_lost}"
            )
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
            self.owner.say(f"Claude does not answer: {outcome.said}")
        elif end == "ok":
            state.service = {}
        elif end == "error" and outcome.said:
            self.owner.say(f"{self.team.agent(start.agent).name}: {outcome.said}")
        entry = {"step": start.step, "agent": start.agent, "talk": live.talk, "tokens": outcome.tokens, "end": end}
        entry |= {"minutes": round((self._steady() - live.began) / 60, 1), "at": int(now)}
        if start.task is None:
            state.pm.log = [*state.pm.log[-199:], entry]
        else:
            try:
                self._end_of_task(live, entry, unknown=outcome.unknown_talk)
                if end == "ok" and start.step in ("develop", "merge") and self._wants_packages(live):
                    end = "install"
            except (GitError, OSError) as exc:  # met again, and told, when something next starts there
                self.owner.say(f"task {start.task}: {exc}")
        if outcome.unknown_talk or end in ("limit", "service"):
            end = "cut"
        shutil.rmtree(live.files, ignore_errors=True)
        live.lock.free()
        self._save()
        return end

    def _wants_packages(self, live: Live) -> bool:
        return self.places.packages_changed(live.place.tree, live.place.tree.path.name)

    def _end_of_task(self, live: Live, entry: dict[str, Any], *, unknown: bool) -> None:
        start, place = live.start, live.place
        task = self.state.task(start.task or 0)
        task.log.append(entry)
        if unknown:
            task.talks.pop(f"{start.agent}:{start.step}", None)
        last = task.last.get(start.agent)
        if last is not None and (taken := live.inbox.taken()):
            last.turn = max(last.turn, taken)
        if start.step == "merge":
            tip = self.repo.commit_of(place.branch or "")
            if tip is not None:
                self.state.tips[place.branch or ""] = tip
            self.state.merging = ""
        elif start.step != "develop" and (
            place.branch is None or self.repo.commit_of(place.branch) == place.commit
        ):  # else somebody committed there meanwhile: the owner is asked before the next run
            self.repo.reset(place.tree, place.branch, place.commit)
            task.clean = ""

    # ---------------- what a killed runner left ----------------

    def recover(self) -> None:
        """Ends the sessions a killed runner left, each known by its lock; then the state holds what they did."""
        for path in sorted(self._locks.glob("*.lock")):
            lock = Lock(path)
            if not lock.take():
                self._end_leftover(lock)
            lock.free()
        shutil.rmtree(self._files, ignore_errors=True)
        private_folder(self._files)
        if self.state.merging:
            tip = self.repo.commit_of(self.state.merging)
            if tip is not None:
                self.state.tips[self.state.merging] = tip
            self.state.merging = ""

    def _end_leftover(self, lock: Lock) -> None:
        pid, _, began = lock.read().partition(" ")
        name = lock.path.stem
        if not pid.isdecimal() or not began or started_at(int(pid)) != began:
            self.owner.say(f"{name}: a process still works there and is not known: end it yourself")
            return
        self.owner.say(f"{name}: ends the session a killed runner left")
        left = descendants(int(pid))
        for number in (signal.SIGTERM, signal.SIGKILL):
            signal_group(int(pid), number)
            for _ in range(50):
                if lock.take():
                    kill_left(left)
                    return
                time.sleep(0.1)
        kill_left(left)


def _does(team: Team, agent_id: str) -> str:
    agent = team.agent(agent_id)
    words = {"develop": "develops", "review": "reviews", "test": "tests", "plan": "the PM"}[agent.does]
    return f"{words} and merges" if team.merges(agent) else words


def _identity(repo: Repo) -> dict[str, str]:
    """Who the sessions commit as: the owner, whose own settings of git are out of the sessions' reach."""
    found = {"GIT_CONFIG_GLOBAL": "/dev/null"}
    for name in ("name", "email"):
        value = repo.setting(f"user.{name}")
        if not value:
            raise StuckError(f"git does not know who you are: set user.{name} with git config")
        found |= {f"GIT_AUTHOR_{name.upper()}": value, f"GIT_COMMITTER_{name.upper()}": value}
    return found
