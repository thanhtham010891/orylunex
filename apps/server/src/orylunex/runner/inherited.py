"""The check of the owner's git folder, made once, before anything of this version works there: whether it is as git
leaves it."""

import hashlib
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.runner.commits import PREFIX
from orylunex.runner.git import Repo
from orylunex.runner.orbitfile import Team
from orylunex.runner.state import State

LOOKED = "looked:git-folder"
"""Kept among what was agreed to: an earlier version would not read a state with a new field."""
_FORGED = re.compile(r"mismatch|packed .* corrupt|does not match")
_BROKEN = re.compile(r"corrupt|is empty|unable to|cannot be read|garbage|offset")
_MANY = 10
_NOT_WALKED = {"modules", "lfs", "annex"}
"""Not looked through for links: tools make them there."""


def look_once(repo: Repo, team: Team, state: State, say: Callable[[str], None], yes: Callable[[str], bool]) -> None:
    """InvalidError, with what to do about it, when something there is not as git leaves it, and the owner does not say
    `yes` to it. Looked at again when a version before 0.2.4 worked there since."""
    team_at = team.worktrees.resolve()
    if LOOKED in state.agreed and not any(at.is_relative_to(team_at) and at.is_dir() for _, at in repo.linked()):
        return
    say("checking the repository's git folder, once: this can take a while")
    said = repo.fsck()
    if forged := next((line for line in said if _FORGED.search(line)), ""):
        raise InvalidError(
            f"{repo.path} holds an object that is not what its name says ({forged}). Clone the repository again from"
            " where you push it, or bring back a copy from before, and start the team there"
        )
    broken = [line for line in said if _BROKEN.search(line)]
    found = [
        *(f"git fsck says: {line}" for line in broken[:_MANY]),
        *[f"git fsck says {len(broken) - _MANY} lines more like these"] * (len(broken) > _MANY),
        *_of_indexes(repo),
        *_of_alternates(repo, team),
        *_of_refs(repo, team.base_branch),
        *_of_files(repo, team.base_branch),
        *_of_links(repo, team),
    ]
    known = f"{LOOKED}:{hashlib.sha256(repr(found).encode(errors='surrogatepass')).hexdigest()[:16]}"
    if found and known not in state.agreed:
        say(
            f"{repo.path} has in its git folder what git by itself seldom leaves, and what could show you other code"
            " than your own, or run a program:\n" + "\n".join(found)
        )
        if not yes("Is all of that yours, or harmless? Type yes to go on, and you are not asked again:"):
            raise InvalidError(
                "delete in the git folder what is not yours, then start again. If all of it is yours, start orbit in a"
                " terminal and type yes"
            )
        state.agreed.append(known)
    if LOOKED not in state.agreed:
        state.agreed.append(LOOKED)


def _of_indexes(repo: Repo) -> Iterator[str]:
    """Files git makes from the objects, and believes: `git fsck` does not hold all of them against the objects."""
    info, pack = repo.common / "objects" / "info", repo.common / "objects" / "pack"
    if (graphs := [p for p in (info / "commit-graph", info / "commit-graphs") if p.exists()]) and (
        repo.told("commit-graph", "verify", "--no-progress", believes="core.commitGraph") is None
        or repo.told(*_HISTORY, believes="core.commitGraph") != repo.told(*_HISTORY)
    ):
        yield from (f"{p}, which is not right: delete it, git makes it again" for p in graphs)
    if (pack / "multi-pack-index").exists() and (
        repo.told("multi-pack-index", "verify", "--no-progress", believes="core.multiPackIndex") is None
    ):
        yield f"{pack}/multi-pack-index, which is not right: delete it, git makes it again"


_HISTORY = ("log", "--all", "--format=%H %T %P")


def _of_alternates(repo: Repo, team: Team) -> Iterator[str]:
    objects = repo.common / "objects"
    listed = objects / "info" / "alternates"
    for line in listed.read_text(errors="surrogateescape").splitlines() if listed.is_file() else []:
        if line and not line.startswith("#"):
            at = (objects / line).resolve()
            if at.is_relative_to(team.worktrees.resolve()):
                raise InvalidError(f"{listed} has git read objects from {at}, where the team works: delete that line")
            yield f"{listed}, which has git read objects from {at} too"


def _of_refs(repo: Repo, base_branch: str) -> Iterator[str]:
    for name in repo.git("for-each-ref", "--format=%(refname)").splitlines():
        short = name.removeprefix("refs/")
        if short.startswith("replace/"):
            yield f"{name}, which puts one commit in the place of another: git replace -d {short[8:]}"
        elif _passes_for(short.removeprefix("tags/"), base_branch):
            yield f"{name}, which git takes for the branch of that name: git update-ref -d {name}"


def _passes_for(name: str, base_branch: str) -> bool:
    return name == base_branch or name.startswith((f"{PREFIX}/m-", f"{PREFIX}/task-"))


def _of_files(repo: Repo, base_branch: str) -> Iterator[str]:
    common = repo.common
    for path in (common / PREFIX, common / base_branch):
        if path.exists():
            yield f"{path}, which git takes for a branch"
    if (common / "info" / "grafts").exists():
        yield f"{common}/info/grafts, which changes the history that git shows"
    for path in (common / "config.worktree", *sorted((common / "worktrees").glob("*/config.worktree"))):
        if path.exists():
            yield f"{path}, more settings for git, which can name programs"
    for path in sorted((common / "worktrees").glob("*/commondir")):
        if not path.is_file() or path.read_text(errors="replace").strip() != "../..":
            yield f"{path}, which sends git to another folder"
    for path in sorted((common / "refs" / "heads").rglob("*")):
        if named := _named_by(path):
            yield f"{path}, a branch that is another name of {named}: delete that file"


def _of_links(repo: Repo, team: Team) -> Iterator[str]:
    for folder, folders, files in os.walk(repo.common):
        for path in (Path(folder) / name for name in (*folders, *files)):
            if path.is_symlink():
                if path.resolve().is_relative_to(team.worktrees.resolve()):
                    raise InvalidError(f"{path} is a link to {os.readlink(path)}, where the team works: delete it")
                yield f"{path}, a link to {os.readlink(path)}"
        if Path(folder) == repo.common:
            folders[:] = [f for f in folders if f not in _NOT_WALKED]


def _named_by(branch: Path) -> str:
    text = branch.read_text(errors="replace") if branch.is_file() else ""
    return text[4:].strip() if text.startswith("ref:") else ""
