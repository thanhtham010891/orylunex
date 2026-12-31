"""What a commit, or a merge that is not made yet, changes that the owner agrees to first."""

from collections.abc import Mapping

from orylunex.runner import guard
from orylunex.runner.git import Repo, Worktree
from orylunex.runner.orbitfile import Team
from orylunex.runner.state import State

LOOK = "merge"
"""The worktree where the runner looks at a commit before it is merged: nobody works there."""


class Look:
    def __init__(self, repo: Repo, team: Team, state: State, identity: dict[str, str]):
        self._repo, self._team, self._state, self._identity = repo, team, state, identity
        self._seen: dict[str, list[guard.Change]] = {}  # by files, and where they left the base
        self._merged: dict[tuple[str, str], list[guard.Change]] = {}

    def differences(
        self, tree: Worktree, tip: str, *, packages: bool = False, held: Mapping[str, str] | None = None
    ) -> list[guard.Change]:
        """`held`: the files of the commit a worktree was made of, when only that commit counts."""
        base = self._repo.merge_base(tip, self._state.base) or self._state.base
        found = guard.changes(self._repo, tree, base, self._state.base, self._team, held)
        if packages:
            found += guard.package_changes(self._repo, tree, base, self._team, held)
        return self._not_agreed(found)

    def _not_agreed(self, found: list[guard.Change]) -> list[guard.Change]:
        return [c for c in found if c.digest not in self._state.agreed]

    def at(self, commit: str) -> list[guard.Change]:
        """Of a commit, packages from elsewhere too, seen in a worktree that holds this commit and nothing else.
        What the files hold is read from the commit: git writes some otherwise on the disk."""
        base = self._repo.merge_base(commit, self._state.base) or self._state.base
        files = f"{self._repo.tree_of(commit)}:{base}"  # the milestone's next tip is the merge looked at before
        if files not in self._seen:
            tree, _ = self._repo.worktree(self._team.worktrees / LOOK, None, commit)
            self._repo.reset(tree, None, commit)
            self._repo.clear_ignored(tree)
            held = self._repo.files(commit)
            guard.refuse_one_name(held, self._repo.files(base))
            self._seen[files] = self.differences(tree, commit, packages=True, held=held)
        return self._not_agreed(self._seen[files])

    def only_merged(self, tip: str, commit: str) -> list[guard.Change]:
        """What steers in the merge of two commits, and in neither as it is there: git follows a file that one side
        moved, and one side can name a file that the other changed. ConflictError when they do not go together."""
        if (tip, commit) not in self._merged:
            merged, found = self._repo.merge(tip, commit, "to look at", self._identity), list[guard.Change]()
            if not any(self._repo.same_files(merged, side) for side in (tip, commit)):
                known = {c.digest for side in (tip, commit) for c in self.at(side)}
                found = [c for c in self.at(merged) if c.digest not in known and c.what != guard.FROM_ELSEWHERE]
            self._merged[tip, commit] = found
        return self._not_agreed(self._merged[tip, commit])
