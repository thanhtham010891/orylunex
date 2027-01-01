"""The approved milestones of a repository that orbit made: orbit merges them, as nobody else does."""

from dataclasses import dataclass, field
from functools import partial

from orylunex.runner.base import Base
from orylunex.runner.commits import PREFIX, ConflictError, GitError, milestone_branch
from orylunex.runner.git import Repo
from orylunex.runner.material import between
from orylunex.runner.owner import Owner
from orylunex.runner.state import State
from orylunex.runner.team import Team

SEE = "The page of orbit shows how to merge it"


@dataclass(frozen=True)
class Held:
    """Why orbit does not merge an approved milestone. `why`: `conflict`, in `files`; `earlier`: it holds work of the
    milestones `of`, which nobody approved, or, `behind`, which stay out themselves; `undone`: it was taken out again;
    `asked`, or `refused`, by an admin; `failed`: git or the disk did."""

    why: str
    files: list[str] = field(default_factory=list)
    of: list[int] = field(default_factory=list)


class Approved(Base):
    def __init__(self, repo: Repo, team: Team, state: State, owner: Owner, identity: dict[str, str]):
        super().__init__(repo, team, state, owner, identity)
        self.held: dict[int, Held] = {}  # by approved milestone that is not merged
        self._asked: list[str] = []  # what the last look asked about them
        self._looked: object = None  # the milestones, as they were last looked at
        self._found: object = None  # and all else that counts for them
        self._tried: dict[int, tuple[str, str, list[str]]] = {}  # the commits that were in conflict, in these files

    def follow(self) -> None:
        self._looked = None
        super().follow()

    def look(self, approved: set[int], unfinished: set[int], *, wait: bool) -> bool:
        """At the milestones, each round. Whether one was finished since the last time."""
        if self.team.made:
            try:
                if self.merge_approved(approved, unfinished):
                    self.owner.over("approved")
            except (GitError, OSError) as exc:  # tried again once the base branch is read
                self.owner.once(f"an approved milestone is not merged: {exc}", "approved", bad=True)
        return self.say_unmerged(unfinished, wait=wait)

    def merge_approved(self, approved: set[int], unfinished: set[int]) -> bool:
        """Into the base branch of a repository that orbit made, which nobody else merges into. Looked at when one was
        approved, and each time the base branch is. False when nothing was looked at. While the base branch has commits
        that no admin agreed to, nothing is merged onto them: they may be this very work, or take it out again."""
        now = (approved.copy(), unfinished.copy(), list(self.state.order), dict(self.state.tips))
        if now == self._looked:
            return False
        base = self.repo.commit_of(self.team.base_branch)
        if base and not self._is_settled(base) and not self._is_open(base):
            try:
                self.follow()
            finally:
                self._looked = now  # what fails waits for the next look
        self._looked = now
        found = self._all_that_counts()
        if (now, found) == self._found and all(held.why != "failed" for held in self.held.values()):
            return True
        self._asked = []
        unknown = [m for m in sorted(approved - set(self.state.order)) if self.repo.commit_of(milestone_branch(m))]
        left = []
        for milestone in [*self.state.order, *unknown]:  # those, the state lost
            tip = self.repo.commit_of(milestone_branch(milestone))
            if tip and milestone in approved:
                if self.unmerged(milestone):
                    left.append(milestone)
                elif self._is_settled(base or ""):  # however it came there
                    self._is_merged(milestone, tip, base or "")
                else:
                    self._let_go(milestone)
        for milestone in set(self.held) - set(left):
            self._let_go(milestone)
        for step in (self._is_agreed, partial(self._merge_one, approved)):  # all are asked about before one is merged
            for milestone in list(left):
                try:
                    if not step(milestone):
                        left.remove(milestone)
                except (GitError, OSError) as exc:  # the others go on
                    left.remove(milestone)
                    self._hold(milestone, "failed", str(exc))
        self.owner.withdraw("merge:", *self._asked)
        self._found = (now, found)
        return True

    def _is_settled(self, base: str) -> bool:
        return base == (self.state.seen or self.state.base)

    def _is_open(self, base: str) -> bool:
        """Whether its new commits were asked about, and nobody agreed to them yet."""
        return f"base:{base}" in self.owner.questions or f"base:{base}" in self.state.passed_over

    def _all_that_counts(self) -> object:
        state = self.state
        branches = self.repo.branches(f"{PREFIX}/m-*")
        answers = (state.agreed.copy(), state.passed_over.copy())
        return branches, self.repo.commit_of(self.team.base_branch), state.base, state.seen, answers

    def _is_agreed(self, milestone: int) -> bool:
        """Whether an approved milestone may be merged, for what it is itself."""
        branch, name, (tip, base) = milestone_branch(milestone), self.team.base_branch, self._tips(milestone)
        if not self._is_settled(base):
            if f"base:{base}" in self.state.passed_over:
                self._hold(milestone, "refused", f"an admin refused the new commits of {name}", bad=False)
            else:
                self.held[milestone] = Held("asked")
            return False
        if any(self._holds(tip, merged) for merged in self.state.merged):
            self._hold(milestone, "undone", f"it was merged into {name} and taken out again: orbit merges it no more")
            return False
        if tip != self.state.tips.get(branch):
            title = f"{branch} is at {tip[:10]}, where the team did not leave it: merge that into {name}"
            if not self._may(milestone, f"merge:{branch}:{tip}", title, base, tip):
                return False
            self.state.tips[branch] = tip
        return True

    def _may(self, milestone: int, digest: str, title: str, base: str, tip: str) -> bool:
        """Whether an admin agrees to merge it as it is."""
        self._asked.append(digest)
        more = partial(between, self.repo, self.repo.merge_base(base, tip) or base, tip)
        if self.owner.agrees(digest, title, f"git log {base[:10]}..{tip[:10]}", waits=False, more=more):
            return True
        if digest in self.owner.questions:
            self.held[milestone] = Held("asked")
        else:
            self._hold(milestone, "refused", "an admin refused it", bad=False)
        return False

    def _merge_one(self, approved: set[int], milestone: int) -> bool:
        tip, base = self._tips(milestone)
        if not self._is_settled(base):  # somebody pushed meanwhile
            self.held[milestone] = Held("asked")
            return False
        if not self._lacks(tip, base):  # it came with the one before
            self._is_merged(milestone, tip, base)
            return True
        unapproved, behind = self._others_in(milestone, tip, base, approved)
        if others := unapproved or behind:
            which = "nobody approved" if unapproved else "is not merged either"
            words = f"it holds work of milestone {', '.join(map(str, others))}, which {which}"
            self._hold(milestone, "earlier" if unapproved else "behind", words, of=others)
            return False
        taken_in = (c for old in (*self.state.dropped, *self.state.merged) for c in self.repo.merge_bases(old, tip))
        if any(self._lacks(c, base) for c in taken_in):
            branch, name = milestone_branch(milestone), self.team.base_branch
            title = f"{branch} holds commits that were taken out of {name}: merge it, and they come back"
            if not self._may(milestone, f"merge:again:{branch}:{tip}", title, base, tip):
                return False
        self.owner.over(f"approved:{milestone}")
        return self._merge_approved(milestone, tip, base)

    def _others_in(self, milestone: int, tip: str, base: str, approved: set[int]) -> tuple[list[int], list[int]]:
        """The milestones whose work would come into the base branch with this one: those nobody approved, and those
        that are to stay out of it. The history tells, whatever became of their branches and of the state; of work that
        people pushed to a milestone without a task, the branches do. Not the work of a later one that an admin agreed
        to have in this one (`Places.may_merge`)."""
        found: dict[int, list[str]] = {}
        for other, commit in self.repo.merged_tasks(tip, base):
            found.setdefault(other, []).append(commit)
        order = self.state.order
        for other in order[: order.index(milestone)] if milestone in order else []:
            branch = milestone_branch(other)
            for theirs in {self.repo.commit_of(branch), self.repo.commit_of(self.state.tips.get(branch, ""))} - {None}:
                found.setdefault(other, []).extend(self.repo.merge_bases(str(theirs), tip))
        agreed = [d.split(":")[2:] for d in self.state.agreed if d.startswith("later:")]
        unapproved, behind = list[int](), list[int]()
        for other in sorted(found.keys() - {milestone}):
            out = other in self.held and self.held[other].why in ("undone", "refused", "asked")
            shared = [a[2] for a in agreed if a[:2] == [str(milestone), milestone_branch(other)]]
            commits = [c for c in found[other] if not any(self._holds(c, s) for s in shared)]
            if other not in approved:
                if any(self._lacks(c, base) for c in commits):
                    unapproved.append(other)
            elif any((out or self._was_merged(c)) and self._lacks(c, base) for c in commits):
                behind.append(other)
        return unapproved, behind

    def _was_merged(self, commit: str) -> bool:
        return any(self._holds(commit, merged) for merged in self.state.merged)

    def _let_go(self, milestone: int) -> None:
        self.held.pop(milestone, None)
        self._tried.pop(milestone, None)
        self.owner.over(f"approved:{milestone}")

    def _hold(self, milestone: int, why: str, words: str, *, of: list[int] | None = None, bad: bool = True) -> None:
        self.held[milestone] = Held(why, of=of or [])
        said = f"milestone {milestone} is approved, and not merged into {self.team.base_branch}: {words}"
        self.owner.once(said, f"approved:{milestone}", task=milestone, bad=bad, then=SEE if bad else "")

    def _merge_approved(self, milestone: int, tip: str, base: str) -> bool:
        name, onto = self.team.base_branch, self.state.base
        # What the team starts from has the same files, and knows of the milestones that came in without their commits:
        # what was changed or deleted of them since stays so, and is in no conflict.
        tried = self._tried.get(milestone)
        if tried and tried[:2] == (tip, onto):
            self.held[milestone] = Held("conflict", files=tried[2])
            return False
        # And those in it at a commit that nobody left: only for this merge, as it is not for the team to trust them.
        knows = onto
        for known, at in self.state.merged_at.items():
            if self._holds(at, base) and not self._holds(known, knows) and self.repo.commit_of(known):
                knows = self.repo.join(knows, known, "What the base branch holds", self.identity)
        try:
            new = self.repo.merge(knows, tip, f"Merge milestone {milestone}", self.identity, parent=base)
        except ConflictError as exc:
            self._tried[milestone], self.held[milestone] = (tip, onto, exc.files), Held("conflict", files=exc.files)
            words = f"milestone {milestone} is not merged into {name}: it is in conflict with what was pushed there, in"
            self.owner.say(f"{words} {exc}", task=milestone, bad=True, then=SEE)
            return False
        self.repo.move_branch(name, new, base)
        words = f"What the team starts from, with milestone {milestone}"
        self.state.base = new if onto == base else self.repo.join(new, onto, words, self.identity)
        self.state.seen = new
        self._is_merged(milestone, tip, new)
        self.owner.say(f"milestone {milestone} is merged into {name}", task=milestone)
        return True

    def _is_merged(self, milestone: int, tip: str, base: str) -> None:
        self._note_merged(tip, base)
        self._let_go(milestone)
