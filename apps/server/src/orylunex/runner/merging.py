"""The code of the tasks: told to Orylunex once a session ended and its work is committed, and merged into the branch of
its milestone once the task may be closed. So a task that is closed is merged, and nobody closes one whose code is not
known. The merge checks nothing out and runs nothing of the project."""

import time
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from orylunex.runner.choose import View, is_persons, open_tasks, stick
from orylunex.runner.commits import ConflictError, GitError, milestone_branch, task_branch
from orylunex.runner.git import OutError, Repo
from orylunex.runner.guard import StuckError
from orylunex.runner.owner import Owner
from orylunex.runner.places import Places, UncommittedError, WaitsError
from orylunex.runner.server import Client, NotFoundError
from orylunex.runner.state import State

LEFT = "its session handed it over and left work that is not committed"
ASIDE = 60
SOON = 10
"""Seconds before a merge that waits for an answer, or work that is not committed, is looked at again."""
MERGE_WITHIN = 30
"""Seconds: Orylunex holds a task for its merge for a minute."""
GIVE_BACKS = 3
MOST_FILES, LONGEST_NAME = 1_000, 300
"""How many names of files Orylunex takes, and how long."""


class Code:
    def __init__(
        self, repo: Repo, state: State, owner: Owner, places: Places, client: Client, steady: Callable[[], float]
    ):
        self._repo, self._state, self._owner, self._places = repo, state, owner, places
        self._client, self._steady = client, steady
        self.unreported: set[int] = set()  # the tasks whose code Orylunex waits for
        self._asked: dict[int, int] = {}  # by proposal, the task whose merge the owner was asked about
        self._stopped: dict[int, int] = {}  # by proposal, the task whose merge fails until a person does something
        self._failed = Counter[int]()  # by proposal, how often in a row git or the disk failed
        self._aside: dict[int, float] = {}  # the proposals that could not be merged, and until when
        # Those that wait for an answer: until when they are not looked at, how many answers there were, the commit.
        self._waits: dict[int, tuple[float, int, str]] = {}
        self._left: dict[int, float] = {}  # the tasks with work that is not committed, and until when
        self._out: dict[int, float] = {}  # the tasks whose branch the owner has checked out, and until when
        self._given_back = Counter[str]()  # the commits refused, or in conflict (with what), and how often
        self._unfit: set[str] = set()  # the commits that were given back as nobody may use them

    # ---------------- what a session left ----------------

    def report(self, view: View, at_work: set[int], ask_for_commit: Callable[[int, str], str]) -> list[int]:
        """Tells the code of the tasks nobody works on. When a session handed its task over and left work there,
        `ask_for_commit` starts it once more for that, as soon as something may start; it gives why that can never be.
        Gives the tasks that are stuck because of it."""
        stuck = []
        out = {task_id for task_id, until in self._out.items() if until > self._steady()}
        self._left = {i: until for i, until in self._left.items() if until > self._steady() and i not in at_work}
        for task_id in sorted(self.unreported - at_work - out):
            task = self._state.task(task_id)
            try:
                if task_id in self._left:  # as it was a moment ago: only the session is tried again
                    raise UncommittedError
                self._client.code(task_id, self._places.code_of(task_id, self._home(view, task_id)))
                self._owner.over(f"out-task:{task_id}")
                if open_tasks(view).get(task_id, {}).get("assignee") == view["actor"]:
                    self._state.lead.reported = True
            except UncommittedError:
                worker = task.log[-1]["agent"] if task.log else ""
                if task.stuck is not None or task.leftover == "left" or self._goes_on(view, task_id, worker):
                    pass
                else:
                    ask = task.leftover == "" and worker in _teammates(view)
                    never = ask_for_commit(task_id, worker) if ask else LEFT
                    if not never:
                        self._left.setdefault(task_id, self._steady() + SOON)
                        continue
                    task.leftover = "left"
                    if is_persons(open_tasks(view).get(task_id, {})):  # nobody of the team goes on there
                        self._owner.say(f"{never}: it stays in the folder of the task", task=task_id, bad=True)
                    else:
                        self._stick(view, task_id, never)
                        stuck.append(task_id)
            except OutError as exc:  # until the owner switches to another branch
                self._out[task_id] = self._steady() + ASIDE
                self._owner.once(f"task {task_id}: {exc}", f"out-task:{task_id}", task=task_id, bad=True)
                continue
            except (StuckError, GitError, OSError, ValueError) as exc:  # until its code is known, nobody can close it
                if task.stuck is None:
                    self._stick(view, task_id, str(exc))
                    stuck.append(task_id)
            except NotFoundError:  # it is finished, or gone
                pass
            self.unreported.discard(task_id)
        return stuck

    def _stick(self, view: View, task_id: int, reason: str) -> None:
        rows = {t["id"]: t["turn"] for m in view["team"]["teammates"] for t in m["tasks"]}
        stick(self._state, view, task_id, rows.get(task_id, 0), reason, self._places.tip_of(task_id))

    def _home(self, view: View, task_id: int) -> int | None:
        now = next((m["id"] for m in view["milestones"] for t in m["open"] if t["id"] == task_id), None)
        return now if now is not None else self._state.task(task_id).milestone

    def _goes_on(self, view: View, task_id: int, worker: str) -> bool:
        """Whether who left the work there still has the task: it is no hand-over. Without a log nobody knows who did,
        and whoever has the task finds it."""
        assignee = open_tasks(view).get(task_id, {}).get("assignee")
        mates = _teammates(view)
        return assignee in ([mates.get(worker)] if worker else mates.values()) and assignee is not None

    def tell_unmerged(self) -> None:
        """On a task somebody closed though its code is not merged."""
        for task_id, task in self._state.tasks.items():
            if task.unmerged:
                with suppress(NotFoundError):  # it is open again, or in the trash
                    self._client.unmerged(task_id, task.unmerged)
                task.unmerged = ""
                self._places.save()

    # ---------------- the merges that were agreed ----------------

    def for_people(self) -> set[int]:
        """The tasks whose merge fails."""
        return set(self._stopped.values())

    def merge(self, view: View, at_work: set[int]) -> bool:
        """Merges what was agreed, one task after the other in that order; one the owner is asked about holds back no
        other. Whether something changed in Orylunex."""
        agreed = {m["proposal"]: m for m in view["team"]["merges"]}
        for proposal in [p for p in self._asked if p not in agreed]:
            self._answered(proposal)
        for task in self._owner.holds_back() - {m["task"] for m in agreed.values()}:
            if self._state.task(task).waited is None:  # asked before a start of the runner, for a merge that is dropped
                self._owner.forget(task)
        self._stopped = {p: task for p, task in self._stopped.items() if p in agreed}
        now, answers = self._steady(), self._owner.answers
        self._aside = {p: until for p, until in self._aside.items() if until > now}
        self._waits = {p: kept for p, kept in self._waits.items() if kept[0] > now and kept[1] == answers}
        changed = False
        for proposal, merge in agreed.items():
            if proposal in self._aside or merge["task"] in at_work:
                continue
            if proposal in self._waits and self._waits[proposal][2] == merge["commit"]:
                continue
            try:
                ended = self._merge(**merge)
                changed = ended or changed
                self._answered(proposal)
                self._failed.pop(proposal, None)
                if ended:
                    self._stopped.pop(proposal, None)
                else:  # somebody has the milestone's branch checked out
                    self._stopped[proposal] = merge["task"]
            except WaitsError:
                self._asked[proposal] = merge["task"]
                self._waits[proposal] = now + SOON, self._owner.answers, merge["commit"]
                self._stopped.pop(proposal, None)
            except NotFoundError:
                changed = True
                self._aside[proposal] = self._steady() + ASIDE
            except (StuckError, GitError, OSError, ValueError) as exc:
                self._aside[proposal] = self._steady() + ASIDE
                self._failed[proposal] += 1
                if isinstance(exc, StuckError) or self._failed[proposal] > 1:  # else it may pass by itself
                    self._stopped[proposal] = merge["task"]
                if merge["task"] not in self._owner.holds_back():
                    self._asked.pop(proposal, None)
                words = f"task {merge['task']} cannot be merged now: {exc}"
                self._owner.once(words, f"merge:{proposal}", task=merge["task"], bad=True)
        return changed

    def _answered(self, proposal: int) -> None:
        """Nothing is asked for this merge any more."""
        if proposal in self._asked:
            self._owner.forget(self._asked.pop(proposal))

    def _merge(self, proposal: int, task: int, commit: str, milestone: int) -> bool:
        branch = milestone_branch(milestone)
        self._owner.about = task
        try:
            home = self._places.bring_in(milestone)
        finally:
            self._owner.about = None
        if self._repo.has(commit, home):  # the runner died before it could say so
            return self._end(proposal, task, f"is in {branch}", commit=commit)
        if (tip := self._places.tip_of(task)) != commit:
            self._client.code(task, tip or None)  # not what was agreed on: this ends the proposal
            return True
        if max(self._given_back[commit], self._given_back[commit + home]) >= GIVE_BACKS:  # or it would go on for ever
            raise StuckError(
                f"it was given back {GIVE_BACKS} times as it is: assign it to a teammate, or call the PM in a comment"
            )
        try:
            refused = self._places.may_merge(task, commit, milestone)
        except StuckError as exc:  # what the runner uses for nobody, such as a link that leads outside
            if commit in self._unfit:  # closed again as it was: it waits, or the lead would do so for ever
                raise
            self._unfit.add(commit)
            return self._end(proposal, task, f"is not merged: {exc}", unfit=[str(exc)])
        if refused:
            self._given_back[commit] += 1
            return self._end(proposal, task, "is not merged, as you refused", refused=refused)
        if self._places.is_out(branch):
            return False
        until = time.time() + MERGE_WITHIN
        if not self._client.begin_merge(proposal).get("begun"):
            self._owner.say(f"task {task} is not merged: its closing was dropped or changed meanwhile", task=task)
            return True
        kept = self._state.task(task)
        try:
            self._places.merge_into(branch, home, commit, f"Merge {task_branch(task)} into {branch}", until=until)
        except ConflictError as exc:
            kept.conflict = exc.files
            self._given_back[commit + home] += 1
            return self._end(proposal, task, f"conflicts with {branch} in {exc}", conflicts=exc.files)
        kept.conflict = []
        return self._end(proposal, task, f"is merged into {branch}", commit=commit)

    def _end(self, proposal: int, task: int, words: str, **how: Any) -> bool:
        self._owner.say(f"task {task} {words}", task=task, bad="commit" not in how)
        found = self._client.end_merge(proposal, **{k: v if k == "commit" else _names(v) for k, v in how.items()})
        if "commit" in how and found.get("state") != "applied":
            self._owner.say(f"task {task} stays open: {found.get('reason') or 'its closing was dropped'}", task=task)
        return True


def _teammates(view: View) -> dict[str, int]:
    return {m["agent"]: m["id"] for m in view["team"]["teammates"]}


def _names(files: list[str]) -> list[str]:
    """As Orylunex takes them: one line each."""
    return ["".join(c if c.isprintable() else "?" for c in f)[:LONGEST_NAME] for f in files[:MOST_FILES]] or ["?"]
