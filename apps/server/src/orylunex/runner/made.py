"""The repository of a project that had none: orbit makes it in its own folder, where the team works too. It is the code
itself, not a copy of anything, so nothing is fetched into it. People clone it, and may push to it."""

import shutil
import time
from collections.abc import Callable
from pathlib import Path

from orylunex.core.files import private_folder
from orylunex.runner.commits import GitError
from orylunex.runner.copy import FETCH_EVERY, HOLDS_THE_CODE, Copy, Fetch, Follower, Store
from orylunex.runner.owner import Owner


class Made(Copy):
    def __init__(self, branch: str, workspace: Path, identity: dict[str, str], program: str = "git"):
        super().__init__(workspace / "repository", branch, workspace, program)
        self._identity = identity
        self._looked_at = ""

    def make(self, wait: Callable[[Fetch], None]) -> None:
        """Empty, with a first commit to begin from; there only once it is whole."""
        private_folder(self.workspace)
        shutil.rmtree(self._new, ignore_errors=True)
        store = Store(self._new, self.program)
        try:
            store.begin("sha1")
            first = store.git("commit-tree", store.git("mktree"), "-m", "Begin the repository", env=self._identity)
            store.make_branch(self.branch, first)
            store.git("config", HOLDS_THE_CODE, "true")
            self._new.rename(self.path)
        except OSError as exc:
            raise self.error("disk" if exc.errno == 28 else "git") from None
        except GitError as exc:
            raise self.failed(str(exc)) from None
        finally:
            shutil.rmtree(self._new, ignore_errors=True)

    def go_on(self) -> None:
        """With what is there, also when it was the copy of a repository that is no longer named."""
        store = Store(self.path, self.program)
        store.git("config", HOLDS_THE_CODE, "true")
        self.look_at_files(store)

    def look_at_files(self, store: Store | None = None) -> None:
        """TeamEndsError for files that orbit does not work with, as people may push them."""
        store = store or Store(self.path, self.program)
        tip = store.commit_of(self.branch)
        if tip is not None and tip != self._looked_at:
            self.refuse_filters(store, tip)
            self._looked_at = tip


class Standing(Follower):
    """Of a repository that orbit made: what people pushed to it is there at once, and only looked at now and then."""

    def __init__(self, made: Made, owner: Owner, steady: Callable[[], float] = time.monotonic):
        super().__init__(made, owner, steady)
        self._made = made

    def look(self) -> None:
        if self.due or self._steady() - self._last >= FETCH_EVERY:
            self.due, self._last = False, self._steady()
            self._made.look_at_files()
            self.read_at, self.news = int(time.time()), True
