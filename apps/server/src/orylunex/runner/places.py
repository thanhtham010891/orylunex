"""Where a run works: its branch and worktree, made and checked before each one. What needs the owner first raises
WaitsError; what cannot go on, StuckError."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import unified_diff

from orylunex.runner import guard
from orylunex.runner.choose import Start
from orylunex.runner.git import GitError, Repo, Worktree, milestone_branch, task_branch
from orylunex.runner.orbitfile import Team
from orylunex.runner.owner import Owner, SaidNoError
from orylunex.runner.state import Lock, State, TaskState


class WaitsError(Exception):
    """The owner was asked something first."""


class StuckError(Exception):
    """It cannot go on; why, in words."""


class UncommittedError(Exception):
    """The developer left work uncommitted, or committed nothing."""


@dataclass
class Place:
    tree: Worktree
    branch: str | None
    commit: str
    goes_on: bool = False  # an unfinished merge of the same task is still there
    facts: dict[str, str] = field(default_factory=dict)


def place_name(start: Start) -> str:
    """The folder of a run, and of its lock: two runs with the same name never work at once."""
    if start.task is None:
        return "pm"
    return f"m-{start.milestone}" if start.step == "merge" else f"task-{start.task}"


class Places:
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner):
        self.repo, self.team, self.state, self.owner = repo, team, state, owner
        self._closed: set[int] = set()  # the milestones looked at since they were finished
        self.lock: Lock | None = None  # of the folder a run is being made ready in: `setup` holds it too
        self.meanwhile: Callable[[], None] = lambda: None  # called while `setup` runs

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
        """The tip of a milestone's branch, once the owner agreed to it when anything but a merge step moved it."""
        tip, ours = self.repo.commit_of(branch), self.state.tips.get(branch)
        if tip is not None and tip != ours and self.state.merging != branch:
            title = f"{branch} is at {tip[:10]}, where no merge of the team left it: go on from there"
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

    def behind(self, milestone: int, tip: str) -> list[str]:
        """What a milestone's branch does not hold yet, in the order to bring it in: the base, the one before it."""
        found = []
        if not self.repo.has(self.state.base, tip):
            found.append(f"{self.state.base} (of {self.team.base_branch})")
        place = self.state.order.index(milestone)
        if place:
            before = milestone_branch(self.state.order[place - 1])
            commit = self.repo.commit_of(before)
            if commit is not None and not self.repo.has(commit, tip) and not self.repo.has(commit, self.state.base):
                found.append(before)
        return found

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
            if start.step != "develop":
                raise StuckError(f"there is no branch {branch} with its work")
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
        elif task.clean and tip != task.clean:
            title = f"{branch} got commits during its review or test, up to {tip[:10]}: go on with them"
            if not self._ask(
                f"tip:{branch}:{tip}",
                title,
                f"git log {task.clean[:10]}..{tip[:10]}",
                f"Put {branch} back where you want it",
            ):
                raise WaitsError
        return tip

    # ---------------- the place of a run ----------------

    def of(self, start: Start, env: dict[str, str]) -> Place:
        """The place of a run, ready. The caller holds the lock of its folder."""
        if start.task is None or start.milestone is None:
            return self._of_pm(start)
        task = self.state.task(start.task)
        home = self.milestone_tip(start.milestone)
        tip = self._task_tip(start, task, home)
        path = self.team.worktrees / f"task-{start.task}"
        tree = self.repo.find(path)
        if tree is not None and path.is_dir() and task.clean:  # what a cut review or test left there goes
            self.repo.reset(tree, task_branch(start.task), tip)
        task.clean = ""
        if start.step != "develop":
            left = tree is not None and path.is_dir() and self.repo.dirty(tree)
            if left or tip == task.base:
                raise UncommittedError
            self._whole(tip)
        if start.step == "merge":
            self._of_its_milestone(start, tip, home)
            return self._of_merge(start, env, tip)
        branch = task_branch(start.task)
        tree, _ = self.repo.worktree(path, branch, tip)
        self.repo.put_on(tree, branch)
        if start.step != "develop":
            self.repo.reset(tree, branch, tip)  # before the files are looked at: a reset writes files too
        since = self.repo.merge_base(tip, home) or ""
        refused = self._agreed_files(tree, tip, env, path.name, since=since, undoes=start.step == "develop")
        if start.step != "develop":
            task.clean = tip
            self.repo.reset(tree, branch, tip)
            self._note_packages(tree, path.name)
        facts = {
            "Your branch": f"{branch}, at {tip}",
            "The milestone's branch": f"{milestone_branch(start.milestone)}, at {home}",
            "It lacks, and a merge of it needs too": ", ".join(self.behind(start.milestone, home)),
            "The owner refused, so do without and commit that": "; ".join(refused),
        }
        return Place(tree, branch, tip, facts=facts)

    def _whole(self, tip: str) -> None:
        """A repository inside the branch: its files are in no commit of ours, and git would obey its settings."""
        for inner in sorted(self.repo.repositories(tip) - self.repo.repositories(self.state.base)):
            raise StuckError(
                f"{inner} is a git repository of its own, so its files are not in the commit: its developer removes"
                f" {inner}/.git and commits them"
            )

    def _of_its_milestone(self, start: Start, tip: str, home: str) -> None:
        """A task moved to an earlier milestone after it began: its branch holds work of the later one, which the owner
        would then get with the earlier."""
        order, branch = self.state.order, task_branch(start.task or 0)
        for later in order[order.index(start.milestone or 0) + 1 :]:
            theirs = self.repo.commit_of(milestone_branch(later))
            shared = self.repo.merge_base(tip, theirs) if theirs else None
            if shared is None or self.repo.has(shared, home) or self.repo.has(shared, self.state.base):
                continue
            into = milestone_branch(start.milestone or 0)
            title = f"{branch} holds work of {milestone_branch(later)}: merge it into {into}"
            if not self._ask(
                f"later:{branch}:{shared}",
                title,
                f"git log {home[:10]}..{shared[:10]}",
                f"Move the task back to milestone {later}",
            ):
                raise WaitsError

    def commit_place(self, task_id: int) -> Place:
        """The place of a developer who is told to commit what is left there."""
        branch = task_branch(task_id)
        tip = self.repo.commit_of(branch)
        tree = self.repo.find(self.team.worktrees / f"task-{task_id}")
        if tip is None or tree is None or not tree.path.is_dir():
            raise StuckError(f"there is no worktree of {branch}")
        self.repo.put_on(tree, branch)
        self._agreed_files(tree, tip, None, tree.path.name)
        return Place(tree, branch, tip)

    def _of_merge(self, start: Start, env: dict[str, str], tip: str) -> Place:
        milestone = start.milestone or 0
        self.follow_base()
        branch = milestone_branch(milestone)
        home = self.milestone_tip(milestone)
        path = self.team.worktrees / f"m-{milestone}"
        tree, _ = self.repo.worktree(path, branch, home)
        last = self.state.task(start.task or 0).last.get(start.agent)
        goes_on = last is not None and last.install and self._is_ours(tree, tip, milestone)
        if not goes_on:
            self.repo.reset(tree, branch, home)
        self._agreed_files(tree, home, env, path.name, since=home)
        if not goes_on:
            self.repo.reset(tree, branch, home)
            self._note_packages(tree, path.name)
        facts = {
            "Your branch, the milestone's": f"{branch}, at {home}",
            "It is behind on, bring in first": ", ".join(self.behind(milestone, home)),
            "The task's branch": f"{task_branch(start.task or 0)}, at {tip}",
            "Packages": "when the merge changes a manifest or a lock file, end your session before the check, the merge"
            " not committed: they are installed for you, and you go on",
        }
        return Place(tree, branch, home, goes_on, facts)

    def _is_ours(self, tree: Worktree, tip: str, milestone: int) -> bool:
        """Whether the merge that was not ended is of the task, or of what its milestone's branch had to bring in."""
        try:
            merged = (tree.git_dir / "MERGE_HEAD").read_text(errors="replace").split()
        except OSError:
            return False
        order = self.state.order
        before = [c for m in order[: order.index(milestone)] if (c := self.repo.commit_of(milestone_branch(m)))]
        return bool(merged) and all(
            re.fullmatch(r"[0-9a-f]{40,64}", c)
            and (c == tip or any(self.repo.has(c, known) for known in (self.state.base, *before)))
            for c in merged
        )

    def _of_pm(self, start: Start) -> Place:
        """At the newest work that is merged. It never waits: it reads the plan from files the owner agreed to."""
        tips = {b: c for m in self.state.order if (c := self.repo.commit_of(b := milestone_branch(m)))}
        ahead = [c for c in reversed(tips.values()) if not self.repo.has(c, self.state.base)]
        tree, _ = self.repo.worktree(self.team.worktrees / place_name(start), None, self.state.base)
        for current in (*ahead, self.state.base):
            self.repo.reset(tree, None, current)
            self.repo.clear_ignored(tree)
            if current == self.state.base or not self._differences(tree, current):
                break
        facts = {
            "The commit you are at": current,
            "The branches of the milestones, to read with `git show <branch>:<file>`": ", ".join(
                f"{b} at {c[:10]}" for b, c in tips.items() if c in ahead
            ),
        }
        return Place(tree, None, current, facts=facts)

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
        self, tree: Worktree, tip: str, env: dict[str, str] | None, name: str, *, since: str = "", undoes: bool = False
    ) -> list[str]:
        """The owner agreed to every guarded file here; then `setup`, when its packages changed (env: for it). For a
        developer who `undoes` what the owner refused, those files are put back as they were, and given in words;
        packages from elsewhere stay for it to take out, and nothing is installed. `since`: where its work began."""
        due = env is not None and self.packages_changed(tree, name)
        found = self._differences(tree, tip, packages=due)
        refused = [c for c in found if undoes and self.owner.is_to_undo(c.digest)]
        waiting = [
            c
            for c in found
            if c not in refused
            and not self._ask(
                c.digest,
                f"{name}: {c.path} is {c.what}: use it",
                _shown(c),
                "To have it undone, comment on the task when its developer has it, or give it back to them; or change"
                f" it in {tree.path} and commit it",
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
        if failed is not None:
            raise StuckError(f"setup failed: {failed}")
        self._note_packages(tree, name)
        return said

    def _undo(self, tree: Worktree, tip: str, change: guard.Change) -> str:
        self.owner.told(change.digest)
        if change.what == guard.FROM_ELSEWHERE:
            return f"{change.path} {change.what}: {change.after.splitlines()[0]} (nothing is installed until it is out)"
        self.repo.undo(tree, change.path, self.repo.merge_base(tip, self.state.base) or self.state.base)
        return f"your change of {change.path}, which was put back as it was"

    # ---------------- the end ----------------

    def drop(self, task_id: int) -> None:
        """Removes the worktree of a finished task whose work is merged; otherwise it stays, and the owner is told."""
        tree = self.repo.find(self.team.worktrees / f"task-{task_id}")
        if tree is None or not tree.path.is_dir():
            return
        tip = self.repo.commit_of(task_branch(task_id))
        into = [self.state.base, *(self.repo.commit_of(milestone_branch(m)) for m in self.state.order)]
        merged = tip is not None and any(c and self.repo.has(tip, c) for c in into)
        try:
            if merged:
                self.repo.remove(tree)
                self.state.setups.pop(tree.path.name, None)
                return
        except (GitError, OSError) as exc:
            self.owner.say(f"task {task_id}: {exc}")
            return
        self.owner.say(f"task {task_id} is finished and its branch is not merged: {tree.path} stays")


def _shown(change: guard.Change) -> str:
    if not change.before:
        return change.after
    lines = unified_diff(change.before.splitlines(), change.after.splitlines(), "before", "after", lineterm="")
    return "\n".join(lines)
