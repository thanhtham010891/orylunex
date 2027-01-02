"""What the owner agrees to before it is used: files that steer every later session or run outside the sandbox, and
packages that do not come from the registry. And `setup`, the one command of the repository the runner itself runs."""

import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path, PurePosixPath
from typing import IO

from orylunex.core.files import write_private
from orylunex.runner.git import PRIVATE_DIR, Repo, Worktree
from orylunex.runner.interrupts import whole
from orylunex.runner.material import Material, readable
from orylunex.runner.packages import LOCKS, MANIFESTS, NOT_READ, SKIPPED, listed, lock_changes, manifest_changes
from orylunex.runner.processes import descendants, kill_left, signal_group, started_at
from orylunex.runner.rules import CLAUDE_SETTINGS, STEERING, UNHELD, is_ci, is_guarded, one_case, with_folders
from orylunex.runner.state import Lock
from orylunex.runner.team import Team

FROM_ELSEWHERE = "installs from elsewhere"
RUNS_OUTSIDE = "obeyed outside the sandbox, with all your rights, also when a teammate changed what its commands run"
SETUP_MINUTES = 20
SAID = 2_000
MOST_LINKED = 200_000
"""Files looked at behind links to folders, before the links count as made to never end."""

_IMPORT = re.compile(r"(?:^|\s)@([\w./~-]+)")


class StuckError(Exception):
    """It cannot go on; why, in words. `said`: the end of what a command printed, for the lead alone."""

    said = ""


class SetupError(StuckError):
    def __init__(self, why: str, said: str = ""):
        super().__init__(f"setup failed: {why}")
        self.said = said[-SAID:]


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
    verb = "" if change.what == FROM_ELSEWHERE else "is "
    return f"{name}: {change.path} {verb}{change.what}: use it"


def shown(change: Change) -> str:
    if not change.before:
        return change.after
    # Only at a line feed: whatever else ends a line somewhere is part of what changes.
    lines = unified_diff(change.before.split("\n"), change.after.split("\n"), "before", "after", lineterm="")
    return "\n".join(lines)


def material(change: Change, command: str) -> Material:
    """`command`: shows it on this machine."""
    text = readable(shown(change))
    if not text:
        said = "Only characters that are no text differ." if change.before else "It is empty."
        return Material(said, files=[change.path], whole=not change.before, command=command)
    undone = change.what != RUNS_OUTSIDE  # that is asked of a file as it was before the task
    return Material(text, bool(change.before), files=[change.path], command=command, undone=undone)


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


def _had(repo: Repo, agreed: str, path: str, blob: str) -> bool:
    """Whether the owner had this content there once. It does not count for what runs with the secrets of the project:
    it may be gone because it was dangerous."""
    return not is_ci(path) and repo.ever_had(agreed, path, blob)


def refuse_one_name(held: Mapping[str, str], before: Mapping[str, str]) -> None:
    """Two files or folders of a commit that are one on a disk that passes over the case: only one could be shown."""
    old, spelled = with_folders(before), dict[str, str]()
    for path in sorted(with_folders(held)):
        other = spelled.setdefault(one_case(path), path)
        if other != path and not {path, other} <= old:
            raise UnsafeError(f"{other} and {path} have one name but for the case: rename one")


def _imports(texts: Mapping[str, str]) -> set[str]:
    """The files the steering files bring in with `@path`, as paths of the repository."""
    found = set()
    for path, text in texts.items():
        for name in _IMPORT.findall(text):
            target = os.path.normpath(Path(path).parent / name.rstrip("."))
            if not target.startswith((".." + os.sep, "/")) and target not in ("..", "."):
                found.add(target)
    return found


