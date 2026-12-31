"""What the owner agrees to before it is used: files that steer every later session or run outside the sandbox, and
packages that do not come from the registry. And `setup`, the one command of the repository the runner itself runs."""

import hashlib
import os
import re
import signal
import subprocess
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from difflib import unified_diff
from itertools import pairwise
from pathlib import Path, PurePosixPath

from orylunex.runner.git import PRIVATE_DIR, Repo, Worktree
from orylunex.runner.orbitfile import Team
from orylunex.runner.packages import LOCKS, MANIFESTS, NOT_READ, SKIPPED, listed, lock_changes, manifest_changes
from orylunex.runner.processes import descendants, kill_left, signal_group, started_at
from orylunex.runner.state import Lock

STEERING = {"claude.md", "claude.local.md", "agents.md", ".mcp.json"}
INSTALLING = {".npmrc", ".yarnrc", ".pnpmfile.cjs", ".pnpmfile.mjs", "pnpm-workspace.yaml", ".yarnrc.yml"}
WITH_SCRIPTS = {"setup.py", "makefile"}
FROM_ELSEWHERE = "installs from elsewhere"
SETUP_MINUTES = 20
MOST_LINKED = 200_000
"""Files looked at behind links to folders, before the links count as made to never end."""

_IMPORT = re.compile(r"(?:^|\s)@([\w./~-]+)")


class StuckError(Exception):
    """It cannot go on; why, in words."""


class UnsafeError(StuckError):
    """Something the runner never uses, whoever agrees."""


@dataclass(frozen=True)
class Change:
    """Something the owner is asked about: `digest` names its content, so that one answer holds wherever it is."""

    digest: str
    path: str
    what: str
    before: str = ""
    after: str = ""


def title(name: str, change: Change) -> str:
    return f"{name}: {change.path} is {change.what}: use it"


def shown(change: Change) -> str:
    if not change.before:
        return change.after
    lines = unified_diff(change.before.splitlines(), change.after.splitlines(), "before", "after", lineterm="")
    return "\n".join(lines)


def _digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode(errors="surrogatepass")).hexdigest()[:16]


