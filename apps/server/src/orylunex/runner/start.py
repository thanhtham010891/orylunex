"""What a team needs before it works (managed.py)."""

import os
import re
import shlex
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from orylunex.core.machine import on_this_machine
from orylunex.runner import commits
from orylunex.runner.choose import View, members
from orylunex.runner.commits import can_merge
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.loop import Runner
from orylunex.runner.owner import Owner
from orylunex.runner.probe import ClaudeAwayError, opened_by, tried_with, try_sandbox, version_of
from orylunex.runner.server import Client, NoAnswerError, NotFoundError, RefusedError, UnavailableError
from orylunex.runner.state import State
from orylunex.runner.team import Team, not_named

OLDEST = (2, 1, 314)
"""The first Claude Code with every setting a session is held by."""
LOOK_AGAIN = 300
SOON = 60
"""Seconds until the sandbox is looked at again: when it held, and when that could not be told."""
COMES_UP = 8
"""Seconds the MCP server may take: the service starts it and orbit at the same time, as after a restart."""


def programs(team: Team) -> tuple[str, str]:
    """Claude Code, and its version. Git merges for the team, so it is not too old either."""
    claude = claude_of(team)
    try:
        version = version_of(claude)
        merges = can_merge(team.programs.git or "git")
    except OSError as exc:
        raise TeamEndsError(f"{exc.filename} cannot be run: {exc.strerror}", "programs") from None
    if (found := re.match(r"(\d+)\.(\d+)\.(\d+)", version)) and tuple(map(int, found.groups())) < OLDEST:
        raise TeamEndsError(f"Claude Code {version} is too old: {'.'.join(map(str, OLDEST))} or later", "programs")
    if not merges:
        oldest = ".".join(map(str, commits.OLDEST))
        raise TeamEndsError(f"git {oldest} or later is needed: the team merges with it", "programs")
    return claude, version


def claude_of(team: Team) -> str:
    claude = team.programs.claude or shutil.which("claude")
    if claude is None:
        raise TeamEndsError("claude is needed: install Claude Code, then log in with your subscription", "programs")
    return claude


def _first_answer(client: Client, team: Team, look: Callable[[], None]) -> View:
    end = time.monotonic() + COMES_UP
    while True:
        look()
        try:
            return client.ready(team.project)
        except NoAnswerError:
            if time.monotonic() > end:
                raise
            time.sleep(0.3)


def check_project(client: Client, team: Team, look: Callable[[], None] = lambda: None) -> View:
    """The project is there, and the lead is its PM. `look`: called while it is waited for."""
    try:
        answer = _first_answer(client, team, look)
    except RefusedError:
        raise TeamEndsError("Orylunex refuses the token of the PM agent: start again", "token") from None
    except NotFoundError:
        raise TeamEndsError(f"The PM agent has no project {team.project} any more: is it still its PM?", "pm") from None
    except NoAnswerError:
        raise TeamEndsError(_no_answer(team.server), "server") from None
    except UnavailableError as exc:
        raise TeamEndsError(f"{team.server}: {exc}. The log of the MCP server there may say why", "server") from None
    if "pm" not in answer or "team" not in answer:
        raise TeamEndsError(
            f"{team.project} has no PM any more, or another one: look in the settings of the project", "pm"
        )
    if wrong := not_named(team, answer.get("private_folders")):
        raise TeamEndsError(wrong, "folders")
    return answer


def _no_answer(server: str) -> str:
    said = f"The MCP server does not answer at {server}."
    if not on_this_machine(server):
        return f"{said} Check the address, and look on that machine with: orylunex service status"
    return (
        f"{said} To run it in the background: orylunex service install --mcp\nIf it is there already, look with:"
        " orylunex service status"
    )


def introduce(team: Team, view: View, owner: Owner) -> None:
    there = members(view, team).values()
    owner.say(f"the team of {team.project}: {', '.join(f'{m.name} ({m.model})' for m in there)}")
    if len(there) == 1:
        owner.say("nobody else is in it yet: the PM forms it")
    _name_closed_tools(team, owner)


def _name_closed_tools(team: Team, owner: Owner) -> None:
    """Tools in the home folder, which the sandbox closes unless `allow_read` opens their folder."""
    names = ["git", "node", *shlex.split(team.check)[:1]]
    home, opened = Path.home().resolve(), [Path(p).resolve() for p in team.allow_read]
    if not team.sandbox:
        return
    for name in dict.fromkeys(names):
        found = shutil.which(name, path=os.environ.get("PATH"))
        if found is None:
            continue
        real = Path(found).resolve()
        if real.is_relative_to(home) and not any(real.is_relative_to(p) for p in opened):
            owner.say(f"{name} is in {real.parent}, closed to the sessions: add its folder to allow_read", bad=True)


def has_to_try(team: Team, state: State, version: str) -> bool:
    return team.sandbox and state.probe != tried_with(team, version)


def hold_sandbox(team: Team, runner: Runner, claude: str, version: str) -> None:
    """Tries the sandbox when something it depends on changed since the last time. ClaudeAwayError: not now."""
    state, owner = runner.state, runner.owner
    if not team.sandbox:
        owner.say("sandbox = false: what the sessions run can read and change all that you can on this machine")
        return
    if not has_to_try(team, state, version):
        return
    owner.say("trying the sandbox of Claude Code, with one short session")
    if wrong := try_sandbox(team, runner.runs, claude):
        raise TeamEndsError(wrong, "sandbox")
    state.probe = tried_with(team, version)
    owner.say("the sandbox holds")
    for opened in opened_by(team):
        owner.say(f"your own settings of Claude Code open more to the team's sessions: {opened}")
    if shutil.which("curl") is None:
        owner.say("there is no curl: whether the sandbox closes the ports and sockets of this machine was not tried")


class Watch:
    """The sandbox, once the team works: Claude Code brings itself up to date, and its settings can change. Nothing
    starts then until it was tried again."""

    def __init__(self, team: Team, runner: Runner, claude: str, steady: Callable[[], float] = time.monotonic):
        self._team, self._runner, self._claude, self._steady = team, runner, claude, steady
        self._next, self._held = steady() + LOOK_AGAIN, True

    def holds(self) -> bool:
        """TeamEndsError when it does not any more."""
        if self._steady() < self._next:
            return self._held
        self._held = False
        try:
            version = version_of(self._claude)
            if has_to_try(self._team, self._runner.state, version):
                hold_sandbox(self._team, self._runner, self._claude, version)
            self._held = True
        except (ClaudeAwayError, OSError) as exc:  # such as while it is being replaced
            self._runner.owner.once(f"the sandbox has to be tried again: {exc}", "sandbox", bad=True)
        else:
            self._runner.owner.over("sandbox")
        finally:
            self._next = self._steady() + (LOOK_AGAIN if self._held else SOON)
        return self._held
