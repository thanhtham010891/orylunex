"""The base branch, as the team starts from it: which of its commits the owner agreed to, and which milestones are in
it, however they came there."""

from orylunex.runner.commits import ConflictError, GitError, milestone_branch
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.git import Repo
from orylunex.runner.material import between, compared
from orylunex.runner.owner import Owner
from orylunex.runner.state import State
from orylunex.runner.team import Team

LOOKED_AT = 300
"""Of the new commits of the base branch, how many are looked at for a milestone that came in and was changed since."""


class Base:
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner, identity: dict[str, str]):
        self.repo, self.team, self.state, self.owner, self.identity = repo, team, state, owner, identity
        self._compared: dict[tuple[str, str], bool | None] = {}  # by commits of a milestone and the base (_is_in)
        self._closed: set[int] = set()  # the milestones looked at since they were finished

    def follow(self) -> None:
        """New commits of the base branch are used once the owner agreed; until then, the team goes on without. A merge
        that gives it the very files of a milestone's branch brings nothing new, and is not asked about."""
        tip = self.repo.commit_of(self.team.base_branch)
        if tip is None:
            raise TeamEndsError(f"the branch {self.team.base_branch} is gone from the repository", "base")
        seen, before, came = self.state.seen or self.state.base, "", list[str]()
        if tip != seen:
            if not self._brings_nothing(tip, seen) and not self._agreed_base(tip, seen):
                self._join_merged(seen, before, came)
                return
            if self.repo.has(seen, tip):  # else it was rewritten, and nothing of before is known of it
                before, came = self.state.base, self.repo.on_the_way(seen, tip, LOOKED_AT)
            self.state.base = self.state.seen = tip
        self.owner.withdraw("base:")
        self._join_merged(tip, before, came)

    def _brings_nothing(self, tip: str, seen: str) -> bool:
        """Whether a new commit of the base branch only merges, or squashes, a milestone as the team left it."""
        ours = [c for branch in self.state.tips if (c := self.repo.commit_of(branch)) == self.state.tips[branch]]
        return any(
            c and self.repo.same_files(c, tip) and (self.repo.has(c, tip) or self.repo.parents(tip) == [seen])
            for c in ours
        )

    def _agreed_base(self, tip: str, seen: str) -> bool:
        name, shown = self.team.base_branch, f"git log {seen[:10]}..{tip[:10]}"
        rewritten = not self.repo.has(seen, tip)
        if not rewritten:
            title = f"{name} has new commits ({tip[:10]}): use them"
        else:
            gone = self.repo.count(seen, tip)
            title = f"{name} was rewritten ({tip[:10]}), {gone} commits are not in it any more: use it as it is"
            shown += f"\nNot in it any more: git log {tip[:10]}..{seen[:10]}"
        self.owner.withdraw("base:", f"base:{tip}")
        return self.owner.agrees(
            f"base:{tip}", title, shown, waits=False, more=lambda: between(self.repo, seen, tip, gone=rewritten)
        )

    def _join_merged(self, base: str, before: str, came: list[str]) -> None:
        """A milestone that came into the base branch without its commits, by a squash or a rebase: the base the team
        starts from gets both, with the files of the base branch. Without that, its work would come again with the next
        milestone, in conflict with itself. What was in the base `before` still is, and what is in one of the commits
        that `came` was changed there since: compared with the last one, it would seem to be missing."""
        asked = list[str]()
        for milestone in self.state.order:
            branch = milestone_branch(milestone)
            tip = self.repo.commit_of(branch)
            if tip is None or tip != self.state.tips.get(branch) or self.repo.has(tip, self.state.base):
                continue
            known = bool(before) and self.repo.has(tip, before)
            found = known or self._is_in(tip, base) or any(self._is_in(tip, commit) for commit in came)
            if not found and not self._said_to_be_in(milestone, tip, base):
                asked.append(f"in:{tip}:{base}")
                continue
            words = f"{branch} is in {self.team.base_branch}"
            self.state.base = self.repo.join(self.state.base, tip, words, self.identity)
            self.state.seen = base
            if not known:
                self.owner.say(words)
        self.owner.withdraw("in:", *asked)

    def _is_in(self, tip: str, base: str) -> bool:
        """Whether merging `tip` into `base` would change nothing: its work is there, however it came. Kept as None
        when they do not go together, or have no history in common."""
        if (tip, base) not in self._compared:
            try:
                self._compared[tip, base] = self.repo.same_when_merged(base, tip)
            except (ConflictError, GitError):
                self._compared[tip, base] = None
        return self._compared[tip, base] is True

    def _said_to_be_in(self, milestone: int, tip: str, base: str) -> bool:
        """Of an approved milestone whose lines the base branch has otherwise: only a person can tell whether they
        were changed after it came in. A wrong yes drops its work, so it is never taken for granted."""
        if milestone not in self._closed or self._compared[tip, base] is not None:
            self.owner.withdraw(f"in:{tip}:")
            return False
        branch, name = milestone_branch(milestone), self.team.base_branch
        title = (
            f"{name} ({base[:10]}) changes the same lines as {branch} ({tip[:10]}): is the milestone in {name}"
            " already, squashed or rebased? Yes only if it is, else its work is lost for the next one"
        )
        self.owner.withdraw(f"in:{tip}:", f"in:{tip}:{base}")
        return self.owner.agrees(
            f"in:{tip}:{base}",
            title,
            f"git diff {base[:10]} {tip[:10]}",
            waits=False,
            more=lambda: compared(self.repo, tip, base),
        )

    def unmerged(self, milestone: int) -> bool:
        """Whether the base branch, as it is now, lacks work of a milestone's branch."""
        tip, base = self.repo.commit_of(milestone_branch(milestone)), self.repo.commit_of(self.team.base_branch)
        if tip is None or base is None or self.repo.has(tip, base):
            return False
        # What the team starts from has it, as a squash that was changed since: unless the base branch was taken back.
        if self.repo.has(tip, self.state.base) and self.repo.has(self.state.seen or self.state.base, base):
            return False
        return not self._is_in(tip, base)

    def say_unmerged(self, unfinished: set[int]) -> bool:
        """A milestone approved and not merged: said each time it is finished. The team goes on from its branch. Whether
        one was finished since the last time."""
        closed = set(self.state.order) - unfinished
        new = closed - self._closed
        for milestone in sorted(new):
            if self.unmerged(milestone):
                self.owner.say(
                    f"milestone {milestone} is closed, and {self.team.base_branch} lacks work of"
                    f" {milestone_branch(milestone)}: merge it",
                    task=milestone,
                )
        self._closed = closed
        return bool(new)
