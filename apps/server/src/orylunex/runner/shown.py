"""What the web app shows of the code: the base branch as it was last read, and the finished milestones that are not in
it, which are nowhere else than in orbit's copy. Kept in a file, as it is asked for while no orbit runs too."""

import json
from pathlib import Path
from typing import Any

from orylunex.core.files import write_private
from orylunex.runner.approved import Held
from orylunex.runner.commits import PREFIX, milestone_branch, task_branch
from orylunex.runner.copy import Follower
from orylunex.runner.loop import Runner
from orylunex.runner.rules import is_ci

FILE = "code.json"
MOST = 20
"""Files of a CI that are named of one milestone."""


class Shown:
    def __init__(self, folder: Path, copy: Path, follower: Follower):
        self._file, self._copy, self._follower = folder / FILE, copy, follower
        self._of: Any = None
        self._there: set[int] | None = None  # the milestones with a branch in the copy, also when the state forgot them

    def last_read(self) -> int:
        """When the base branch was read by an orbit before this one; 0 when nobody knows."""
        return int((read(self._file.parent) or {}).get("at", 0))

    def write(self, runner: Runner) -> None:
        """After a round: git is asked only when something changed."""
        state, view = runner.state, runner.view
        if view is None:
            return
        open_ones = {m["id"] for m in view["milestones"] if m["open"] or not m["tasks"]}
        repo, branch = runner.runs.repo, runner.team.base_branch
        if self._there is None:
            numbers = (name.rpartition("/m-")[2] for name in repo.branches(f"{PREFIX}/m-*"))
            self._there = {int(n) for n in numbers if n.isdecimal()}
        finished = [m for m in sorted(self._there | set(state.order)) if m not in open_ones]
        begun = sorted(i for i, task in state.tasks.items() if task.base)
        held = dict(runner.runs.places.base.held)
        of = (finished, dict(state.tips), state.base, self._follower.read_at, begun, held)
        if of == self._of:
            return
        base = repo.commit_of(branch) or ""
        there = repo.branches(f"{PREFIX}/*")
        left = [m for m in finished if runner.runs.places.base.unmerged(m)]
        said = {
            "branch": branch,
            "commit": base,
            "at": self._follower.read_at,
            "copy": str(self._copy),
            "made": runner.team.made,
            "repository": str(runner.team.repository),
            "milestones": [self._milestone(runner, m, base) | _held(held.get(m, Held(""))) for m in left],
            "merged": [m for m in finished if m not in left and milestone_branch(m) in there],
            "tasks": [i for i in begun if task_branch(i) in there],
        }
        draft = self._file.with_suffix(".tmp")
        draft.unlink(missing_ok=True)
        write_private(draft, json.dumps(said).encode())
        draft.replace(self._file)
        self._of = of

    @staticmethod
    def _milestone(runner: Runner, milestone: int, base: str) -> dict[str, Any]:
        repo, branch = runner.runs.repo, milestone_branch(milestone)
        tip = repo.commit_of(branch) or ""
        start = repo.merge_base(base, tip) or base
        old, new = repo.files(start), repo.files(tip)
        ci = sorted(p for p in {*old, *new} if is_ci(p) and old.get(p) != new.get(p))
        return {"task": milestone, "branch": branch, "commit": tip, "base": start, "ci": ci[:MOST]}


def _held(held: Held) -> dict[str, Any]:
    return {"held": held.why, "conflicts": held.files, "of": held.of}


def read(folder: Path) -> dict[str, Any] | None:
    """None when no team worked there yet, or the file is not one of `Shown`."""
    try:
        said = json.loads((folder / FILE).read_text())
        texts = [said["branch"], said["commit"], said["copy"]]
        numbers = list[Any]()
        for m in said["milestones"]:
            texts += [m["branch"], m["commit"], m["base"], *m["ci"]]
            files = m.setdefault("conflicts", [])
            texts += [m.setdefault("held", "conflict" if files else ""), *files]
            numbers += [m["task"], *m.setdefault("of", [])]
        said = {"made": False, "repository": "", "merged": [], "tasks": []} | said  # of an orbit before 0.3.0 was done
        texts.append(said["repository"])
        numbers += [said["at"], *said["merged"], *said["tasks"]]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    right = (
        all(isinstance(t, str) for t in texts)
        and all(type(n) is int for n in numbers)
        and isinstance(said["made"], bool)
    )
    return said if right else None