def changes(
    repo: Repo, tree: Worktree, base: str, agreed: str, team: Team, held: Mapping[str, str] | None = None
) -> list[Change]:
    """The guarded files of a worktree that differ from those of `base` (the point its branch left the agreed base
    commit), in any folder, whatever git ignores. What the history of the commit `agreed` once had is left out. `held`:
    the files of the commit in the worktree, when that is what counts and not how the disk has them."""
    old = repo.files(base)
    new = {str(p): tree.path / p for p in walk(tree.path)}
    through = linked(tree.path)
    new |= {p: tree.path / p for p in through}
    of_commit = {p: b for p, b in (held or {}).items() if not SKIPPED & set(Path(p).parts)}
    new |= {p: tree.path / p for p in of_commit}
    of_commit = {p: b for p, b in of_commit.items() if new[p].is_file() and not new[p].is_symlink()}

    def text(path: str) -> str:
        return repo.text(of_commit[path]) if path in of_commit else _text(new[path])

    spelled: dict[str, set[str]] = {}  # macOS opens a file whatever the case it is named with
    for path in {*old, *new}:
        spelled.setdefault(one_case(path), set()).add(path)
    known = {p for p in {*old, *new} if is_guarded(p, team)}
    todo = {p for p in known if Path(p.casefold()).name in STEERING}
    for _ in range(5):  # as deep as Claude Code follows imports
        texts = {p: text(p) for p in todo if p in new} | {
            f"{p}": repo.text(old[p]) for p in todo if p in old and p not in new
        }
        todo = {p for name in _imports(texts) for p in spelled.get(one_case(name), ())} - known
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
        blob = of_commit.get(path) or _blob(full.read_bytes())
        if old.get(path) == blob or _had(repo, agreed, path, blob):
            continue
        real, links = _followed(tree.path, path) if path in through or full.is_symlink() else (path, [])
        if links:
            same_links = all(old.get(link) == _blob(os.readlink(tree.path / link).encode()) for link in links)
            asked_there = is_guarded(real, team) and real in new and real not in through
            if (same_links and asked_there) or _same_behind(repo, old, agreed, real, blob, same_links, team):
                continue
        known_at = real if links else path
        before = repo.text(old[known_at]) if known_at in old else ""
        found.append(Change(_digest(path, blob), path, "changed" if path in old else "new", before, text(path)))
    asked = {change.path for change in found}
    named = (p for name in CLAUDE_SETTINGS for p in sorted(spelled.get(name, ())) if p in new and p not in asked)
    return found + [c for p in named if (c := _unheld(p, text(p), team))]


def take_out_unheld(tree: Worktree, team: Team, agrees: Callable[[Change], bool]) -> list[Change]:
    """Takes out of a worktree what of its settings Claude Code obeys outside the sandbox, until somebody agreed. Gives
    all there is of it."""
    found = []
    for name in CLAUDE_SETTINGS:
        folder, file = name.split("/")
        folders = [p for p in tree.path.iterdir() if one_case(p.name) == folder and p.is_dir()]
        for path in [p for at in folders for p in at.iterdir() if one_case(p.name) == file and not p.is_dir()]:
            change = _unheld(str(path.relative_to(tree.path)), _text(path), team)
            if change is None:
                continue
            found.append(change)
            if not agrees(change):
                link = path.parent.is_symlink()  # what is behind it may be outside the worktree
                (path.parent if link else path).unlink(missing_ok=True)
    return found


def _unheld(path: str, text: str, team: Team) -> Change | None:
    """Settings of Claude Code in the repository that it obeys outside the sandbox. A command of theirs, such as a hook
    that formats the code, runs files that a session can change. So they are asked about once, even unchanged."""
    if not team.sandbox:
        return None
    try:
        given = json.loads(text)
        found = {key: given[key] for key in sorted(UNHELD) if given.get(key)}
    except (ValueError, RecursionError, AttributeError):
        return Change(_digest("unheld", path, text), path, RUNS_OUTSIDE, "", text)
    shown = json.dumps(found, indent=2, ensure_ascii=False)
    return Change(_digest("unheld", path, shown), path, RUNS_OUTSIDE, "", shown) if found else None


