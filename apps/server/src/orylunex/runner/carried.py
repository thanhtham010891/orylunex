"""The state of a team that worked in a terminal, taken along once its project is started from the web. The old folder
stays as it is, with the orbit file in it; only its state is marked, so that no terminal goes on with it."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace

from orylunex.core.files import private_folder
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.orbitfile import Team
from orylunex.runner.state import LOCK, OldStateError, State, Store, decode, folder_of, held


class Carried:
    def __init__(self, team: Team, store: Store):
        self._team, self._store = team, store
        self._folder = folder_of(replace(team, workspace=None))
        self._file = self._folder / "state.json"

    @contextmanager
    def alone(self) -> Iterator[None]:
        """No terminal works with the old state meanwhile."""
        private_folder(self._folder)
        with held(self._folder / LOCK) as alone:
            if not alone:
                raise TeamEndsError(f"a terminal works with {self._folder}", "locked")
            yield

    def load(self) -> tuple[State, bool]:
        """The state of the team, the one of the terminal when it has none yet; and whether its own could not be read.
        TeamEndsError rather than passing over a team of a terminal, whose work nobody would know of."""
        old = self._old()
        if not self._store.file.exists():
            return (old, False) if old else (State(), False)
        state, unreadable = self._store.load(keeps_no=True)
        if old and set(old.tips) - set(state.tips):
            raise TeamEndsError(
                f"a team worked for this project in a terminal too, and its branches are in {self._team.repository}."
                f" Merge what you want to keep, move {self._file} away, then start again",
                "state",
            )
        return state, unreadable

    def _old(self) -> State | None:
        """None when there is none, or it was marked."""
        try:
            state = decode(self._file.read_text(), self._folder)
        except FileNotFoundError:
            return None
        except OldStateError:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            raise TeamEndsError(
                f"{self._file}, of the team that worked in a terminal, cannot be read. Move it away to begin anew,"
                " then start again",
                "state",
            ) from None
        return None if state.copy else state

    def mark(self, copy_id: str, say: Callable[[str], None]) -> None:
        """The team works in its copy from now on: `orylunex orbit` reads this, and says so. Also where no team worked
        yet: one would begin beside this one."""
        try:
            state = self._old()
            if state is None and self._file.exists():
                return
            state = state or State(repository=str(self._team.repository), server=self._team.server)
            state.copy = copy_id
            Store(self._folder).save(state)
        except OSError as exc:
            say(f"{self._file} could not be marked as no longer used: {exc}")
