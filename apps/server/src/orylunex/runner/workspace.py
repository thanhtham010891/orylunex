"""Orbit's own folder of a project, made ready before its team starts: whose copy is in it, whether the state goes with
it, and what a person has to decide first. Nothing is deleted there: what does not belong is put aside."""

import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from orylunex.core.files import private_folder, write_private
from orylunex.runner.commits import OWN, GitError, milestone_branch, task_branch
from orylunex.runner.copy import Copy, CopyError, Fetch
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.git import Repo, identity
from orylunex.runner.made import Made
from orylunex.runner.state import State, Store
from orylunex.runner.team import Team

SAME, NEW = "same", "new"


def _aside(path: Path) -> None:
    name = f"{path.name}.aside-{time.strftime('%Y%m%d-%H%M%S')}"
    target, number = path.with_name(name), 1
    while target.exists():
        number += 1
        target = path.with_name(f"{name}-{number}")
    path.rename(target)


class Workspace:
    """`copy_id`: which copy the project has, as Orylunex knows it. `decided`: what an admin said to what this asked
    before: `folder` (`SAME` or `NEW`), `without` (the branches the team goes on without, each with the commit that was
    asked about: another one, lost later, is asked about again)."""

    def __init__(self, team: Team, store: Store, copy_id: str, decided: Mapping[str, Any], say: Callable[[str], None]):
        self.folder, self.team, self.store = team.worktrees.parent, team, store
        git = team.programs.git or "git"
        self.copy = Copy(team.repository, team.base_branch, self.folder, git)
        if team.made:
            self.copy = Made(team.base_branch, self.folder, identity(OWN, team.author), git)
        self.unread: CopyError | None = None  # why the repository cannot be read now, while a copy is there
        self._id, self._decided, self._say = copy_id, decided, say

    def ready(self, state: State, wait: Callable[[Fetch], None]) -> tuple[Repo, State]:
        """The copy, up to date, and the state that goes with it: a new one when what was there is of another
        repository. TeamEndsError with what is to be decided, or why there is no copy."""
        if self._is_of_another():
            state = self._taken_over(state)
        if state.copy not in ("", self._id):
            state = self._anew("the state of the team belongs to another copy of the repository")
        state = self._of_this_folder(state)
        self._bring(wait)
        repo = Repo(self.copy.path, is_copy=True, program=self.copy.program)
        self._not_without(repo, state)
        tip = repo.commit_of(self.team.base_branch)
        if not state.base or repo.commit_of(state.base) is None:
            agreed = state.seen if state.seen and repo.commit_of(state.seen) else ""  # what it was joined from
            state.base, state.seen = agreed or tip or "", ""
        if not state.copy and any(t.base and not t.closed for t in state.tasks.values()):
            self._say(
                "the team worked in a terminal before: what is not committed in its folders of the tasks there does not"
                " come along"
            )
        state.copy, state.repository = self._id, str(self.team.repository)
        return repo, state

    def _is_of_another(self) -> bool:
        try:
            if not self.folder.exists() or not any(self.folder.iterdir()):
                return False
            return self._id_there() != self._id
        except OSError:
            raise CopyError("permission", self.folder, self.team.base_branch) from None

    def _taken_over(self, state: State) -> State:
        """What is in the folder has another id: of a project that is gone, or of this one, whose id a backup that was
        restored did not know. Code that is nowhere else is never passed over: an admin says whose it is."""
        said = self._decided.get("folder")
        if self.copy.holds_the_code() and said != NEW:
            if said != SAME:
                words = f"a repository that orbit made before is in {self.copy.path}, and nobody knows of which project"
                raise TeamEndsError(words, "folder", now=str(self.copy.path), made=True, found=True)
            if state.copy and self._id_there() in ("", state.copy):
                state.copy = self._id
                self.store.save(state)  # first: killed in between, this is asked once more
            draft = self.folder / "id.new"
            draft.unlink(missing_ok=True)
            write_private(draft, f"{self._id}\n".encode())
            draft.replace(self.folder / "id")
            return state
        self._say(f"{self.folder} belongs to another project: it is put aside")
        _aside(self.folder)
        return state

    def _id_there(self) -> str:
        """Empty when there is none."""
        try:
            return (self.folder / "id").read_text().strip()
        except FileNotFoundError:
            return ""

    def _anew(self, why: str) -> State:
        self._say(f"{why}: it is put aside, and the team begins anew")
        if self.store.file.exists():
            _aside(self.store.file)
        return State()

    def _of_this_folder(self, state: State) -> State:
        was, now, made = state.repository, self.team.repository, self.team.made
        gone = made and bool(state.base) and not self.copy.is_there()
        if not was or (Path(was).resolve() == now.resolve() and not gone):
            return state
        said = self._decided.get("folder")
        if gone and said != NEW:  # its code was nowhere else
            words = f"the repository that orbit made is not there any more: {now}"
            if Path(was).resolve() != now.resolve():
                words = f"the team worked on {was} before, and orbit has no copy of it"
            raise TeamEndsError(words, "folder", was=was, now=str(now), made=True, gone=True)
        if said == SAME:
            return state
        if said != NEW:
            names = "no repository" if made else str(now)
            words = f"the team worked on {was} before, and the configuration names {names}"
            raise TeamEndsError(words, "folder", was=was, now=str(now), made=made)
        if self.folder.exists():
            _aside(self.folder)
        return self._anew("the repository is a new one")

    def _bring(self, wait: Callable[[Fetch], None]) -> None:
        private_folder(self.folder)
        self.copy.clean()
        if not self.copy.is_there():
            trees = self.folder / "worktrees"
            if trees.is_dir() and any(trees.iterdir()):
                self._say(f"the copy of the repository was deleted: {trees} is put aside")
                _aside(trees)
            if self.copy.path.exists():  # half of it was deleted
                _aside(self.copy.path)
            if not (self.folder / "id").exists():
                write_private(self.folder / "id", f"{self._id}\n".encode())
            self.copy.make(wait)
            return
        if isinstance(self.copy, Made):
            self.copy.go_on()
            return
        try:
            fetch = self.copy.fetch()
            try:
                wait(fetch)
            except BaseException:
                fetch.cancel()
                raise
            fetch.take()
        except CopyError as exc:
            if exc.kind == "base":
                raise
            self.unread = exc

    def _not_without(self, repo: Repo, state: State) -> None:
        """Branches the state knows and the copy has not, or not as far: they are in the repository the team worked in
        before, or were deleted. The team goes on without them once an admin said so."""
        lost = {b: c for b, c in state.tips.items() if not self._holds(repo, b, c)}
        lost |= {
            task_branch(i): task.base
            for i, task in state.tasks.items()
            if task.base and not task.closed and repo.commit_of(task_branch(i)) is None
        }
        without = self._decided.get("without") or {}
        left = sorted(b for b, commit in lost.items() if without.get(b) != commit)
        if left:
            raise TeamEndsError(
                f"the copy of the repository lacks work of the team: {', '.join(left)}",
                "branches",
                branches={name: lost[name] for name in left},
                copy=str(self.copy.path),
                **{"folder": said} if (said := self._decided.get("folder")) else {},  # else it is asked again
            )
        for branch in [b for b in lost if b in state.tips]:
            if there := repo.commit_of(branch):
                state.tips[branch] = there  # as far as it goes
            else:
                del state.tips[branch]
        gone = {m for m in state.order if milestone_branch(m) in lost and milestone_branch(m) not in state.tips}
        state.order = [m for m in state.order if m not in gone]
        state.apart = {k: a for k, a in state.apart.items() if a["milestone"] not in gone}
        for task_id, task in state.tasks.items():
            if task_branch(task_id) in lost:
                task.base = ""
                task.talks.clear()  # its sessions remember code that is not there

    def _holds(self, repo: Repo, branch: str, commit: str) -> bool:
        """Whether the work a branch had is there: on it, or in the base branch, where it was merged."""
        try:
            tips = [c for c in (repo.commit_of(branch), repo.commit_of(self.team.base_branch)) if c]
            return any(repo.has(commit, tip) for tip in tips)
        except GitError:
            return False
