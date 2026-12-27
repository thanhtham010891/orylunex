"""Where a run works: its branch and worktree, made and checked before each one; and the branches of the milestones,
which only the runner moves. What needs the owner first raises WaitsError; what cannot go on, StuckError."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import unified_diff

from orylunex.runner import guard
from orylunex.runner.choose import Start
from orylunex.runner.git import NOT_THE_OWNERS, ConflictError, GitError, Repo, Worktree, milestone_branch, task_branch
from orylunex.runner.orbitfile import Team
from orylunex.runner.owner import Owner, SaidNoError
from orylunex.runner.state import Lock, State, TaskState

LOOK = "merge"
"""The worktree where the runner looks at a commit before it is merged: nobody works there."""


class WaitsError(Exception):
    """The owner was asked something first."""


class StuckError(Exception):
    """It cannot go on; why, in words."""


class UncommittedError(Exception):
    """A session handed its task over and left work uncommitted."""


@dataclass
class Place:
    tree: Worktree
    branch: str | None
    commit: str
    home: str = ""  # the commit its work is to go into: of the milestone's branch, or the base
    refused: list[str] = field(default_factory=list)  # what the owner refused and was undone, in words


def place_name(start: Start) -> str:
    """The folder of a run, and of its lock: two runs with the same name never work at once."""
    return "lead" if start.task is None else f"task-{start.task}"


def identity(repo: Repo) -> dict[str, str]:
    """Who the team commits as: the owner, whose own settings of git are out of the sessions' reach."""
    found = dict(NOT_THE_OWNERS)
    for name in ("name", "email"):
        value = repo.setting(f"user.{name}")
        if not value:
            raise StuckError(f"git does not know who you are: set user.{name} with git config")
        found |= {f"GIT_AUTHOR_{name.upper()}": value, f"GIT_COMMITTER_{name.upper()}": value}
    return found


