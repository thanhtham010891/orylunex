"""Where a run works: its branch and worktree, made and checked before each one; and the branches of the milestones,
which only the runner moves. What needs the owner first raises WaitsError; what cannot go on, StuckError."""

import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from shlex import quote

from orylunex.runner import guard
from orylunex.runner.approved import Approved
from orylunex.runner.choose import Start
from orylunex.runner.commits import ConflictError, GitError, milestone_branch, task_branch
from orylunex.runner.git import Repo, Worktree, identity
from orylunex.runner.guard import StuckError
from orylunex.runner.look import Look
from orylunex.runner.material import Material, between
from orylunex.runner.owner import Owner, SaidNoError
from orylunex.runner.state import Lock, State, TaskState
from orylunex.runner.team import Team


class WaitsError(Exception):
    """The owner was asked something first."""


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


class Places:
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        self.identity = identity(repo.own, team.author)
        self.base = Approved(repo, team, state, owner, self.identity)
        self.look = Look(repo, team, state, self.identity)
        self.outputs: Path | None = None  # the folder for what `setup` prints
        self.save: Callable[[], None] = lambda: None
        self.lock: Lock | None = None  # of the folder a run is being made ready in: `setup` holds it too
        self.meanwhile: Callable[[], None] = lambda: None  # called while `setup` runs
        self.installing = 0.0  # seconds `setup` took since this was last set

    def _ask(self, digest: str, title: str, shown: str, way_out: str, more: Callable[[], Material]) -> bool:
        """Whether the owner agreed; refused, the task is stuck, and `way_out` says what to do about it."""
        try:
            return self.owner.agrees(digest, title, shown, more=more)
        except SaidNoError:
            raise StuckError(f"you refused: {title}. {way_out}") from None

    # ---------------- branches ----------------

    def _known_tip(self, branch: str) -> str | None:
        """The tip of a milestone's branch, once the owner agreed to it when anybody but the runner moved it."""
        tip, ours = self.repo.commit_of(branch), self.state.tips.get(branch)
        self.owner.withdraw(f"tip:{branch}:", *[f"tip:{branch}:{tip}"] * (tip != ours))
        if tip is not None:
            self.owner.withdraw(f"lost:{branch}:")
        if tip is not None and tip != ours:
            old = ours or self.state.base
            title = f"{branch} is at {tip[:10]}, where the team did not leave it: go on from there"
            shown = f"git log {old[:10]}..{tip[:10]}"
            back = f"Put {branch} back where the team left it: {self.repo.advised('branch', '-f', branch, old)}"
            if not self._ask(
                f"tip:{branch}:{tip}", title, shown, back, lambda: between(self.repo, old, tip, gone=True)
            ):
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
        self.base.follow()
        lost = state.tips.get(branch)
        if lost is not None and not self.repo.has(lost, state.base):
            title = f"{branch} was deleted, and {self.team.base_branch} does not hold its work: make it again without"
            if not self._ask(
                f"lost:{branch}:{lost}",
                title,
                f"its last commit: {lost}",
                f"Make it again: {self.repo.advised('branch', branch, lost)}",
                lambda: between(self.repo, state.base, lost),
            ):
                raise WaitsError
        start = state.base
        for earlier in reversed(
            state.order[: state.order.index(milestone)] if milestone in state.order else state.order
        ):
            before = self._left_at(milestone_branch(earlier))
            if before is not None:
                start = start if self.repo.has(before, start) else before
                break
        self.repo.make_branch(branch, start)
        state.tips[branch] = start
        if milestone not in state.order:
            state.order.append(milestone)
        self.owner.say(f"{branch} begins at {start[:10]}")
        return start

    def _left_at(self, branch: str) -> str | None:
        """The commit the team left the branch of another milestone at, None without one. What somebody pushed there
        since is asked about with that milestone, and no other takes it in before."""
        tip = self.repo.commit_of(branch)
        return tip and (self.repo.commit_of(self.state.tips.get(branch, "")) or tip)

    def behind(self, milestone: int, tip: str) -> list[tuple[str, str]]:
        """What a milestone's branch does not hold yet, in the order to bring it in: the base, the one before it. Each
        with the name people know it by."""
        found = []
        if not self.repo.has(self.state.base, tip):
            found.append((self.state.base, self.team.base_branch))
        place = self.state.order.index(milestone)
        if place:
            before = milestone_branch(self.state.order[place - 1])
            commit = self._left_at(before)
            if commit is not None and not self.repo.has(commit, tip) and not self.repo.has(commit, self.state.base):
                found.append((commit, before))
        return found

    def bring_in(self, milestone: int) -> str:
        """The tip of a milestone's branch once it holds what it goes on from. In a conflict it goes on without, noted
        once for each commit in `apart`: the lead has it settled."""
        self.base.follow()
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
                self.owner.say(f"{branch} cannot take in {name} ({commit[:10]}), in conflict in {exc}", bad=True)
        return tip

    def is_out(self, branch: str) -> bool:
        """Whether somebody has a milestone's branch checked out: it is not moved under them, and the owner is told."""
        if not (where := self.repo.checked_out(branch)):
            self.owner.over(f"out:{branch}")
            return False
        self.owner.once(f"{where}; its merges wait", f"out:{branch}", bad=True)
        return True

    def merge_into(
        self, branch: str, tip: str, commit: str, message: str, *, forward: bool = False, until: float = 0
    ) -> str:
        """Moves a milestone's branch from `tip` on, with `commit` merged into it. Kept in the state before and after:
        a runner killed in between knows the move for its own. `forward`: without a merge commit when none is needed.
        `until`: the time from which it is no longer agreed, as after a sleep of the machine."""
        ahead = forward and self.repo.has(tip, commit)
        new = commit if ahead else self.repo.merge(tip, commit, message, self.identity)
        if not ahead and (unasked := self.look.only_merged(tip, commit)):
            raise ConflictError(sorted({c.path for c in unasked}))  # who settles it commits it, which is asked about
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

    def _task_tip(self, start: Start, task: TaskState, home: str) -> str:
        branch = task_branch(start.task or 0)
        tip = self.repo.commit_of(branch)
        if tip is None:
            self.repo.make_branch(branch, home)
            task.base = home
            return home
        if not task.base:
            title = f"{branch} was there before this team knew of it: use it for task {start.task}"
            shown, begun = f"git log {home[:10]}..{tip[:10]}", self.repo.merge_base(home, tip) or home
            more = partial(between, self.repo, begun, tip)
            if not self._ask(f"branch:{branch}:{tip}", title, shown, f"Rename or delete {branch}", more):
                raise WaitsError
            task.base = self.repo.merge_base(tip, home) or tip
        return tip

    def tip_of(self, task_id: int) -> str:
        """The commit of a task's branch, empty without one."""
        with suppress(GitError, OSError):  # met again, and told, when something next starts there
            self._take(task_id)
        return self.repo.commit_of(task_branch(task_id)) or ""

    def _take(self, task_id: int) -> Worktree | None:
        """The worktree of a task, once the repository has what was committed there."""
        tree = self.repo.find(self.team.worktrees / f"task-{task_id}")
        if tree is None or not tree.path.is_dir():
            return None
        self.repo.mend(tree)
        self.repo.take(tree, task_branch(task_id))
        return tree

    # ---------------- the place of a run ----------------

    def of(self, start: Start, env: dict[str, str]) -> Place:
        """The place of a run, ready. The caller holds the lock of its folder."""
        if start.task is None:
            return self._of_lead()
        if start.milestone is None:
            self.base.follow()
            home = self.state.base
        else:
            home = self.bring_in(start.milestone)
        self._take(start.task)
        tip, branch = self._task_tip(start, self.state.task(start.task), home), task_branch(start.task)
        path = self.team.worktrees / place_name(start)
        if not path.is_dir() and path.name in self.state.setups:  # nothing is installed in a new one
            del self.state.setups[path.name]
            self.save()  # before it is made: a runner killed after that would take it for installed
        tree, _ = self.repo.worktree(path, branch, tip)
        self.repo.unlock(branch, tree)
        self.repo.put_on(tree, branch)
        refused = self._agreed_files(tree, tip, env, path.name, since=self.repo.merge_base(tip, home) or "")
        return Place(tree, branch, tip, home, refused)

    def commit_place(self, task_id: int) -> Place:
        """The place of a teammate who is told to commit what it left there."""
        branch = task_branch(task_id)
        tree, tip = self._take(task_id), self.repo.commit_of(branch)
        if tip is None or tree is None:
            raise StuckError(f"there is no worktree of {branch}")
        self.repo.unlock(branch, tree)
        self.repo.put_on(tree, branch)
        self._agreed_files(tree, tip, None, tree.path.name)
        return Place(tree, branch, tip)

    def code_of(self, task_id: int, milestone: int | None) -> str | None:
        """The code of a task nobody works on now: the commit at the tip of its branch, None when that brings nothing
        its milestone's branch, or the base, lacks. UncommittedError when more was done than is committed."""
        branch = task_branch(task_id)
        tree, tip = self._take(task_id), self.repo.commit_of(branch)
        if tip is None:
            return None
        if tree is not None:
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
            if current == self.state.base or not self.look.differences(tree, current):
                break
        met = [c.digest for c in guard.take_out_unheld(tree, self.team, self._agreed_outside)]
        asked = self.owner.questions.items()  # one of no task, and with no kind, was asked here
        self.owner.withdraw("", *(d for d, q in asked if d in met or q.tasks or ":" in d))
        return Place(tree, None, current)

    def _agreed_outside(self, change: guard.Change) -> bool:
        """Of settings the lead is to work with. It goes on without them while an admin is asked, and after a no."""
        if self.owner.is_to_undo(change.digest):
            return False
        base, title = self.state.base, guard.title("the repository", change)
        there = change.path in self.repo.files(base)  # else it is behind a link
        more = partial(guard.material, change, self.repo.advised("show", f"{base}:{change.path}") if there else "")
        try:
            return self.owner.agrees(change.digest, title, guard.shown(change), more=more)
        except SaidNoError:
            return False

    # ---------------- before a merge ----------------

    def may_merge(self, task_id: int, commit: str, milestone: int) -> list[str]:
        """The files of a commit the owner refused, none when it may be merged. WaitsError while they are asked."""
        home = self.repo.commit_of(milestone_branch(milestone)) or self.state.base
        name = f"task-{task_id}"
        asked = dict[str, tuple[str, str, str, Callable[[], Material]]]()

        def add(changes: list[guard.Change]) -> None:
            for c in changes:
                at = f"git -C {quote(str(self.repo.path))} diff {home[:12]} {commit[:12]}"
                see = f"{at} -- {quote(c.path)}"
                asked[c.digest] = (c.path, guard.title(name, c), guard.shown(c), partial(guard.material, c, see))

        add(self.look.at(commit))
        with suppress(ConflictError):  # told once it is merged
            name += f" merged into {milestone_branch(milestone)}"
            merged = self.look.only_merged(home, commit)
            add(merged)
        for later, shared in self._of_later(commit, milestone, home):
            title = f"{task_branch(task_id)} holds work of {later}: merge it into {milestone_branch(milestone)}"
            shown = f"git log {home[:10]}..{shared[:10]}"
            begun = self.repo.merge_base(home, shared) or home
            its = partial(between, self.repo, begun, shared)
            asked[f"later:{task_branch(task_id)}:{milestone}:{later}:{shared}"] = (later, title, shown, its)
        refused, waits, self.owner.about = [], False, task_id
        try:
            for digest, (_, title, shown, more) in asked.items():
                try:
                    waits = not self.owner.agrees(digest, title, shown, more=more) or waits
                except SaidNoError:
                    refused.append(digest)
        finally:
            self.owner.about = None
        if waits:
            raise WaitsError
        for digest in refused:
            self.owner.let_undo(digest)
        return [asked[d][0] for d in refused]

    def _of_later(self, commit: str, milestone: int, home: str) -> list[tuple[str, str]]:
        """A task moved to an earlier milestone after it began: its branch holds work of the later one, which the owner
        would then get with the earlier. The branches, each with the last commit of it."""
        order, found = self.state.order, []
        for later in order[order.index(milestone) + 1 :]:
            theirs = self.repo.commit_of(milestone_branch(later))
            for shared in self.repo.merge_bases(commit, theirs) if theirs else []:
                if not self.repo.has(shared, home) and not self.repo.has(shared, self.state.base):
                    found.append((milestone_branch(later), shared))
                    break
        return found

    # ---------------- files and packages ----------------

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
        found = self.look.differences(tree, tip, packages=due)
        refused = [c for c in found if env is not None and self.owner.is_to_undo(c.digest)]
        waiting = [
            c
            for c in found
            if c not in refused
            and not self._ask(
                c.digest,
                guard.title(name, c),
                guard.shown(c),
                f"To have it undone, comment on the task, or give it to a teammate; or change it in {tree.path} and"
                " commit it",
                partial(guard.material, c, f"less {quote(str(tree.path / c.path))}"),
            )
        ]
        if waiting:
            raise WaitsError
        said = [self._undo(tree, tip, c) for c in refused]
        if refused:
            if left := self.look.differences(tree, tip):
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
                output=self.outputs and self.outputs / f"{name}.setup.log",
            )
        finally:
            self.installing += time.monotonic() - began
        if failed is not None:
            raise failed
        self._note_packages(tree, name)
        return said

    def _undo(self, tree: Worktree, tip: str, change: guard.Change) -> str:
        self.owner.told(change.digest)
        if change.what == guard.FROM_ELSEWHERE:
            first = change.after.splitlines()[0][:300]  # a prompt is an argument, which has a longest length
            return f"{change.path} {change.what}: {first} (nothing is installed until it is out)"
        self.repo.undo(tree, change.path, self.repo.merge_base(tip, self.state.base) or self.state.base)
        return f"the change of {change.path}, which was put back as it was"

    # ---------------- the end ----------------

    def drop(self, task_id: int) -> str:
        """A task is finished: its worktree goes, unless work is left there that is not committed. Gives the commit at
        the tip of its branch when that is in no branch of a milestone nor in the base, else nothing."""
        try:
            if tree := self._take(task_id):
                self.repo.remove(tree)
                self.state.setups.pop(tree.path.name, None)
        except (GitError, OSError) as exc:
            self.owner.say(f"task {task_id}: {exc}. Its folder stays", task=task_id, bad=True)
        tip = self.repo.commit_of(task_branch(task_id))
        into = [self.state.base, *(self.repo.commit_of(milestone_branch(m)) for m in self.state.order)]
        return "" if not tip or any(c and self.repo.has(tip, c) for c in into) else tip
