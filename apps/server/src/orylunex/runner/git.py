"""The runner's own git: branches and worktrees, outside the sandbox, in folders that agents write in. So it never
trusts what it finds there: hooks and the file monitor are off, and the folders git works on come from the
repository's own list, never from the worktree."""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.runner.processes import whole_paths

PREFIX = "orylunex"
OLDEST = (2, 38)
_SAFE = tuple(
    word
    for setting in (
        "core.hooksPath=/dev/null",
        "core.fsmonitor=false",
        "core.untrackedCache=false",
        "core.sparseCheckout=false",
        "protocol.allow=never",
        "submodule.recurse=false",
    )
    for word in ("-c", setting)
)
PRIVATE_DIR = ".orylunex"
"""An ignored folder in each worktree: the package caches of its sessions."""


class GitError(Exception):
    """A git command that failed: its last line."""


class ConflictError(Exception):
    """Two commits that do not go together: the files."""

    def __init__(self, files: list[str]):
        super().__init__(", ".join(files))
        self.files = files


def can_merge() -> bool:
    """Whether this git merges without a checkout: since 2.38."""
    said = subprocess.run(["git", "version"], env=_environment(), capture_output=True, text=True, check=False).stdout
    found = re.search(r"(\d+)\.(\d+)", said)
    return found is not None and (int(found[1]), int(found[2])) >= OLDEST


def task_branch(task_id: int) -> str:
    return f"{PREFIX}/task-{task_id}"


def milestone_branch(milestone_id: int) -> str:
    return f"{PREFIX}/m-{milestone_id}"


def _environment() -> dict[str, str]:
    """The owner's, without any variable that points git elsewhere."""
    kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    kept["PATH"] = whole_paths(kept.get("PATH", os.defpath))
    return {**kept, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}


@dataclass(frozen=True)
class Worktree:
    path: Path
    git_dir: Path  # the repository's own folder for it


