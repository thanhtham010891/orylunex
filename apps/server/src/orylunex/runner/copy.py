"""Orbit's own copy of the user's repository, for a team that is started on the web: a bare one in a folder of its own.
The user's folder is only read, and nothing of their git is used. A copy shares no file with it."""

import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from shlex import quote
from typing import IO

from orylunex.core.files import private_folder
from orylunex.runner.commits import OWN, PREFIX, SAFE, Commits, GitError, git_environment
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.interrupts import whole
from orylunex.runner.owner import Owner
from orylunex.runner.processes import signal_group

INCOMING = f"refs/{PREFIX}/incoming"
NOBODYS = f"refs/heads/{PREFIX}/none"
"""What `HEAD` of the copy names, and is never there: else the base branch would count as checked out."""
HOLDS_THE_CODE = "orylunex.holdsTheCode"
"""A setting of a repository that orbit made (made.py): what is in it is in no other."""
FETCH_SECONDS = 1800
LOOK_SECONDS = 20
_ALONE = {"GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "1"}
"""For the git that reads the user's folder too, which takes no setting from the command line."""

REASONS = {
    "folder": "the folder of the repository is not there: {folder}",
    "repository": "{folder} is not the top folder of a git repository",
    "permission": "{folder} cannot be read: this user has no permission, or macOS did not allow it",
    "owner": "{folder} belongs to another user of this machine: git does not read it",
    "branch": "the repository has no branch {branch}",
    "empty": "the repository has no commit yet, and the team starts from one. Commit what is in it, or make an empty"
    ' first commit: git -C "{folder}" commit --allow-empty -m "First commit"',
    "disk": "the disk is full",
    "slow": "reading the repository took too long",
    "git": "git could not read the repository: {folder}",
}
_SAID = (
    ("couldn't find remote ref", "branch"),
    ("dubious ownership", "owner"),
    ("permission denied", "permission"),
    ("operation not permitted", "permission"),
    ("no space left", "disk"),
    ("disk quota exceeded", "disk"),
    ("does not appear to be a git repository", "repository"),
    ("not a git repository", "repository"),
)


class CopyError(TeamEndsError):
    """The user's repository could not be read: `reason` is one of `REASONS`."""

    def __init__(self, reason: str, folder: Path, branch: str):
        why = REASONS[reason].format(folder=folder, branch=branch)
        super().__init__(why, "base" if reason in ("branch", "empty") else "copy", reason=reason)
        self.reason = reason


def _temporary() -> IO[bytes]:
    number, name = tempfile.mkstemp()
    os.unlink(name)
    return os.fdopen(number, "w+b")


class Store(Commits):
    """The bare repository of a copy: what git is run in, also before it is known to be whole."""

    def __init__(self, at: Path, program: str):
        self.path = self.common = at
        self.program, self.own = program, OWN

    def begin(self, object_format: str) -> None:
        options = ("--quiet", "--bare", "--template=", f"--object-format={object_format}")
        self._run(("-c", "init.defaultRefFormat=files", "init", *options, str(self.path)), self.path.parent, {})
        self.git("config", "gc.auto", "0")  # the worktrees read its objects
        self.git("symbolic-ref", "HEAD", NOBODYS)


class Fetch:
    """One fetch of the base branch, in a process of its own: the runner goes on meanwhile, and asks whether it is
    `over`."""

    def __init__(self, copy: "Copy", store: Store, *, seconds: float = FETCH_SECONDS):
        self._copy, self._store = copy, store
        self._until = time.monotonic() + seconds
        self._said: IO[bytes] = _temporary()  # closed with the fetch
        options = ("--quiet", "--no-write-fetch-head", "--no-tags", "--no-recurse-submodules", "--update-shallow")
        allowed = ("-c", "protocol.file.allow=always", "-c", "maintenance.auto=false")
        named = f"+refs/heads/{copy.branch}:{INCOMING}"
        try:
            with whole():
                self._process = subprocess.Popen(
                    [copy.program, *SAFE, *allowed, "fetch", *options, str(copy.folder), named],
                    cwd=store.common,
                    env=git_environment() | dict(OWN) | _ALONE | {"GIT_DIR": str(store.common)},
                    stdin=subprocess.DEVNULL,
                    stdout=self._said,
                    stderr=self._said,
                    start_new_session=True,
                )
        except KeyboardInterrupt:
            self.cancel()
            raise

    def over(self) -> bool:
        """Whether it came to its end; one that takes too long is ended."""
        if self._process.poll() is None and time.monotonic() > self._until:
            self.cancel()
            raise self._copy.error("slow")
        return self._process.poll() is not None

    def ask_to_end(self) -> None:
        if self._process.poll() is None:
            signal_group(self._process.pid, signal.SIGTERM)

    def cancel(self) -> None:
        """Git takes its locks away when it is asked to end; killed at once, it leaves them."""
        for number in (signal.SIGTERM, signal.SIGKILL):
            if self._process.poll() is None:
                signal_group(self._process.pid, number)
                with suppress(subprocess.TimeoutExpired):
                    self._process.wait(5)
        signal_group(self._process.pid, signal.SIGKILL)  # what git started
        self._said.close()

    def take(self) -> str:
        """The commit that came, now that of the base branch. What came before a failure counts for nothing."""
        self._said.seek(0)
        said = self._said.read().decode(errors="replace")
        self._said.close()
        if self._process.returncode != 0:
            raise self._copy.failed(said)
        came = self._store.git("rev-parse", "--verify", f"{INCOMING}^{{commit}}")
        if came != self._store.commit_of(self._copy.branch):
            self._copy.refuse_filters(self._store, came)
        self._copy.only_what_came(self._store, came)
        for other in self._store.branches(""):  # of another configuration: `release` leaves no room for `release/1`
            if other != self._copy.branch and not other.startswith(f"{PREFIX}/"):
                self._store.git("update-ref", "-d", f"refs/heads/{other}")
        self._store.git("update-ref", "--no-deref", f"refs/heads/{self._copy.branch}", came)
        return came


class Copy:
    def __init__(self, folder: Path, branch: str, workspace: Path, program: str = "git"):
        """`folder`: the user's repository. `workspace`: orbit's folder for the project."""
        self.folder, self.branch, self.program = folder, branch, program
        self.workspace, self.path = workspace, workspace / "repository"

    def error(self, reason: str) -> CopyError:
        return CopyError(reason, self.folder, self.branch)

    def only_what_came(self, store: Commits, came: str) -> None:
        """Before the copy follows a repository that was named: of one that orbit made, the code is nowhere else."""
        if not self.holds_the_code():
            return
        others = {b: c for b, c in store.branches("").items() if not b.startswith(f"{PREFIX}/")}
        lost = [b for b, c in sorted(others.items()) if not store.has(c, came)]
        if lost:
            raise TeamEndsError(
                f"the repository that orbit made has code that {self.folder} lacks, on {', '.join(lost)}. Merge it into"
                f" {self.branch} there first: git -C {quote(str(self.folder))} fetch {quote(str(self.path))}"
                f" {' '.join(map(quote, lost))}",
                "behind",
            )
        store.git("config", "--unset", HOLDS_THE_CODE)

    def holds_the_code(self) -> bool:
        """Whether orbit made it: what is in it is in no other repository. Also when that cannot be read."""
        if not self.path.is_dir():
            return False
        asked = ("config", "--file", str(self.path / "config"), "--get", HOLDS_THE_CODE)
        done = Store(self.path, self.program)._done(asked, self.workspace, {})
        return done.returncode != 1 and (done.returncode != 0 or done.stdout.strip() == "true")

    def failed(self, said: str) -> CopyError:
        """From what git said. Without a commit there is no branch at all, whatever it is called."""
        reason = next((reason for words, reason in _SAID if words in said.lower()), "git")
        if reason == "branch":
            with suppress(CopyError):
                reason = reason if self._read("rev-list", "--all", "--max-count=1") else "empty"
        return self.error(reason)

    def is_there(self) -> bool:
        return (self.path / "HEAD").is_file()

    def clean(self) -> None:
        """What a runner that was killed left. Only with the locks of the project held, before anything works there."""
        shutil.rmtree(self._new, ignore_errors=True)
        if not self.is_there():
            return
        locks = [self.path / f"{name}.lock" for name in ("packed-refs", "shallow", "config", "HEAD")]
        for lock in (*locks, *(self.path / "refs").rglob("*.lock")):
            lock.unlink(missing_ok=True)
        for left in (self.path / "objects" / "pack").glob("tmp_*"):
            left.unlink(missing_ok=True)
        for pattern in ("*.new", "*.store"):  # worktrees that were not whole yet (git.py)
            for half in (self.workspace / "worktrees").glob(pattern):
                shutil.rmtree(half, ignore_errors=True)

    @property
    def _new(self) -> Path:
        return self.workspace / "repository.new"

    def make(self, wait: Callable[[Fetch], None]) -> None:
        """The first copy, there only once it is whole. `wait` returns when the fetch is over."""
        private_folder(self.workspace)
        self._look()
        new = self._new
        shutil.rmtree(new, ignore_errors=True)
        store = Store(new, self.program)
        kind = self._read("rev-parse", "--show-object-format")
        try:
            store.begin(kind)
            self._wait(Fetch(self, store), wait)
            new.rename(self.path)
        except OSError as exc:
            raise self.error("disk" if exc.errno == 28 else "git") from None
        except GitError as exc:
            raise self.failed(str(exc)) from None
        finally:
            shutil.rmtree(new, ignore_errors=True)

    def _wait(self, fetch: Fetch, wait: Callable[[Fetch], None]) -> None:
        try:
            wait(fetch)
        except BaseException:
            fetch.cancel()
            raise
        fetch.take()

    def fetch(self) -> Fetch:
        """Begins to bring what is new on the base branch."""
        self._look()
        return Fetch(self, Store(self.path, self.program))

    def _look(self) -> None:
        """What git would say in other words, or not at all: it takes `shop` for `shop.git`."""
        try:
            if not self.folder.is_dir():
                raise self.error("folder")
            next(self.folder.iterdir(), None)
            if (self.folder / ".git").is_dir():
                next((self.folder / ".git").iterdir(), None)
            elif not (self.folder / ".git").exists() and not (self.folder / "HEAD").is_file():
                raise self.error("repository")
        except PermissionError:
            raise self.error("permission") from None
        except OSError:
            raise self.error("folder") from None

    def _read(self, *args: str) -> str:
        """Of the user's repository."""
        try:
            done = subprocess.run(
                [self.program, *SAFE, *args],
                cwd=self.folder,
                env=git_environment() | dict(OWN) | _ALONE,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
                timeout=LOOK_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise self.error("slow") from None
        except OSError:
            raise self.error("permission") from None
        if done.returncode != 0:
            raise self.failed(done.stderr)
        return done.stdout.strip()

    @staticmethod
    def refuse_filters(store: Commits, commit: str) -> None:
        """The files would come out as what the filter made of them: of Git LFS, a few lines in place of each."""
        for path, blob in store.files(commit).items():
            if path.rsplit("/", 1)[-1] != ".gitattributes":
                continue
            text = store.git("cat-file", "blob", blob)
            lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
            names = {name for line in lines for name in re.findall(r"(?:^|\s)filter=(\S+)", line)}
            if names:
                what = "Git LFS" if "lfs" in names else f"the filter {min(names)!a} of git"
                raise TeamEndsError(
                    f"the repository keeps files through {what} ({path!a}): orbit does not work with such a repository",
                    "unsupported",
                )


FETCH_EVERY = 300


class Follower:
    """Brings what is new on the base branch into the copy while the team works. A repository that cannot be read for
    now, such as one on a disk that is not connected, stops nothing."""

    def __init__(self, copy: Copy, owner: Owner, steady: Callable[[], float] = time.monotonic):
        self.due = False
        self.news = True  # whether it was read since somebody last looked at what came
        self.unread: dict[str, object] = {}  # since when it cannot be read, and why; empty when it can
        self.read_at = int(time.time())  # when the base branch was last read
        self._copy, self._owner, self._steady = copy, owner, steady
        self._last = steady()
        self._fetch: Fetch | None = None

    def look(self) -> None:
        """TeamEndsError when the branch is gone, or brings what orbit does not work with."""
        try:
            if self._fetch is None:
                if self.due or self._steady() - self._last >= FETCH_EVERY:
                    self.due, self._last = False, self._steady()
                    self._fetch = self._copy.fetch()
            elif self._fetch.over():
                fetch, self._fetch = self._fetch, None
                fetch.take()
                self.unread, self.read_at, self.news = {}, int(time.time()), True
                self._owner.over("repository")
        except CopyError as exc:
            self._fetch = None
            if exc.kind == "base":
                raise
            self.cannot(exc)
        except (GitError, OSError) as exc:
            self._fetch = None
            self._owner.once(f"the copy of the repository: {exc}", "repository", bad=True)

    @property
    def is_reading(self) -> bool:
        """Whether it is about to know more than it does."""
        return self.due or self._fetch is not None

    def cannot(self, exc: CopyError) -> None:
        self.unread = {"since": self.unread.get("since", int(time.time())), "why": str(exc), "reason": exc.reason}
        self._owner.once(f"{exc}. The team goes on with what it has of it", "repository", bad=True)

    def ask_to_end(self) -> None:
        if self._fetch is not None:
            self._fetch.ask_to_end()

    def cancel(self) -> None:
        if self._fetch is not None:
            self._fetch.cancel()
            self._fetch = None
