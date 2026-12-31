"""The runner's own git, outside the sandbox, on what the repository holds: commits, branches, merges. It takes no
hook, file monitor or filter from settings that a repository can bring, and passes over the refs that put one commit in
the place of another."""

import os
import re
import signal
import subprocess
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from types import MappingProxyType

from orylunex.core.errors import InvalidError
from orylunex.runner.interrupts import whole
from orylunex.runner.processes import signal_group, whole_paths

PREFIX = "orylunex"
JOINED = f"refs/{PREFIX}/base"
OLDEST = (2, 38)
LONGEST = 600
"""Seconds for one command of git: one thread decides everything, and would wait with it."""
SAFE = tuple(
    word
    for setting in (
        "core.hooksPath=/dev/null",
        "core.fsmonitor=false",
        "core.untrackedCache=false",
        "core.excludesFile=/dev/null",  # as in a session, which does not see the owner's either
        "core.sparseCheckout=false",
        "protocol.allow=never",
        "submodule.recurse=false",
        "core.commitGraph=false",  # what these two say of the objects, git believes
        "core.multiPackIndex=false",
        "core.attributesFile=/dev/null",  # as in a session too
    )
    for word in ("-c", setting)
)

OWN = MappingProxyType(
    {
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ATTR_NOSYSTEM": "1",
        "SSH_AUTH_SOCK": "",
    }
)
"""For orbit's own copy of a repository (copy.py): nothing of the git of the user."""


class GitError(Exception):
    """A git command that failed: its last line."""


class ConflictError(Exception):
    """Two commits that do not go together: the files."""

    def __init__(self, files: list[str]):
        super().__init__(", ".join(files))
        self.files = files


