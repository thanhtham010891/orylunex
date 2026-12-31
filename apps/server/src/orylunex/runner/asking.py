"""What Orylunex says is ready: when it is asked, its last answer, and what the owner is told of it."""

import threading
from collections.abc import Callable
from queue import Queue

from orylunex.runner.choose import View, members
from orylunex.runner.orbitfile import MODELS, Team, not_named
from orylunex.runner.owner import Owner
from orylunex.runner.server import Client, NotFoundError, RefusedError, UnavailableError
from orylunex.runner.state import State
from orylunex.runner.streams import follow

ASK_EVERY, ASK_EVERY_WITH_STREAM = 30, 300
LONGEST_WAIT = 60


class Asking:
    def __init__(self, team: Team, state: State, owner: Owner, client: Client, steady: Callable[[], float]):
        self._team, self._state, self._owner, self._client, self.steady = team, state, owner, client, steady
        self.view: View | None = None  # the last answer of Orylunex
        self.refused = self.code = ""  # why the team cannot go on, in words and for the web app
        self.due = True
        self.silent = False  # Orylunex did not answer the last time
        self.last = False  # the team stops: once without an answer, nothing more is asked
        self.stream = False  # whether it is open
        self.not_before = 0.0  # Orylunex does not answer until then
        self._asked, self._wait = 0.0, 0

    def is_due(self) -> bool:
        """When something changed, or after a while."""
        every = ASK_EVERY_WITH_STREAM if self.stream else ASK_EVERY
        return not self.closed() and (self.due or self.steady() - self._asked >= every)

    def closed(self) -> bool:
        """Orylunex does not answer now."""
        return self.steady() < self.not_before

    def now(self) -> View | None:
        if self.last and self.closed():
            return None
        self._asked = self.steady()
        try:
            found = self._client.ready(self._team.project)
        except UnavailableError as exc:
            self.no_answer(exc)
            return None
        except RefusedError:
            self.view = None
            self.refused, self.code = "Orylunex refuses the token of the lead: write a new orbit file", "token"
            return None
        except NotFoundError:
            found = {}
        self.due, self._wait, self.silent = False, 0, False
        self._owner.over("server")
        if "pm" not in found or "team" not in found:
            self.view = None
            words = f"the lead of the orbit file is not the PM of {self._team.project} any more: give it that role"
            if self._team.workspace is not None:  # nobody looks at a terminal
                self.refused, self.code = f"{self._team.project} has no PM any more, or another one", "pm"
                return None
            self._owner.once(words, "role")
            return None
        self._owner.over("role")
        self.refused = not_named(self._team, found.get("private_folders"))
        if self.refused:
            self.view, self.code = None, "folders"
            return None
        self.view = found
        self._note_team(found)
        return found

    def _note_team(self, view: View) -> None:
        for member in members(view, self._team).values():
            self._state.names[member.id] = [member.name, member.actor]
            wrong = f"{member.name} has the model {member.model or 'none'}, unknown here: it gets no session"
            self._owner.stands(wrong if member.model not in MODELS else "", f"model:{member.id}")
        spent = "the team made all its changes of the day (--max-changes of orylunex mcp): it waits"
        self._owner.stands(spent if view["changes_left"] <= 0 else "", "changes")

    def no_answer(self, exc: UnavailableError) -> None:
        """Nothing is asked for a while, twice as long each time."""
        self._wait = min(max(1, self._wait * 2), LONGEST_WAIT)
        self.silent = True
        self.not_before = self.steady() + (3600 if self.last else self._wait)
        self._owner.once(f"{exc}: asked again until it does", "server")

    def listen(self, events: Queue[tuple[str, str]]) -> None:
        """A thread follows the stream, and rings the queue."""
        what = (self._client, self._team.project, self._cursor, events, LONGEST_WAIT)
        threading.Thread(target=follow, args=what, daemon=True).start()

    def _cursor(self) -> str:
        return str(self.view["cursor"]) if self.view else ""