def _same_behind(
    repo: Repo, old: Mapping[str, str], agreed: str, real: str, blob: str, same_links: bool, team: Team
) -> bool:
    """Whether a file seen through a link was agreed to where it really is. A new link to a file that steered nobody
    there makes it steer: that is asked."""
    return (same_links or is_guarded(real, team)) and (old.get(real) == blob or _had(repo, agreed, real, blob))


def _text(path: Path) -> str:
    """Of a file only: reading a pipe would wait for ever."""
    try:
        return path.read_bytes().decode(errors="replace") if path.is_file() else ""
    except OSError:
        return ""


def package_changes(
    repo: Repo, tree: Worktree, base: str, team: Team, held: Mapping[str, str] | None = None
) -> list[Change]:
    """What the owner is asked before an install without scripts."""
    if not team.setup or team.setup_runs_scripts:
        return []  # nothing is installed; or every manifest and lock file is a guarded file already
    old, found = repo.files(base), []
    for relative in listed(repo, tree, LOCKS | {"package.json"} | NOT_READ):
        path, name = str(relative), relative.name.casefold()
        if not (tree.path / relative).resolve().is_relative_to(tree.path.resolve()):
            raise UnsafeError(f"{path} is a link that leads outside the worktree")
        before = repo.text(old[path]) if path in old else ""
        of_commit = held and path in held and not (tree.path / relative).is_symlink()
        after = repo.text(held[path]) if held and of_commit else _text(tree.path / relative)
        before, after = (text.replace("\r\n", "\n") for text in (before, after))
        lines = lock_changes(before, after, name) if name in LOCKS else manifest_changes(path, before, after)
        if lines:
            found.append(Change(_digest(path, *lines), path, FROM_ELSEWHERE, "", "\n".join(lines)))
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
    output: Path | None = None,
) -> SetupError | None:
    """Installs in a worktree nobody works in; None, or why it failed. What it prints goes to `output`. The owner
    agreed to what `changes` and `package_changes` found. `since`: the commit this work began at, whose packages are not
    its own. It holds the worktree's `lock`, as a session does, and `meanwhile` is called each second."""
    see = f". What it printed is in {output}" if output is not None else ""
    before = repo.uncommitted(tree)
    repo.clear_ignored(tree)
    refuse_links_outside(tree.path)
    with _printed_to(output) as said:
        process = None
        try:
            with whole():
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
                if lock is not None:
                    lock.note(f"{process.pid} {started_at(process.pid)}")
        except OSError as exc:
            _end_now(process)
            return SetupError(f"it could not be run: {exc.strerror}")
        except KeyboardInterrupt:
            _end_now(process)
            raise
        if not _ended(process, meanwhile):
            return SetupError(f"it was still running after {SETUP_MINUTES} minutes{see}")
        if process.returncode != 0:
            said.seek(0)
            words = said.read().decode(errors="replace")
            return SetupError(f"it ended with {process.returncode}{see}", words)
    _forget_locks(repo, tree, since or base, before)
    return None


def _printed_to(output: Path | None) -> IO[bytes]:
    if output is None:
        return tempfile.TemporaryFile()
    output.unlink(missing_ok=True)
    write_private(output, b"")
    return output.open("w+b")


def _ended(process: "subprocess.Popen[bytes]", meanwhile: Callable[[], None]) -> bool:
    """Waits for `setup`; False when it took too long. Nothing it started goes on after it."""
    until = time.monotonic() + SETUP_MINUTES * 60
    try:
        while time.monotonic() < until:
            try:
                process.wait(min(1, max(0.01, until - time.monotonic())))
                return True
            except subprocess.TimeoutExpired:
                meanwhile()
        return False
    finally:
        _end_now(process)


def _end_now(process: "subprocess.Popen[bytes] | None") -> None:
    if process is None:
        return
    left = descendants(process.pid) if process.poll() is None else {}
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
