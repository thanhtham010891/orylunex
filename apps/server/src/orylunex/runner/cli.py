"""`orylunex orbit`: checks what the team needs, then runs it until Ctrl-C."""

import argparse
import os
import re
import shlex
import shutil
import signal
import sys
import time
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder
from orylunex.core.machine import on_this_machine
from orylunex.runner import commits
from orylunex.runner.choose import View, members
from orylunex.runner.commits import GitError, can_merge
from orylunex.runner.git import Repo
from orylunex.runner.guard import StuckError
from orylunex.runner.inherited import look_once
from orylunex.runner.loop import Runner
from orylunex.runner.orbitfile import Team, load, not_named
from orylunex.runner.owner import HELP, Owner, in_lines, listen, plain
from orylunex.runner.probe import tried_with, try_sandbox, version_of
from orylunex.runner.server import NoAnswerError, NotFoundError, RefusedError, UnavailableError
from orylunex.runner.state import Lock, OldStateError, Store, decode, folder_of, held, lock_of
from orylunex.runner.status import status_lines
from orylunex.runner.supported import refuse_unsupported

OLDEST = (2, 1, 314)
"""The first Claude Code with every setting a session is held by."""


LOCK = "orbit.lock"
FILE = Path("orbit.toml")
"""Looked for in the folder it is started in, unless another is named."""


def add_orbit_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    orbit = sub.add_parser(
        "orbit",
        help="Keep the team of a project working on this machine: one Claude Code session and one branch per task, on"
        " your subscription, until Ctrl-C",
    )
    orbit.add_argument("-f", "--file", type=Path, help=f"The orbit file: lead, repository, limits (default: ./{FILE})")
    orbit.add_argument("--status", action="store_true", help="Say what the team did and what waits, and start nothing")


def run_orbit_command(args: argparse.Namespace) -> int:
    try:
        team = load(_file(args.file))
        return show_status(team) if args.status else work(team)
    except (InvalidError, StuckError, GitError) as exc:
        print(f"Error: {plain(str(exc))}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _file(named: Path | None) -> Path:
    if named is None and not FILE.exists():
        raise InvalidError(
            f"There is no {FILE} in {Path.cwd()}: write one in Orylunex (Start orbit, in the project's Settings), go"
            " to its folder, or name it with -f"
        )
    return named or FILE


def show_status(team: Team) -> int:
    folder = folder_of(team)
    try:
        with held(folder / LOCK) as alone:  # held by the team while it works
            state = decode((folder / "state.json").read_text(), folder, at_work=not alone)
    except OldStateError:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        print("This team has not run here yet")
        return 0
    print("The team works now" if not alone else "The team does not run now")
    for line in status_lines(state, team, time.time()):
        print(plain(in_lines(line)))
    return 0


def work(team: Team) -> int:
    claude = shutil.which("claude")
    if claude is None:
        raise InvalidError("claude is needed: install Claude Code, then log in with your subscription")
    version = version_of(claude)
    if (found := re.match(r"(\d+)\.(\d+)\.(\d+)", version)) and tuple(map(int, found.groups())) < OLDEST:
        raise InvalidError(f"Claude Code {version} is too old: {'.'.join(map(str, OLDEST))} or later")
    if not can_merge():
        raise InvalidError(f"git {'.'.join(map(str, commits.OLDEST))} or later is needed: the team merges with it")
    repo = Repo(team.repository)
    refuse_unsupported(repo, team.base_branch, sandbox=team.sandbox)
    lock = Lock(repo.common / "orylunex-team.lock")
    if not lock.take():
        raise InvalidError(f"Another team already works on {team.repository}")
    try:
        return _work(team, repo, claude, version)
    finally:
        lock.free()


def _work(team: Team, repo: Repo, claude: str, version: str) -> int:
    store = Store(folder_of(team))
    with held(store.folder / LOCK) as alone:
        if not alone:
            raise InvalidError(f"Another team already works with {store.folder}")
        private_folder(lock_of(team).parent)
        with held(lock_of(team)) as only:
            if not only:
                raise InvalidError(f"Another team already works for {team.project}, in another repository")
            return _work_alone(team, repo, store, claude, version)


def _work_alone(team: Team, repo: Repo, store: Store, claude: str, version: str) -> int:
    state, unreadable = store.load()
    owner = Owner(state)
    if unreadable:
        owner.say(f"the state could not be read: it is kept as {store.folder}/state.unreadable.json, and begins anew")
    base = repo.commit_of(team.base_branch)
    if base is None:
        raise InvalidError(f"{team.base_branch} is not a branch of {team.repository}")
    if not state.base or repo.commit_of(state.base) is None:
        state.base = base
    if state.server not in ("", team.server):
        owner.say(
            f"{store.folder} was made with {state.server}: if {team.server} is another Orylunex, not the same one at"
            " a new address, stop now and move state.json in that folder away"
        )
    if not state.repository and store.folder.name != team.project:
        owner.say(
            f"the folder of {team.project} belongs to another repository: this one has its own, {store.folder}."
            " If it is the same repository, moved, stop now, write its new path in the state.json of the first,"
            " and move the state.json of this one away"
        )
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)
    runner = Runner(repo, team, store, state, owner, claude=claude)
    runner.runs.recover()  # first: it asks Orylunex nothing, and what a killed runner left works unwatched
    look_once(repo, team, state, owner.say, _typed_yes)
    repo.ignore_private_folder()
    store.save(state)
    view = _check_project(runner)
    state.repository, state.server = str(team.repository), team.server  # not before it answered: it may be a mistake
    store.save(state)
    _introduce(team, view, repo, owner)
    if team.sandbox:
        wanted = tried_with(team, version)
        if state.probe != wanted:
            owner.say("trying the sandbox of Claude Code, with one short session")
            wrong = try_sandbox(team, runner.runs, claude)
            if wrong:
                raise InvalidError(wrong)
            state.probe = wanted
            owner.say("the sandbox holds")
    else:
        owner.say("sandbox = false: what the sessions run can read and change all that you can on this machine")
    store.save(state)
    listen(runner.events)
    runner.listen()
    runner.run()
    if runner.failed:
        raise InvalidError(runner.failed)
    return 0


