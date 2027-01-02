"""The base branch, as the team starts from it: which of its commits the owner agreed to, and which milestones are in
it, however they came there."""

from orylunex.runner.commits import ConflictError, GitError, milestone_branch
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.git import Repo
from orylunex.runner.material import between, compared
from orylunex.runner.owner import Owner
from orylunex.runner.state import State
from orylunex.runner.team import Team

LOOKED_AT = 100
"""Of the new commits of the base branch, how many are looked at for a milestone that came in and was changed since."""


class Base:
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner, identity: dict[str, str]):
        self.repo, self.team, self.state, self.owner, self.identity = repo, team, state, owner, identity
        self._compared: dict[tuple[str, str], bool | None] = {}  # by commits of a milestone and the base (_is_in)
        self._closed: set[int] = set()  # the milestones looked at since they were finished
        self._unsaid: set[int] = set()  # those of them that were not said to lack a merge, if they do
        self._has: dict[tuple[str, str], bool] = {}  # by commits: whether one is in the history of the other
        self._came: dict[tuple[str, str, str], bool] = {}  # by commits (_was_in)

    def follow(self) -> None:
        """New commits of the base branch are used once the owner agreed; until then, the team goes on without. A merge
        of a milestone's branch as it is brings nothing new, and is not asked about."""
        tip = self.repo.commit_of(self.team.base_branch)
        if tip is None:
            raise TeamEndsError(f"the branch {self.team.base_branch} is gone from the repository", "base")
        seen, since = self.state.seen or self.state.base, ""
        if tip != seen:
            if not self._brings_nothing(tip, seen) and not self._agreed_base(tip, seen):
                self._join_merged(seen, since)
                return
            old, self.state.base = self.state.base, tip
            if self.repo.has(seen, tip):  # else it was rewritten, and nothing of before is known of it
                since = seen
                if old != seen:  # it knows of milestones that came in without their commits
                    words = f"{self.team.base_branch}, with the milestones that are in it"
                    self.state.base = self.repo.join(tip, old, words, self.identity)
            else:
                self.state.dropped.append(seen)
            self.state.seen = tip
        self.owner.withdraw("base:")
        self._join_merged(tip, since)

    def _brings_nothing(self, tip: str, seen: str) -> bool:
        """Whether the new commits of the base branch only merge, or squash, milestones as the team left them, one after
        the other: also those of orbit itself, which died before it could note them. Each is looked at: what one brings
        and the next takes out again would be in the history of the team."""
        ours = [c for branch in self.state.tips if (c := self.repo.commit_of(branch)) == self.state.tips[branch] and c]
        if not ours or not self.repo.has(seen, tip):
            return False
        new = self.repo.new_commits(tip, seen, *ours)
        if not new:
            return tip in ours
        last = seen
        for commit in new[:LOOKED_AT]:
            first, *merged = self.repo.parents(commit) or [""]
            begins = last == seen and first in ours and self.repo.has(seen, first)
            if (first != last and not begins) or len(merged) > 1 or (merged and merged[0] not in ours):
                return False
            onto = self.state.base if first == seen else first  # the same files
            if not any(self.repo.is_merge_of(commit, o, c) for c in merged or ours for o in {first, onto}):
                return False
            last = commit
        return last == tip

    def _agreed_base(self, tip: str, seen: str) -> bool:
        name, shown = self.team.base_branch, f"git log {seen[:10]}..{tip[:10]}"
        rewritten = not self.repo.has(seen, tip)
        if not rewritten:
            title = f"{name} has new commits ({tip[:10]}): use them"
        else:
            gone = self.repo.count(seen, tip)
            commits = "1 commit is" if gone == 1 else f"{gone} commits are"
            title = f"{name} was rewritten ({tip[:10]}), {commits} not in it any more: use it as it is"
            shown += f"\nNot in it any more: git log {tip[:10]}..{seen[:10]}"
        self.owner.withdraw("base:", f"base:{tip}")
        return self.owner.agrees(
            f"base:{tip}", title, shown, waits=False, more=lambda: between(self.repo, seen, tip, gone=rewritten)
        )

    def _join_merged(self, base: str, since: str) -> None:
        """A milestone that came into the base branch without its commits, by a squash or a rebase: the base the team
        starts from gets both, with the files of the base branch. Without that, its work would come again with the next
        milestone, in conflict with itself. What is in one of the commits that came `since` was changed there again:
        compared with the last one, it would seem to be missing. It is the commit the team left that counts, whoever
        pushed to the branch or deleted it since: nobody agreed to another. It is compared with what the team starts
        from, which has the files of `base` and knows of the milestones before."""
        asked = list[str]()
        for milestone in self.state.order:
            branch = milestone_branch(milestone)
            tip = self.repo.commit_of(self.state.tips.get(branch, ""))
            if tip is None or self._holds(tip, self.state.base):
                continue
            if not self._is_in(tip, self.state.base) and not (since and self._was_in(tip, since, base)):
                if self.repo.commit_of(branch) != tip:
                    continue
                if not self._said_to_be_in(milestone, tip, base):
                    asked.append(f"in:{tip}:{base}")
                    continue
            words = f"{branch} is in {self.team.base_branch}"
            self.state.base = self.repo.join(self.state.base, tip, words, self.identity)
            self.state.seen = base
            self._note_merged(tip, base)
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

    def _was_in(self, tip: str, since: str, base: str) -> bool:
        """Whether the work of `tip` was in one of the commits from `since` to `base`. Only those that change a file of
        its own are compared: this is asked in the loop, and a busy base branch has many others."""
        key = (tip, since, base)
        if key not in self._came:
            files = self.repo.changed_files(self.repo.merge_base(since, tip) or since, tip)
            came = self.repo.on_the_way(since, base, LOOKED_AT, files)
            self._came[key] = any(self._is_in(tip, commit) for commit in came)
        return self._came[key]

    def _holds(self, commit: str, inside: str) -> bool:
        if (commit, inside) not in self._has:
            self._has[commit, inside] = self.repo.has(commit, inside)
        return self._has[commit, inside]

    def _said_to_be_in(self, milestone: int, tip: str, base: str) -> bool:
        """Of an approved milestone whose lines the base branch has otherwise: only a person can tell whether they
        were changed after it came in. A wrong yes drops its work, so it is never taken for granted."""
        if milestone not in self._closed or self._compared[tip, self.state.base] is not None:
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
        tip, base = self._tips(milestone)
        return bool(tip and base) and self._lacks(tip, base)

    def _tips(self, milestone: int) -> tuple[str, str]:
        """Of the milestone, and of the base branch, which are there."""
        name = self.team.base_branch
        return self.repo.commit_of(milestone_branch(milestone)) or "", self.repo.commit_of(name) or ""

    def _lacks(self, commit: str, base: str) -> bool:
        if self._holds(commit, base):
            return False
        # What the team starts from has it, as a squash that was changed since: unless the base branch was taken back.
        if self._holds(commit, self.state.base) and self._holds(self.state.seen or self.state.base, base):
            return False
        if any(self._holds(commit, tip) and self._holds(at, base) for tip, at in self.state.merged_at.items()):
            return False
        return not self._is_in(commit, base)

    def _note_merged(self, tip: str, base: str) -> None:
        if tip not in self.state.merged:
            self.state.merged.append(tip)
        if tip not in self.state.merged_at or not self._holds(self.state.merged_at[tip], base):
            self.state.merged_at[tip] = base

    def say_unmerged(self, unfinished: set[int], *, wait: bool = False) -> bool:
        """A milestone approved and not merged: said each time it is finished, once the base branch was read again: not
        while it is to `wait`. The team goes on from its branch. Whether one was finished since the last time."""
        closed = set(self.state.order) - unfinished
        new = closed - self._closed
        if not new and not wait:
            self._say_unmerged()
        self._unsaid = (self._unsaid | new) & closed
        self._closed = closed
        return bool(new)

    def _say_unmerged(self) -> None:
        for milestone in sorted(self._unsaid):
            if not self.team.made and self.unmerged(milestone):
                self.owner.say(
                    f"milestone {milestone} is closed, and {self.team.base_branch} lacks work of"
                    f" {milestone_branch(milestone)}: merge it",
                    task=milestone,
                )
        self._unsaid.clear()