def _blob(data: bytes) -> str:
    """The id git gives to this content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def walk(top: Path, skipped: set[str] = SKIPPED) -> Iterator[Path]:
    """Every file and link of a worktree, relative to it, ignored ones too."""
    for folder, folders, files in os.walk(top):
        here = Path(folder)
        links = [f for f in folders if (here / f).is_symlink()]
        folders[:] = [f for f in folders if f not in skipped and f not in links]
        yield from ((here / name).relative_to(top) for name in (*files, *links))


def linked(top: Path) -> set[str]:
    """The files that links to folders of the worktree lead to, by the path through the links. `.claude` may be such a
    link, and Claude Code reads through it. Not behind a link called `node_modules`, as in the folder of that name."""
    root = top.resolve()
    found: set[str] = set()
    todo: list[tuple[Path, tuple[Path, ...]]] = [
        (p, ()) for p in walk(top) if p.name not in SKIPPED and (top / p).is_symlink()
    ]
    looked = 0
    while todo:
        shown, followed = todo.pop()
        target = (top / shown).resolve()
        if not target.is_relative_to(root):
            found.add(str(shown))  # refused when it is guarded
            continue
        if not target.is_dir() or target in followed:
            continue
        for relative in walk(target):
            looked += 1
            if looked > MOST_LINKED:
                raise UnsafeError("its links to folders lead to too many files")
            if (target / relative).is_symlink() and (target / relative).is_dir():
                if relative.name not in SKIPPED:
                    todo.append((shown / relative, (*followed, target)))
            else:
                found.add(str(shown / relative))
    return found


def _followed(top: Path, path: str) -> tuple[str, list[str]]:
    """Where a path of the worktree leads, and every link on the way."""
    here, links = PurePosixPath(), list[str]()
    todo = list(reversed(PurePosixPath(path).parts))
    while todo:
        part = todo.pop()
        if part == "..":
            if not here.parts:
                raise UnsafeError(f"{path} is a link that leads outside the worktree")
            here = here.parent
            continue
        step = here / part
        if not (top / step).is_symlink():
            here = step
            continue
        links.append(str(step))
        to = PurePosixPath(os.readlink(top / step))
        if to.is_absolute():
            inside = next((t for t in (top, top.resolve()) if to.is_relative_to(t)), None)
            if inside is None:
                raise UnsafeError(f"{path} is a link that leads outside the worktree")
            here, to = PurePosixPath(), to.relative_to(inside)
        if len(links) > 40:
            raise UnsafeError(f"{path} is a link without an end")
        todo += reversed(to.parts)
    return str(here), links


def refuse_links_outside(top: Path) -> None:
    """A link that leads outside the worktree: an install would write through it, a session read through it."""
    root = top.resolve()
    for relative in walk(top, {".git"}):
        path = top / relative
        if path.is_symlink() and relative.parts != (".git",) and not path.resolve().is_relative_to(root):
            raise UnsafeError(f"{relative} is a link that leads outside the worktree")


def is_guarded(path: str, team: Team) -> bool:
    parts = Path(path.casefold()).parts
    names = STEERING | INSTALLING
    if team.setup_runs_scripts:
        names = names | WITH_SCRIPTS | MANIFESTS | LOCKS
    by_owner = any(parts[: len(g)] == g for g in (Path(g.casefold()).parts for g in team.guarded))
    yarns = {".yarn/releases", ".yarn/plugins"} & {"/".join(pair) for pair in pairwise(parts)}
    return parts[-1] in names or ".claude" in parts or bool(yarns) or by_owner


def _imports(texts: Mapping[str, str]) -> set[str]:
    """The files the steering files bring in with `@path`, as paths of the repository."""
    found = set()
    for path, text in texts.items():
        for name in _IMPORT.findall(text):
            target = os.path.normpath(Path(path).parent / name.rstrip("."))
            if not target.startswith((".." + os.sep, "/")) and target not in ("..", "."):
                found.add(target)
    return found


def changes(repo: Repo, tree: Worktree, base: str, agreed: str, team: Team) -> list[Change]:
    """The guarded files of a worktree that differ from those of `base` (the point its branch left the agreed base
    commit), in any folder, whatever git ignores. What the history of the commit `agreed` once had is left out."""
    old = repo.files(base)
    new = {str(p): tree.path / p for p in walk(tree.path)}
    through = linked(tree.path)
    new |= {p: tree.path / p for p in through}
    spelled: dict[str, set[str]] = {}  # macOS opens a file whatever the case it is named with
    for path in {*old, *new}:
        spelled.setdefault(_one_case(path), set()).add(path)
    known = {p for p in {*old, *new} if is_guarded(p, team)}
    todo = {p for p in known if Path(p.casefold()).name in STEERING}
    for _ in range(5):  # as deep as Claude Code follows imports
        texts = {p: _text(new[p]) for p in todo if p in new} | {
            f"{p}": repo.text(old[p]) for p in todo if p in old and p not in new
        }
        todo = {p for name in _imports(texts) for p in spelled.get(_one_case(name), ())} - known
        known |= todo
        if not todo:
            break
    found = []
    for path in sorted(known):
        if path not in new:
            found.append(Change(_digest("missing", path), path, "removed", repo.text(old[path])))
            continue
        full = new[path]
        if full.is_symlink() and not full.resolve().is_relative_to(tree.path.resolve()):
            raise UnsafeError(f"{path} is a link that leads outside the worktree")
        if full.is_dir():
            continue  # a link to a folder: its files are looked at through it
        if not full.is_file():
            raise UnsafeError(f"{path} is not a file")
        blob = _blob(full.read_bytes())
        if old.get(path) == blob or repo.ever_had(agreed, path, blob):
            continue
        real, links = _followed(tree.path, path) if path in through or full.is_symlink() else (path, [])
        if links:
            same_links = all(old.get(link) == _blob(os.readlink(tree.path / link).encode()) for link in links)
            asked_there = is_guarded(real, team) and real in new and real not in through
            if (same_links and asked_there) or _same_behind(repo, old, agreed, real, blob, same_links, team):
                continue
        known_at = real if links else path
        before = repo.text(old[known_at]) if known_at in old else ""
        found.append(Change(_digest(path, blob), path, "changed" if path in old else "new", before, _text(full)))
    return found


def _one_case(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def _same_behind(
    repo: Repo, old: Mapping[str, str], agreed: str, real: str, blob: str, same_links: bool, team: Team
) -> bool:
    """Whether a file seen through a link was agreed to where it really is. A new link to a file that steered nobody
    there makes it steer: that is asked."""
    return (same_links or is_guarded(real, team)) and (old.get(real) == blob or repo.ever_had(agreed, real, blob))


def _text(path: Path) -> str:
    """Of a file only: reading a pipe would wait for ever."""
    try:
        return path.read_text(errors="replace") if path.is_file() else ""
    except OSError:
        return ""


def package_changes(repo: Repo, tree: Worktree, base: str, team: Team) -> list[Change]:
    """What the owner is asked before an install without scripts."""
    if not team.setup or team.setup_runs_scripts:
        return []  # nothing is installed; or every manifest and lock file is a guarded file already
    old, found = repo.files(base), []
    for relative in listed(repo, tree, LOCKS | {"package.json"} | NOT_READ):
        path, name = str(relative), relative.name.casefold()
        before = repo.text(old[path]) if path in old else ""
        after = _text(tree.path / relative)
        lines = lock_changes(before, after, name) if name in LOCKS else manifest_changes(path, before, after)
        if lines:
            shown = "\n".join(lines[:50])
            found.append(Change(_digest(path, *lines), path, FROM_ELSEWHERE, "", shown))
    return found


def packages_digest(repo: Repo, tree: Worktree) -> str:
    """Moves when a manifest or a lock file does. Not one that git ignores: a build writes such files."""
    files = listed(repo, tree, MANIFESTS | LOCKS)
    return _digest(*(f"{p}:{_blob((tree.path / p).read_bytes())}" for p in files))


def has_packages(tree: Worktree, team: Team) -> bool:
    """Whether `setup` has something to install. npm and pnpm would write a manifest where there is none."""
    return team.setup_runs_scripts or any((tree.path / name).is_file() for name in {"package.json"} | NOT_READ)


def cache_variables(tree: Path) -> dict[str, str]:
    """Package caches of the worktree's own, never the owner's: a script could plant a package in those."""
    cache = tree / PRIVATE_DIR
    return {"npm_config_cache": str(cache / "npm"), "UV_CACHE_DIR": str(cache / "uv")}


def setup_variables(repo: Repo, base: str) -> dict[str, str]:
    """pnpm neither downloads another pnpm named by the repository nor runs a pnpmfile the owner never agreed to."""
    has_file = any(Path(p).name.startswith(".pnpmfile.") for p in repo.files(base))
    found = {"pnpm_config_manage_package_manager_versions": "false"}
    return found if has_file else {**found, "pnpm_config_ignore_pnpmfile": "true"}


def run_setup(
    repo: Repo,
    tree: Worktree,
    base: str,
    team: Team,
    env: dict[str, str],
    *,
    since: str = "",
    lock: Lock | None = None,
    meanwhile: Callable[[], None] = lambda: None,
) -> str | None:
    """Installs in a worktree nobody works in; None, or the end of what it said when it failed. The owner agreed to
    what `changes` and `package_changes` found. `since`: the commit this work began at, whose packages are not its own.
    It holds the worktree's `lock`, as a session does, and `meanwhile` is called each second."""
    before = repo.uncommitted(tree)
    repo.clear_ignored(tree)
    refuse_links_outside(tree.path)
    with tempfile.TemporaryFile() as said:
        try:
            process = subprocess.Popen(
                list(team.setup),
                cwd=tree.path,
                env=env | cache_variables(tree.path) | setup_variables(repo, base),
                stdin=subprocess.DEVNULL,
                stdout=said,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                pass_fds=() if lock is None or lock.fd is None else (lock.fd,),
            )
        except OSError as exc:
            return f"it could not be run: {exc.strerror}"
        if lock is not None:
            lock.note(f"{process.pid} {started_at(process.pid)}")
        if not _ended(process, meanwhile):
            return f"it was still running after {SETUP_MINUTES} minutes"
        if process.returncode != 0:
            said.seek(0)
            return said.read().decode(errors="replace")[-2000:]
    _forget_locks(repo, tree, since or base, before)
    return None