class Repo:
    def __init__(self, path: Path):
        self.path = path
        top = self._plain("rev-parse", "--show-toplevel")
        if Path(top).resolve() != path.resolve():
            raise InvalidError(f"{path} is not the top folder of a git repository")
        self.common = Path(self._plain("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()

    def _done(
        self, args: tuple[str, ...], cwd: Path, extra: dict[str, str], given: str = ""
    ) -> "subprocess.CompletedProcess[str]":
        return subprocess.run(
            ["git", *_SAFE, *args],
            cwd=cwd,
            input=given,
            env=_environment() | extra,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )

    def _run(self, args: tuple[str, ...], cwd: Path, extra: dict[str, str], given: str = "") -> str:
        done = self._done(args, cwd, extra, given)
        if done.returncode != 0:
            said = (done.stderr.strip() or done.stdout.strip()).splitlines()
            raise GitError(f"git {args[0]}: {said[-1] if said else f'exit {done.returncode}'}")
        return done.stdout

    def _plain(self, *args: str) -> str:
        try:
            return self._run(args, self.path, {}).strip()
        except (GitError, OSError) as exc:
            raise InvalidError(f"{self.path} is not a git repository: {exc}") from None

    def git(self, *args: str, env: dict[str, str] | None = None) -> str:
        """In the repository itself, on its shared folder only: never on the owner's own checkout."""
        return self._run(args, self.common, {**(env or {}), "GIT_DIR": str(self.common)}).strip()

    def inside(self, tree: Worktree, *args: str, given: str = "") -> str:
        """In a worktree, whatever its `.git` file says by now. Its own settings go first: a session can write them, and
        they can name programs that git runs. So do links: git would write through them."""
        if tree.path.is_symlink():
            raise GitError(f"{tree.path} is a link, not the worktree that was made there")
        (tree.git_dir / "config.worktree").unlink(missing_ok=True)
        self._drop_links(tree.git_dir)
        if not (tree.git_dir / "HEAD").exists():  # a git folder has one; `put_on` and `reset` say which
            (tree.git_dir / "HEAD").write_text(f"ref: refs/heads/{PREFIX}/none\n")
        where = {"GIT_DIR": tree.git_dir, "GIT_COMMON_DIR": self.common, "GIT_WORK_TREE": tree.path}
        return self._run(args, tree.path, {k: str(v) for k, v in where.items()}, given).rstrip("\n")

    def _drop_links(self, git_dir: Path) -> None:
        """In the folders of git that a session writes in, git itself makes no link."""
        for top in (git_dir, self.common / "logs" / "refs" / "heads" / PREFIX):
            for folder, folders, files in os.walk(top):
                for name in (*folders, *files):
                    path = Path(folder) / name
                    if path.is_symlink():
                        path.unlink()

    def setting(self, name: str) -> str:
        """A setting of git as the owner has it, or nothing."""
        try:
            return self.git("config", "--get", name)
        except GitError:
            return ""

    # ---------------- commits and branches ----------------

    def commit_of(self, name: str) -> str | None:
        """The commit of a branch, or of a commit's own id; None when there is none."""
        ref = name if len(name) in (40, 64) and "/" not in name else f"refs/heads/{name}"
        try:
            return self.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") or None
        except GitError:
            return None

    def has(self, commit: str, inside: str) -> bool:
        """Whether `commit` is in the history of `inside` (both commits)."""
        try:
            self.git("merge-base", "--is-ancestor", commit, inside)
        except GitError:
            return False
        return True

    def same_files(self, one: str, other: str) -> bool:
        """Whether two commits hold the same files."""
        return self.git("rev-parse", f"{one}^{{tree}}") == self.git("rev-parse", f"{other}^{{tree}}")

    def merge_base(self, one: str, other: str) -> str | None:
        try:
            return self.git("merge-base", one, other)
        except GitError:
            return None

    def count(self, commit: str, without: str) -> int:
        """How many commits the history of `commit` has that `without` lacks."""
        return int(self.git("rev-list", "--count", commit, f"^{without}"))

    # ---------------- merging, without a checkout ----------------

    def merge(self, ours: str, theirs: str, message: str, who: dict[str, str]) -> str:
        """The commit that merges `theirs` into `ours`, on no branch yet; ConflictError when they do not go together.
        No file is written outside git's own store: no hook, filter or program of the repository runs."""
        args = ("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs)
        done = self._done(args, self.common, {"GIT_DIR": str(self.common)})
        tree, *files = [entry for entry in done.stdout.split("\0") if entry] or [""]
        if done.returncode == 1 and tree:
            raise ConflictError(sorted(set(files)))
        if done.returncode != 0:
            raise GitError(f"git merge-tree: {(done.stderr.strip() or f'exit {done.returncode}').splitlines()[-1]}")
        return self.git("commit-tree", tree.strip(), "-p", ours, "-p", theirs, "-m", message, env=who)

    def move_branch(self, name: str, commit: str, before: str) -> None:
        """Only from `before`: GitError when somebody else moved it meanwhile."""
        self.git("update-ref", f"refs/heads/{name}", commit, before)

    def checked_out(self, name: str) -> bool:
        """Whether a worktree is on this branch, the owner's first one included: moving it would confuse that one."""
        heads = (self.common / "HEAD", *(self.common / "worktrees").glob("*/HEAD"))
        ref = f"ref: refs/heads/{name}"
        return any(head.is_file() and head.read_text(errors="replace").strip() == ref for head in heads)

    def make_branch(self, name: str, commit: str) -> None:
        self.git("branch", "--no-track", name, commit)

    def branches(self, pattern: str) -> dict[str, str]:
        found = self.git("for-each-ref", "--format=%(refname:short) %(objectname)", f"refs/heads/{pattern}")
        return dict(line.rsplit(" ", 1) for line in found.splitlines())

    def put_on(self, tree: Worktree, branch: str) -> None:
        """Points `HEAD` back at the worktree's own branch, whatever a script made of it."""
        if self.head_branch(tree) != branch:
            self.inside(tree, "symbolic-ref", "HEAD", f"refs/heads/{branch}")

    # ---------------- worktrees ----------------

    def ignore_private_folder(self) -> None:
        """The runner's own folder in each worktree is ignored, by the repository's local list."""
        exclude = self.common / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        text = exclude.read_text() if exclude.exists() else ""
        line = f"/{PRIVATE_DIR}/"
        if line not in text.splitlines():
            exclude.write_text(f"{text.rstrip()}\n{line}\n".lstrip())

    def find(self, path: Path) -> Worktree | None:
        """The worktree at `path`, from the repository's list."""
        for listed in (self.common / "worktrees").glob("*/gitdir"):
            if Path(listed.read_text().strip()).parent.resolve() == path.resolve():
                return Worktree(path, listed.parent)
        return None

    def worktree(self, path: Path, branch: str | None, commit: str) -> tuple[Worktree, bool]:
        """The worktree at `path`, made on `branch` (None: detached at `commit`) when there is none; and whether it
        was made."""
        self.git("worktree", "prune")
        found = self.find(path)
        if found is not None and path.is_dir():
            return found, False
        if path.exists():
            raise GitError(f"{path} is in the way: it is no worktree of this repository")
        path.parent.mkdir(mode=0o700, exist_ok=True)
        self.git(
            "worktree", "add", "--quiet", *(("--detach", str(path), commit) if branch is None else (str(path), branch))
        )
        made = self.find(path)
        if made is None:
            raise GitError(f"{path} was not made")
        return made, True

    def show_hidden(self, tree: Worktree) -> None:
        """Takes the marks off the index that make git pass over a file (`assume-unchanged`, `skip-worktree`): with one,
        a file that is missing or changed looks untouched, and a later reset writes it unseen. An index that is gone
        or cannot be read is made again from the commit, and touches no file."""
        try:
            listed = self.inside(tree, "ls-files", "-v", "-z").split("\0")
        except GitError:
            listed = []
            (tree.git_dir / "index").unlink(missing_ok=True)
        if not (tree.git_dir / "index").exists():
            self.inside(tree, "read-tree", "HEAD")
        marked = [entry[2:] for entry in listed if entry and (entry[0].islower() or entry[0] == "S")]
        if marked:
            for mark in ("--no-assume-unchanged", "--no-skip-worktree"):
                self.inside(tree, "update-index", mark, "-z", "--stdin", given="\0".join(marked) + "\0")

    def uncommitted(self, tree: Worktree) -> set[str]:
        """The files that differ from the worktree's commit, new ones too, ignored ones aside."""
        self.show_hidden(tree)
        # Not into a repository inside this one: git would follow the settings a session wrote there.
        options = ("--porcelain", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=all")
        listed = self.inside(tree, "status", *options)
        return {entry[3:] for entry in listed.split("\0") if entry}

    def put_back(self, tree: Worktree, path: str) -> None:
        """One file as the worktree's commit has it, or gone when it has none."""
        if self.inside(tree, "ls-tree", "--name-only", "HEAD", "--", path):
            self.inside(tree, "checkout", "--quiet", "HEAD", "--", path)
        else:
            (tree.path / path).unlink(missing_ok=True)

    def dirty(self, tree: Worktree) -> bool:
        """Something uncommitted, ignored files aside; or a merge that was not ended."""
        return bool(self.uncommitted(tree)) or (tree.git_dir / "MERGE_HEAD").exists()

    def reset(self, tree: Worktree, branch: str | None, commit: str) -> None:
        """Puts a worktree that nobody works in back on its own branch, at `commit`, without what is not committed;
        ignored files stay. `HEAD` first: a script could have pointed it at another branch, which the reset would
        then move."""
        (tree.git_dir / "index.lock").unlink(missing_ok=True)
        if branch is None:
            self.inside(tree, "update-ref", "--no-deref", "HEAD", commit)
        else:
            self.inside(tree, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        self.show_hidden(tree)
        self.inside(tree, "reset", "--quiet", "--hard", commit)
        self.inside(tree, "clean", "-ffdq")

    def undo(self, tree: Worktree, path: str, commit: str) -> None:
        """One file as a commit has it, or gone when it has none. A link on the way to it goes: the commit's own comes
        back."""
        parts = Path(path).parts
        steps = ["/".join(parts[: n + 1]) for n in range(len(parts))]
        target = next((s for s in steps if (tree.path / s).is_symlink()), path)
        if (tree.path / target).is_symlink() or (tree.path / target).is_file():
            (tree.path / target).unlink()
        if self.inside(tree, "ls-tree", "--name-only", commit, "--", target):
            self.inside(tree, "checkout", "--quiet", commit, "--", target)

    def clear_ignored(self, tree: Worktree) -> None:
        """Removes the ignored files of a worktree: a script could have planted a program there."""
        self.inside(tree, "clean", "-ffdXq")

    def head_branch(self, tree: Worktree) -> str:
        try:
            return self.inside(tree, "symbolic-ref", "--short", "HEAD")
        except GitError:
            return ""

    def remove(self, tree: Worktree) -> None:
        """A worktree with nothing uncommitted, its ignored files with it; its branch stays."""
        if self.dirty(tree):
            raise GitError(f"{tree.path} has uncommitted work: it stays")
        shutil.rmtree(tree.path)
        self.git("worktree", "prune")

    # ---------------- files of a commit ----------------

    def files(self, commit: str) -> dict[str, str]:
        """{path: blob id} of a commit."""
        found = {}
        for entry in self.git("ls-tree", "-r", "-z", commit).split("\0"):
            if entry:
                head, path = entry.split("\t", 1)
                found[path] = head.split()[2]
        return found

    def repositories(self, commit: str) -> set[str]:
        """The folders of a commit that are repositories of their own: it holds none of their files."""
        listed = self.git("ls-tree", "-r", "-z", commit).split("\0")
        return {entry.split("\t", 1)[1] for entry in listed if entry.startswith("160000 ")}

    def text(self, blob: str) -> str:
        return self.git("cat-file", "blob", blob)

    def ever_had(self, commit: str, path: str, blob: str) -> bool:
        """Whether a commit in the history of `commit` had this content at `path`."""
        log = self.git("log", "--format=", "--raw", "--no-abbrev", "--no-renames", "-m", commit, "--", path)
        return any(blob in line.split()[2:4] for line in log.splitlines() if line.startswith(":"))