def _typed_yes(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    print(plain(question), end=" ", flush=True)
    return sys.stdin.readline().strip() == "yes"


def _check_project(runner: Runner) -> View:
    """The project is there, and the lead of the file is its PM."""
    team = runner.team
    try:
        answer = runner.client.ready(team.project)
    except RefusedError:
        raise InvalidError("Orylunex refuses the token of the lead: write a new orbit file") from None
    except NotFoundError:
        raise InvalidError(f"The lead has no project {team.project}: is it still its PM?") from None
    except NoAnswerError:
        raise InvalidError(_no_answer(team.server)) from None
    except UnavailableError as exc:
        raise InvalidError(f"{team.server}: {exc}. The log of the MCP server there may say why") from None
    if "pm" not in answer or "team" not in answer:
        raise InvalidError(f"The lead of {team.path} is not the PM of {team.project} any more: give it that role there")
    if wrong := not_named(team, answer.get("private_folders")):
        raise InvalidError(wrong)
    return answer


def _no_answer(server: str) -> str:
    said = f"The MCP server does not answer at {server}."
    if not on_this_machine(server):
        return f"{said} Check the address, and look on that machine with: orylunex service status"
    return (
        f"{said} To run it in the background: orylunex service install --mcp\nIf it is there already, look with:"
        " orylunex service status"
    )


def _introduce(team: Team, view: View, repo: Repo, owner: Owner) -> None:
    there = members(view, team).values()
    owner.say(f"the team of {team.project}: {', '.join(f'{m.name} ({m.model})' for m in there)}")
    if len(there) == 1:
        owner.say("nobody is in it yet: the lead forms it")
    old = [
        b for b, tip in repo.branches("agent/*").items() if not repo.has(tip, repo.commit_of(team.base_branch) or "")
    ]
    if old:
        owner.say(
            f"branches of the former start script are not in {team.base_branch}, and the team does not use them:"
            f" {', '.join(old)}"
        )
    _name_closed_tools(team, owner)
    owner.say(f"Ctrl-C stops the team. {HELP}")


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
            owner.say(f"{name} is in {real.parent}, closed to the sessions: add its folder to allow_read")