class Places:
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        self.identity = identity(repo)
        self.save: Callable[[], None] = lambda: None
        self._closed: set[int] = set()  # the milestones looked at since they were finished
        self._looked: dict[str, list[guard.Change]] = {}  # by commit: what the owner is to agree to before its merge
        self.lock: Lock | None = None  # of the folder a run is being made ready in: `setup` holds it too
        self.meanwhile: Callable[[], None] = lambda: None  # called while `setup` runs
        self.installing = 0.0  # seconds `setup` took since this was last set

    def _ask(self, digest: str, title: str, shown: str, way_out: str) -> bool:
        """Whether the owner agreed; refused, the task is stuck, and `way_out` says what to do about it."""
        try:
            return self.owner.agrees(digest, title, shown)
        except SaidNoError:
            raise StuckError(f"you refused: {title}. {way_out}") from None

    # ---------------- branches ----------------

    def follow_base(self) -> None:
        """New commits of the base branch are used once the owner agreed; until then, the team goes on without. A merge
        that gives it the very files of a milestone's branch brings nothing new, and is not asked about."""
        tip = self.repo.commit_of(self.team.base_branch)
        if tip is None:
            raise StuckError(f"the branch {self.team.base_branch} is gone")
        if tip == self.state.base:
            return
        ours = [c for branch in self.state.tips if (c := self.repo.commit_of(branch)) == self.state.tips[branch]]
        if any(self.repo.has(c, tip) and self.repo.same_files(c, tip) for c in ours if c) or self.owner.agrees(
            f"base:{tip}",
            f"{self.team.base_branch} has new commits ({tip[:10]}): use them",
            f"git log {self.state.base[:10]}..{tip[:10]}",
            waits=False,
        ):
            self.state.base = tip

    def _known_tip(self, branch: str) -> str | None:
        """The tip of a milestone's branch, once the owner agreed to it when anybody but the runner moved it."""
        tip, ours = self.repo.commit_of(branch), self.state.tips.get(branch)
        if tip is not None and tip != ours:
            title = f"{branch} is at {tip[:10]}, where the team did not leave it: go on from there"
            shown = f"git log {(ours or self.state.base)[:10]}..{tip[:10]}"
            if not self._ask(f"tip:{branch}:{tip}", title, shown, f"Put {branch} back where you want it"):
                raise WaitsError
            self.state.tips[branch] = tip
        return tip

    def milestone_tip(self, milestone: int) -> str:
        """The last commit of a milestone's branch, made when there is none."""
        branch, state = milestone_branch(milestone), self.state
        tip = self._known_tip(branch)
        if tip is not None:
            if milestone not in state.order:
                state.order.append(milestone)
            return tip
        self.follow_base()
        lost = state.tips.get(branch)
        if lost is not None and not self.repo.has(lost, state.base):
            title = f"{branch} was deleted, and {self.team.base_branch} does not hold its work: make it again without"
            if not self._ask(
                f"lost:{branch}:{lost}", title, f"its last commit: {lost}", f"Make it again: git branch {branch} {lost}"
            ):
                raise WaitsError
        start = state.base
        for earlier in reversed(
            state.order[: state.order.index(milestone)] if milestone in state.order else state.order
        ):
            before = self.repo.commit_of(milestone_branch(earlier))
            if before is not None:
                start = start if self.repo.has(before, start) else before
                break
        self.repo.make_branch(branch, start)
        state.tips[branch] = start
        if milestone not in state.order:
            state.order.append(milestone)
        self.owner.say(f"{branch} begins at {start[:10]}")
        return start

    def behind(self, milestone: int, tip: str) -> list[tuple[str, str]]:
        """What a milestone's branch does not hold yet, in the order to bring it in: the base, the one before it. Each
        with the name people know it by."""
        found = []
        if not self.repo.has(self.state.base, tip):
            found.append((self.state.base, self.team.base_branch))
        place = self.state.order.index(milestone)
        if place:
            before = milestone_branch(self.state.order[place - 1])
            commit = self.repo.commit_of(before)
            if commit is not None and not self.repo.has(commit, tip) and not self.repo.has(commit, self.state.base):
                found.append((commit, before))
        return found

    def bring_in(self, milestone: int) -> str:
        """The tip of a milestone's branch once it holds what it goes on from. In a conflict it goes on without, noted
        once for each commit in `apart`: the lead has it settled."""
        self.follow_base()
        tip, branch, apart = self.milestone_tip(milestone), milestone_branch(milestone), self.state.apart
        behind = self.behind(milestone, tip)
        now = {f"{milestone}:{commit}" for commit, _ in behind}
        for key in [k for k, a in apart.items() if a["milestone"] == milestone and k not in now]:
            del apart[key]
        for commit, name in behind:
            key = f"{milestone}:{commit}"
            if key in apart or self.is_out(branch):
                continue
            try:
                tip = self.merge_into(branch, tip, commit, f"Merge {name} into {branch}", forward=True)
            except ConflictError as exc:
                apart[key] = {"milestone": milestone, "commit": commit, "of": name, "files": exc.files, "told": False}
                self.owner.say(f"{branch} cannot take in {name} ({commit[:10]}), in conflict in {exc}")
        return tip

    def is_out(self, branch: str) -> bool:
        """Whether somebody has a milestone's branch checked out: it is not moved under them, and the owner is told."""
        if not (where := self.repo.checked_out(branch)):
            self.owner.over(f"out:{branch}")
            return False
        self.owner.once(f"{where}; its merges wait", f"out:{branch}")
        return True

    def merge_into(
        self, branch: str, tip: str, commit: str, message: str, *, forward: bool = False, until: float = 0
    ) -> str:
        """Moves a milestone's branch from `tip` on, with `commit` merged into it. Kept in the state before and after:
        a runner killed in between knows the move for its own. `forward`: without a merge commit when none is needed.
        `until`: the time from which it is no longer agreed, as after a sleep of the machine."""
        ahead = forward and self.repo.has(tip, commit)
        new = commit if ahead else self.repo.merge(tip, commit, message, self.identity)
        self.state.merging = branch
        self.save()
        try:
            if until and time.time() > until:
                raise GitError("it took too long, and is asked for again")
            self.repo.move_branch(branch, new, tip)
            self.state.tips[branch] = new
        finally:  # not after a kill: then the move, if it was made, is known by this
            self.state.merging = ""
        self.save()
        return new

    def unmerged(self, milestone: int) -> bool:
        """Whether the base branch, as it is now, lacks work of a milestone's branch."""
        tip, base = self.repo.commit_of(milestone_branch(milestone)), self.repo.commit_of(self.team.base_branch)
        return tip is not None and base is not None and not self.repo.has(tip, base)

    def say_unmerged(self, unfinished: set[int]) -> None:
        """A milestone approved and not merged: said each time it is finished. The team goes on from its branch."""
        closed = set(self.state.order) - unfinished
        for milestone in sorted(closed - self._closed):
            if self.unmerged(milestone):
                self.owner.say(
                    f"milestone {milestone} is closed, and {self.team.base_branch} lacks work of"
                    f" {milestone_branch(milestone)}: merge it with a merge commit, not a squash or a rebase"
                )
        self._closed = closed

    def _task_tip(self, start: Start, task: TaskState, home: str) -> str:
        branch = task_branch(start.task or 0)
        tip = self.repo.commit_of(branch)
        if tip is None:
            self.repo.make_branch(branch, home)
            task.base = home
            return home
        if not task.base:
            title = f"{branch} was there before this team knew of it: use it for task {start.task}"
            if not self._ask(
                f"branch:{branch}:{tip}", title, f"git log {home[:10]}..{tip[:10]}", f"Rename or delete {branch}"
            ):
                raise WaitsError
            task.base = self.repo.merge_base(tip, home) or tip
        return tip

    def tip_of(self, task_id: int) -> str:
        """The commit of a task's branch, empty without one."""
        return self.repo.commit_of(task_branch(task_id)) or ""

    # ---------------- the place of a run ----------------

    def of(self, start: Start, env: dict[str, str]) -> Place:
        """The place of a run, ready. The caller holds the lock of its folder."""
        if start.task is None:
            return self._of_lead()
        if start.milestone is None:
            self.follow_base()
            home = self.state.base
        else:
            home = self.bring_in(start.milestone)
        tip, branch = self._task_tip(start, self.state.task(start.task), home), task_branch(start.task)
        path = self.team.worktrees / place_name(start)
        tree, _ = self.repo.worktree(path, branch, tip)
        self.repo.unlock(branch, tree)
        self.repo.put_on(tree, branch)
        refused = self._agreed_files(tree, tip, env, path.name, since=self.repo.merge_base(tip, home) or "")
        return Place(tree, branch, tip, home, refused)

    def commit_place(self, task_id: int) -> Place:
        """The place of a teammate who is told to commit what it left there."""
        branch = task_branch(task_id)
        tip = self.repo.commit_of(branch)
        tree = self.repo.find(self.team.worktrees / f"task-{task_id}")
        if tip is None or tree is None or not tree.path.is_dir():
            raise StuckError(f"there is no worktree of {branch}")
        self.repo.mend(tree)
        self.repo.unlock(branch, tree)
        self.repo.put_on(tree, branch)
        self._agreed_files(tree, tip, None, tree.path.name)
        return Place(tree, branch, tip)

    def code_of(self, task_id: int, milestone: int | None) -> str | None:
        """The code of a task nobody works on now: the commit at the tip of its branch, None when that brings nothing
        its milestone's branch, or the base, lacks. UncommittedError when more was done than is committed."""
        branch = task_branch(task_id)
        tip = self.repo.commit_of(branch)
        if tip is None:
            return None
        tree = self.repo.find(self.team.worktrees / f"task-{task_id}")
        if tree is not None and tree.path.is_dir():
            self.repo.put_on(tree, branch)  # commits made elsewhere show as work that is not committed here
            if self.repo.dirty(tree):
                raise UncommittedError
        self._whole(tip)
        home = None if milestone is None else self.repo.commit_of(milestone_branch(milestone))
        return None if any(c and self.repo.has(tip, c) for c in (self.state.base, home)) else tip

    def _whole(self, tip: str) -> None:
        """A repository inside the branch: its files are in no commit of ours, and git would obey its settings."""
        for inner in sorted(self.repo.repositories(tip) - self.repo.repositories(self.state.base)):
            raise StuckError(
                f"{inner} is a git repository of its own, so its files are not in the commit: a teammate removes"
                f" {inner}/.git and commits them"
            )

    def _of_lead(self) -> Place:
        """At the newest work that is merged. It never waits: it reads the project from files the owner agreed to."""
        tips = [c for m in self.state.order if (c := self.repo.commit_of(milestone_branch(m)))]
        ahead = [c for c in reversed(tips) if not self.repo.has(c, self.state.base)]
        tree, _ = self.repo.worktree(self.team.worktrees / "lead", None, self.state.base)
        for current in (*ahead, self.state.base):
            self.repo.reset(tree, None, current)
            self.repo.clear_ignored(tree)
            if current == self.state.base or not self._differences(tree, current):
                break
        return Place(tree, None, current)

    # ---------------- before a merge ----------------

    def may_merge(self, task_id: int, commit: str, milestone: int) -> list[str]:
        """The files of a commit the owner refused, none when it may be merged. WaitsError while they are asked."""
        if commit not in self._looked:
            self._looked[commit] = self._look_at(commit)
        asked = {c.digest: (c.path, _title(f"task-{task_id}", c), _shown(c)) for c in self._looked[commit]}
        home = self.repo.commit_of(milestone_branch(milestone)) or self.state.base
        for later, shared in self._of_later(commit, milestone, home):
            title = f"{task_branch(task_id)} holds work of {later}: merge it into {milestone_branch(milestone)}"
            shown = f"git log {home[:10]}..{shared[:10]}"
            asked[f"later:{task_branch(task_id)}:{shared}"] = (later, title, shown)
        refused, waits, self.owner.about = [], False, task_id
        try:
            for digest, (_, title, shown) in asked.items():
                try:
                    waits = not self.owner.agrees(digest, title, shown) or waits
                except SaidNoError:
                    refused.append(digest)
        finally:
            self.owner.about = None
        if waits:
            raise WaitsError
        for digest in refused:
            self.owner.let_undo(digest)
        return [asked[d][0] for d in refused]

    def _look_at(self, commit: str) -> list[guard.Change]:
        """What a commit changes that the owner agrees to first, packages from elsewhere too, seen in a worktree that
        holds this commit and nothing else."""
        tree, _ = self.repo.worktree(self.team.worktrees / LOOK, None, commit)
        self.repo.reset(tree, None, commit)
        self.repo.clear_ignored(tree)
        return self._differences(tree, commit, packages=True)

    def _of_later(self, commit: str, milestone: int, home: str) -> list[tuple[str, str]]:
        """A task moved to an earlier milestone after it began: its branch holds work of the later one, which the owner
        would then get with the earlier. The branches, each with the last commit of it."""
        order, found = self.state.order, []
        for later in order[order.index(milestone) + 1 :]:
            theirs = self.repo.commit_of(milestone_branch(later))
            shared = self.repo.merge_base(commit, theirs) if theirs else None
            if shared and not self.repo.has(shared, home) and not self.repo.has(shared, self.state.base):
                found.append((milestone_branch(later), shared))
        return found

    # ---------------- files and packages ----------------

    def _differences(self, tree: Worktree, tip: str, *, packages: bool = False) -> list[guard.Change]:
        base = self.repo.merge_base(tip, self.state.base) or self.state.base
        try:
            found = guard.changes(self.repo, tree, base, self.state.base, self.team)
            if packages:
                found += guard.package_changes(self.repo, tree, base, self.team)
        except guard.UnsafeError as exc:
            raise StuckError(str(exc)) from None
        return [c for c in found if c.digest not in self.state.agreed]

    def packages_changed(self, tree: Worktree, name: str) -> bool:
        return bool(self.team.setup) and self.state.setups.get(name) != guard.packages_digest(self.repo, tree)

    def _note_packages(self, tree: Worktree, name: str) -> None:
        if self.team.setup:
            self.state.setups[name] = guard.packages_digest(self.repo, tree)

    def _agreed_files(
        self, tree: Worktree, tip: str, env: dict[str, str] | None, name: str, *, since: str = ""
    ) -> list[str]:
        """The owner agreed to every guarded file here; then `setup`, when its packages changed (env: for it, and None
        for a session that only commits). What the owner refused before is put back as it was, and given in words;
        packages from elsewhere stay for the teammate to take out, and nothing is installed. `since`: where the work of
        this branch began."""
        due = env is not None and self.packages_changed(tree, name)
        found = self._differences(tree, tip, packages=due)
        refused = [c for c in found if env is not None and self.owner.is_to_undo(c.digest)]
        waiting = [
            c
            for c in found
            if c not in refused
            and not self._ask(
                c.digest,
                _title(name, c),
                _shown(c),
                f"To have it undone, comment on the task, or give it to a teammate; or change it in {tree.path} and"
                " commit it",
            )
        ]
        if waiting:
            raise WaitsError
        said = [self._undo(tree, tip, c) for c in refused]
        if refused:
            if left := self._differences(tree, tip):
                raise StuckError(f"you refused {left[0].path}, and it cannot be undone here: change it in {tree.path}")
            if any(c.what == guard.FROM_ELSEWHERE for c in refused):
                return said
        if not due or env is None:
            return said
        if not guard.has_packages(tree, self.team):
            self._note_packages(tree, name)
            return said
        self.owner.say(f"{name}: {' '.join(self.team.setup)}")
        began = time.monotonic()
        try:
            failed = guard.run_setup(
                self.repo,
                tree,
                self.state.base,
                self.team,
                env,
                since=since,
                lock=self.lock,
                meanwhile=self.meanwhile,
            )
        except guard.UnsafeError as exc:
            raise StuckError(str(exc)) from None
        finally:
            self.installing += time.monotonic() - began
        if failed is not None:
            raise StuckError(f"setup failed: {failed}")
        self._note_packages(tree, name)
        return said

    def _undo(self, tree: Worktree, tip: str, change: guard.Change) -> str:
        self.owner.told(change.digest)
        if change.what == guard.FROM_ELSEWHERE:
            return f"{change.path} {change.what}: {change.after.splitlines()[0]} (nothing is installed until it is out)"
        self.repo.undo(tree, change.path, self.repo.merge_base(tip, self.state.base) or self.state.base)
        return f"the change of {change.path}, which was put back as it was"

    # ---------------- the end ----------------

    def drop(self, task_id: int) -> str:
        """A task is finished: its worktree goes, unless work is left there that is not committed. Gives the commit at
        the tip of its branch when that is in no branch of a milestone nor in the base, else nothing."""
        tree, tip = self.repo.find(self.team.worktrees / f"task-{task_id}"), self.tip_of(task_id)
        if tree is not None and tree.path.is_dir():
            try:
                self.repo.remove(tree)
                self.state.setups.pop(tree.path.name, None)
            except (GitError, OSError) as exc:
                self.owner.say(f"task {task_id}: {exc}")
        into = [self.state.base, *(self.repo.commit_of(milestone_branch(m)) for m in self.state.order)]
        return "" if not tip or any(c and self.repo.has(tip, c) for c in into) else tip


def _title(name: str, change: guard.Change) -> str:
    return f"{name}: {change.path} is {change.what}: use it"


def _shown(change: guard.Change) -> str:
    if not change.before:
        return change.after
    lines = unified_diff(change.before.splitlines(), change.after.splitlines(), "before", "after", lineterm="")
    return "\n".join(lines)