def _ended(process: "subprocess.Popen[bytes]", meanwhile: Callable[[], None]) -> bool:
    """Waits for `setup`; False when it took too long. Nothing it started goes on after it."""
    until = time.monotonic() + SETUP_MINUTES * 60
    left: dict[int, str] = {}
    try:
        while time.monotonic() < until:
            try:
                process.wait(min(1, max(0.01, until - time.monotonic())))
                return True
            except subprocess.TimeoutExpired:
                meanwhile()
        return False
    finally:
        if process.poll() is None:
            left = descendants(process.pid)
        signal_group(process.pid, signal.SIGKILL)
        process.wait()
        kill_left(left)


def _forget_locks(repo: Repo, tree: Worktree, since: str, before: set[str]) -> None:
    """An install writes lock files even when nobody changed a package. Left there, they would pass for work that the
    teammate did not commit. Once a manifest changed they are part of the work, and stay."""
    old = repo.files(since)
    manifests = {str(p): tree.path / p for p in listed(repo, tree, MANIFESTS)}
    known = {p for p in old if Path(p).name.casefold() in MANIFESTS and not SKIPPED & set(Path(p).parts)}
    if set(manifests) != known or any(_blob(full.read_bytes()) != old[p] for p, full in manifests.items()):
        return
    for path in repo.uncommitted(tree) - before:
        if Path(path).name.casefold() in LOCKS:
            repo.put_back(tree, path)
