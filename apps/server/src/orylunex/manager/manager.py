"""The orbits of all projects: what an admin wants of each is written in the database first, then its keeper does it."""

import logging
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from orylunex.actors.callers import CallerService
from orylunex.actors.service import ActorService
from orylunex.core.acting import acting
from orylunex.core.errors import ConflictError, InvalidError, NotFoundError
from orylunex.core.orbit_config import Configuration
from orylunex.manager import shell
from orylunex.manager.keeper import Begin, Books, Keeper, Times
from orylunex.manager.sharing import MOST, Sharing
from orylunex.manager.watch import Watch
from orylunex.orbit.questions import OrbitQuestionService
from orylunex.orbit.service import OrbitService
from orylunex.orbit.wire import orbit_folder
from orylunex.projects.service import ProjectService
from orylunex.runner import shown

log = logging.getLogger("orylunex.manager")


@dataclass(frozen=True)
class Orylunex:
    """What the manager needs of it. `server`: the address of the MCP server. `folders`: where Orylunex keeps its data
    now, which no session may read."""

    orbit: OrbitService
    questions: OrbitQuestionService
    projects: ProjectService
    actors: ActorService
    callers: CallerService
    server: str
    folders: Callable[[], Sequence[str]]
    socket: Path


class Manager:
    def __init__(self, orylunex: Orylunex, most: int = MOST, times: Times | None = None, home: Path | None = None):
        """`home`: the folder with one for each project, by its number."""
        self._of, self._times = orylunex, times or Times()
        self._home = home or orbit_folder()
        self._watch, self._sharing = Watch(), Sharing(most)
        self._keepers: dict[int, Keeper] = {}
        self._lock = threading.Lock()  # of the keepers: held for a moment only
        self._since: dict[int, datetime | None] = {}  # by project: when what runs was switched on
        self._news = threading.Condition()
        self._changes: dict[int, int] = {}
        self._closing = False

    def go_on(self) -> None:
        """What the database wants, after a start of the manager and before it hears any command. No orbit has a token
        any more: those of a manager that was killed are ending."""
        self._of.callers.end_orbits()
        for each in self._of.orbit.orbits():
            keeper = self._keeper(each.project_id)
            if each.wanted:
                keeper.go_on()
            else:
                keeper.wait_for_old()

    def close(self) -> None:
        """All of them stop together, and stay wanted as they are."""
        with self._lock:
            self._closing = True
            keepers = list(self._keepers.values())
        for keeper in keepers:
            keeper.close()
        end = time.monotonic() + self._times.stop + 15
        for keeper in keepers:
            keeper.closed.wait(max(0.0, end - time.monotonic()))

    # ---------------- commands ----------------

    def answer(self, said: Mapping[str, Any]) -> Any:
        """What a line of the socket asks for. `by`: who pressed, whom the web app knows."""
        try:
            project, by = int(said["project"]), said.get("by")
        except (KeyError, TypeError, ValueError):
            raise InvalidError("Which project?") from None
        command, by = said.get("command"), by if isinstance(by, dict) else None
        if command == "state":
            return self.state(project)
        if command == "answered":
            self._pass_on(project)
            return None
        if command not in ("start", "restart", "stop", "force-stop", "fetch"):
            raise InvalidError("Not a command of this version")
        decided, again = _decided(said.get("decided")), command == "restart"
        starts = again or command == "start"
        # Before anything is held: a disk that hangs must hold up neither another project nor a Stop of this one.
        ready = self._of.orbit.ready(project, self._of.folders(), again=again) if starts else None
        keeper, name = self._keeper(project), str((by or {}).get("name") or "somebody")
        with keeper.commands, acting(by):  # what is wanted is written and told in one order
            if starts:
                self._of.orbit.switch_on(project, ready, again=again)
                if again:
                    keeper.stop(name)
                keeper.start(decided, name)
            elif command == "fetch":
                keeper.fetch(name)
            else:
                force = command == "force-stop"
                self._of.orbit.stop(project, force=force)
                (keeper.force if force else keeper.stop)(name)
        return self.state(project)

    def _pass_on(self, project: int) -> None:
        """The answers its orbit did not take yet, from the database: one that was lost on the way goes with the
        next."""
        with self._lock:
            keeper = self._keepers.get(project)
        if keeper is not None:
            for key, yes in self._of.questions.answers(project).items():
                keeper.tell("answer", key=key, yes=yes)

    def state(self, project: int) -> dict[str, Any]:
        """What the orbit of a project does now: what is wanted of it is in the database. `code`: runner/shown.py."""
        with self._lock:
            keeper = self._keepers.get(project)
        now = {"doing": "off"} if keeper is None else keeper.state()
        code = shown.read(self._home / str(project))
        return now if code is None else now | {"code": code}

    def follow(self, project: int, seconds: float) -> Iterator[Any]:
        """The state, then each other one; None when it stayed the same for so many seconds."""
        last = None
        while True:
            with self._news:
                seen = self._changes.get(project, 0)
            state = self.state(project)
            yield None if state == last else state
            last = state
            end = time.monotonic() + seconds
            with self._news:
                while self._changes.get(project, 0) == seen and (left := end - time.monotonic()) > 0:
                    self._news.wait(left)

    def running(self) -> list[int]:
        """The projects whose orbit is there."""
        with self._lock:
            return [number for number, keeper in self._keepers.items() if keeper.state()["doing"] != "off"]

    # ---------------- of one project ----------------

    def _keeper(self, project: int) -> Keeper:
        with self._lock:
            if project not in self._keepers:
                if self._closing:  # nobody would wait for its end
                    raise ConflictError("The orbit service ends now")
                books = Books(
                    begin=lambda: self._begin(project),
                    copy=lambda: self._of.orbit.copy_of(project) or "",
                    ended=lambda: self._of.callers.end_orbit(project),
                    stopped_by_itself=lambda code, about: self._of.orbit.stopped_by_itself(
                        project, code, about, self._since.get(project)
                    ),
                    environment=_environment,
                    asks=lambda said: self._of.questions.asks(project, said),
                    closed=lambda key, how: self._of.questions.close(project, key, how),
                )
                folder = self._home / str(project)
                self._keepers[project] = Keeper(
                    project, folder, books, self._watch, self._sharing, self._changed, self._times
                )
            return self._keepers[project]

    def _changed(self, project: int) -> None:
        with self._news:
            self._changes[project] = self._changes.get(project, 0) + 1
            self._news.notify_all()

    def _begin(self, project: int) -> Begin | str:
        try:
            wanted, pm = self._of.orbit.orbit(project), self._of.orbit.pm(project)
        except NotFoundError:  # deleted while its orbit stopped
            return ""
        if wanted is None or not wanted.wanted:
            return ""
        self._since[project] = wanted.changed_at
        lead = self._of.actors.get(pm) if pm is not None else None
        if lead is None or lead.public_id is None:
            return "pm"
        fields = {
            "project": self._of.projects.get(project).code,
            "number": project,
            "server": self._of.server,
            "lead": {"id": lead.public_id, "token": self._of.callers.begin_orbit(lead.id, project)},
            "folders": list(self._of.folders()),
            "copy": wanted.copy,
            "answers": self._of.questions.answers(project),
            "asked": self._of.questions.asked(project),
            "socket": str(self._of.socket),
        }
        return Begin(wanted.text, fields)


def _environment(made: Configuration) -> dict[str, str]:
    return shell.environment(made.env)


def _decided(said: Any) -> dict[str, Any]:
    """What an admin said to the reason of the last stop (runner/workspace.py)."""
    said = said if isinstance(said, dict) else {}
    without, folder = said.get("without") or {}, said.get("folder")
    if folder not in (None, "same", "new") or not isinstance(without, dict):
        raise InvalidError("Not a decision of this version")
    if not all(isinstance(v, str) for v in without.values()):
        raise InvalidError("Not a decision of this version")
    return {"folder": folder, "without": without} if folder else {"without": without}