def can_merge(program: str = "git") -> bool:
    """Whether this git merges without a checkout: since 2.38."""
    said = subprocess.run(
        [program, "version"],
        env=git_environment(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    found = re.search(r"(\d+)\.(\d+)", said)
    return found is not None and (int(found[1]), int(found[2])) >= OLDEST


def in_pairs(listed: str) -> list[tuple[str, str]]:
    """What `git config -z --get-regexp` prints: names and values."""
    pairs = (entry.partition("\n") for entry in listed.split("\0") if entry)
    return [(name, value) for name, _, value in pairs]


def settings_of(file: Path, pattern: str, program: str = "git") -> list[tuple[str, str]]:
    """The settings of one file of git by a pattern of their names, without those it includes."""
    done = subprocess.run(
        [program, "config", "--file", str(file), "--no-includes", "-z", "--get-regexp", pattern],
        env=git_environment(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="surrogateescape",
        check=False,
    )
    return in_pairs(done.stdout)


def task_branch(task_id: int) -> str:
    return f"{PREFIX}/task-{task_id}"


def milestone_branch(milestone_id: int) -> str:
    return f"{PREFIX}/m-{milestone_id}"


_ALWAYS = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_NO_REPLACE_OBJECTS": "1",
    "LC_ALL": "C",
    "PYTHONSAFEPATH": "1",
}


def git_environment() -> dict[str, str]:
    """The owner's, without any variable that points git elsewhere. A filter written in Python takes no module from the
    worktree it runs in: from 3.11 on, older ones are refused (supported.py)."""
    kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    kept["PATH"] = whole_paths(kept.get("PATH", os.defpath))
    return {**kept, **_ALWAYS}


class Commits:
    """A repository by its shared folder `common`, without any worktree."""

    path: Path
    common: Path
    program: str = "git"
    own: Mapping[str, str] = MappingProxyType({})
    """What its git gets beside the environment of the runner."""

    def _done(
        self, args: tuple[str, ...], cwd: Path, extra: dict[str, str], given: str = "", *, limited: bool = True
    ) -> "subprocess.CompletedProcess[str]":
        command = [self.program, *SAFE, *args]
        with whole():
            started = subprocess.Popen(
                command,
                cwd=cwd,
                env=git_environment() | dict(self.own) | extra,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,  # to end what git started with it
            )
        with started as process:
            try:
                read = process.communicate(given.encode(errors="surrogateescape"), LONGEST if limited else None)
            except BaseException as exc:
                signal_group(process.pid, signal.SIGTERM)  # it takes its locks away
                with suppress(subprocess.TimeoutExpired):
                    process.wait(5)
                signal_group(process.pid, signal.SIGKILL)
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise GitError(f"git {args[0]}: it was still running after {LONGEST // 60} minutes") from None
                raise
        # Names of files as Python reads them from the disk, and each carriage return as it is.
        out, err = (said.decode(errors="surrogateescape") for said in read)
        return subprocess.CompletedProcess(command, process.returncode, out, err)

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
        return self.exactly(*args, env=env).strip()

    def exactly(self, *args: str, env: dict[str, str] | None = None) -> str:
        """The same with every character git wrote, those at the end too."""
        return self._run(args, self.common, {**(env or {}), "GIT_DIR": str(self.common)})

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
        return self.tree_of(one) == self.tree_of(other)

    def tree_of(self, commit: str) -> str:
        """The id of all the files of a commit."""
        return self.git("rev-parse", f"{commit}^{{tree}}")

    def parents(self, commit: str) -> list[str]:
        return self.git("rev-list", "--parents", "--max-count=1", commit).split()[1:]

    def merge_base(self, one: str, other: str) -> str | None:
        try:
            return self.git("merge-base", one, other)
        except GitError:
            return None

    def count(self, commit: str, without: str) -> int:
        """How many commits the history of `commit` has that `without` lacks."""
        return int(self.git("rev-list", "--count", commit, f"^{without}"))

    def on_the_way(self, since: str, commit: str, most: int) -> list[str]:
        """The commits a branch went through from `since` to `commit`, the last ones, without those it merged."""
        return self.git("rev-list", "--first-parent", f"--max-count={most}", commit, f"^{since}").split()

    # ---------------- merging, without a checkout ----------------

    def merge(self, ours: str, theirs: str, message: str, who: dict[str, str]) -> str:
        """The commit that merges `theirs` into `ours`, on no branch yet; ConflictError when they do not go together.
        No file is written outside git's own store: no hook, filter or program of the repository runs."""
        tree = self._merged(ours, theirs)
        return self.git("commit-tree", tree, "-p", ours, "-p", theirs, "-m", message, env=who)

    def same_when_merged(self, ours: str, theirs: str) -> bool:
        """Whether merging `theirs` changes no file of `ours`; ConflictError as `merge`."""
        return self._merged(ours, theirs) == self.tree_of(ours)

    def join(self, ours: str, theirs: str, message: str, who: dict[str, str]) -> str:
        """A commit with the history of both and the files of `ours`, kept by a ref of the runner's own."""
        made = self.git("commit-tree", self.tree_of(ours), "-p", ours, "-p", theirs, "-m", message, env=who)
        self.git("update-ref", JOINED, made)
        return made

    def _merged(self, ours: str, theirs: str) -> str:
        args = ("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs)
        done = self._done(args, self.common, {"GIT_DIR": str(self.common)})
        tree, *files = [entry for entry in done.stdout.split("\0") if entry] or [""]
        if done.returncode == 1 and tree:
            raise ConflictError(sorted(set(files)))
        if done.returncode != 0:
            raise GitError(f"git merge-tree: {(done.stderr.strip() or f'exit {done.returncode}').splitlines()[-1]}")
        return tree.strip()

    def move_branch(self, name: str, commit: str, before: str) -> None:
        """Only from `before`: GitError when somebody else moved it meanwhile."""
        self.git("update-ref", "--no-deref", f"refs/heads/{name}", commit, before)

    def make_branch(self, name: str, commit: str) -> None:
        self.git("update-ref", "--no-deref", f"refs/heads/{name}", commit, "")  # "": GitError when it is there

    def branches(self, pattern: str) -> dict[str, str]:
        found = self.git("for-each-ref", "--format=%(refname:short) %(objectname)", f"refs/heads/{pattern}")
        return dict(line.rsplit(" ", 1) for line in found.splitlines())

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
        return self.exactly("cat-file", "blob", blob).encode(errors="surrogateescape").decode(errors="replace")

    def ever_had(self, commit: str, path: str, blob: str) -> bool:
        """Whether a commit in the history of `commit` had this content at `path`."""
        log = self.git("log", "--format=", "--raw", "--no-abbrev", "--no-renames", "-m", commit, "--", path)
        return any(blob in line.split()[2:4] for line in log.splitlines() if line.startswith(":"))

    # ---------------- the whole store ----------------

    def fsck(self) -> list[str]:
        """What git says of the whole store: every object read, against its id."""
        args = ("fsck", "--full", "--no-reflogs", "--no-dangling", "--no-progress")
        done = self._done(args, self.common, {"GIT_DIR": str(self.common)}, limited=False)
        return (done.stderr + done.stdout).splitlines()

    def told(self, *args: str, believes: str = "") -> str | None:
        """What a command says, None when it fails; when it `believes` an index of the store, as the owner's git does,
        by the setting of that name."""
        settings = ("-c", f"{believes}=true") if believes else ()
        done = self._done((*settings, *args), self.common, {"GIT_DIR": str(self.common)}, limited=False)
        return done.stdout if done.returncode == 0 else None
