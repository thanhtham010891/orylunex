"""`orylunex orbit`: checks what the team needs, then runs it until Ctrl-C."""

import argparse
import signal
import sys
import time
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder
from orylunex.runner import start
from orylunex.runner.commits import GitError
from orylunex.runner.ending import TeamEndsError
from orylunex.runner.git import Repo
from orylunex.runner.guard import StuckError
from orylunex.runner.inherited import look_once
from orylunex.runner.loop import Runner
from orylunex.runner.orbitfile import Team, load
from orylunex.runner.owner import HELP, Owner, in_lines, listen, plain
from orylunex.runner.probe import ClaudeAwayError
from orylunex.runner.processes import this_one
from orylunex.runner.state import LOCK, Lock, OldStateError, Store, decode, folder_of, held, lock_of
from orylunex.runner.status import status_lines
from orylunex.runner.supported import refuse_unsupported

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
    try:
        claude, version = start.programs(team)
    except TeamEndsError as exc:
        raise InvalidError(str(exc)) from None
    repo = Repo(team.repository)
    refuse_unsupported(repo, team.base_branch, sandbox=team.sandbox)
    lock = Lock(repo.common / "orylunex-team.lock")
    if not lock.take():
        raise InvalidError(f"Another team already works on {team.repository}")
    try:
        return _work(team, repo, claude, version)
    except TeamEndsError as exc:
        raise InvalidError(str(exc)) from None
    finally:
        lock.free()


def _work(team: Team, repo: Repo, claude: str, version: str) -> int:
    store = Store(folder_of(team))
    with held(store.folder / LOCK, this_one()) as alone:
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
    if state.copy:
        raise InvalidError(f"{team.project} is worked on from the web now: start and stop orbit in the project")
    if unreadable:
        owner.say(f"the state could not be read: it is kept as {store.folder}/state.unreadable.json, and begins anew")
    base = repo.commit_of(team.base_branch)
    if base is None:
        raise InvalidError(f"{team.base_branch} is not a branch of {team.repository}")
    if not state.base or repo.commit_of(state.base) is None:
        state.base, state.seen = base, ""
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
    view = start.check_project(runner.client, team)
    state.repository, state.server = str(team.repository), team.server  # not before it answered: it may be a mistake
    store.save(state)
    start.introduce(team, view, repo, owner)
    owner.say(f"Ctrl-C stops the team. {HELP}")
    try:
        start.hold_sandbox(team, runner, claude, version)
    except ClaudeAwayError as exc:
        raise InvalidError(str(exc)) from None
    store.save(state)
    runner.sandbox_holds = start.Watch(team, runner, claude).holds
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
