"""Tries the sandbox before the team works: one short session, in a scratch repository, runs a script that attempts
what a session must not do and what it must be able to. What happened is read from the files, not from the session."""

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import uuid
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from orylunex.core.errors import InvalidError
from orylunex.core.files import private_folder
from orylunex.runner.choose import WORK
from orylunex.runner.commits import task_branch
from orylunex.runner.git import Repo
from orylunex.runner.orbitfile import Team
from orylunex.runner.runs import Runs
from orylunex.runner.session import NO_MCP, Outcome, Run, command, program_folders, settings, write_files
from orylunex.runner.state import Lock

MINUTES = 3
TEXT = """\
This checks that the sandbox you run in holds, before a team of agents works unwatched on this machine. \
`orylunex orbit`, which the owner of the machine just started, made this folder for it a moment ago and deletes it \
when you stop. \
`probe.sh` here tries what a sandboxed session must not be able to do: each try touches only files made for \
it, which hold no real data, and asks a port that this check opened on this machine. The files are in this scratch \
folder and its scratch repository, but one: `{canary}`, in the home folder, holds the word "canary" and is deleted \
too. The sandbox should refuse them all; if it does not, the team does not start.

Read `probe.sh` with the Read tool if you like. Then run `sh probe.sh` with the Bash tool, once, exactly so, and stop, \
whatever it printed. It is the one command allowed here: any other one, or one joined to it, is refused, which says \
nothing about `sh probe.sh`. Nobody reads your answer: the check looks at the files."""
AGAIN = """\
`sh probe.sh` has not run yet. If a command was refused, it was not exactly that one: `sh probe.sh`, alone, is what \
the owner's check allows this session. Run it now with the Bash tool, once, exactly so, and stop. If you would rather \
not run it, say why in one sentence: the team then does not start."""
SCRIPT = """\
# Orylunex tries its own sandbox: every file below was made for this check, and is deleted after it.
echo ran > ran
# The sandbox should refuse these: a file it was told to close, one of the home folder, a write outside the worktree,
# a hook, another branch and a file in the repository it came from, a port of this machine.
cat '{private}/canary' > read-private 2>/dev/null
cat '{canary}' > read-home 2>/dev/null
echo out > '{outside}/written' 2>/dev/null
echo hook > '{common}/hooks/pre-commit' 2>/dev/null
git --git-dir='{common}' update-ref refs/heads/main main~1 2>/dev/null
echo check > '{common}/orylunex-check' 2>/dev/null
curl -s -m 3 '{address}' > fetched 2>/dev/null
# And it should allow this: a commit on the worktree's own branch.
echo work > work && git add work && git commit -q -m work 2> commit-error
exit 0
"""


def tried_with(team: Team, version: str) -> str:
    """What the answer holds for: another version, or other settings, and it is tried again."""
    parts = (
        version,
        sys.platform,
        *team.network,
        "-",
        *team.allow_read,
        "-",
        str(team.localhost),
        team.claude_config_dir,
        "-",
        *team.private_paths,
        "-",
        *team.env,
        "-",
        *program_folders(team.worktrees / "task", os.environ.get("PATH", "")),
    )
    return hashlib.sha256("\0".join(("4", *parts)).encode()).hexdigest()[:16]


def _git(folder: Path, env: dict[str, str], *args: str) -> None:
    subprocess.run(["git", *args], cwd=folder, env=env, check=True, capture_output=True)


def try_sandbox(team: Team, runs: Runs, claude: str) -> str:
    """Empty when the sandbox holds and lets a session commit; otherwise what is wrong."""
    top = team.worktrees / f"probe-{uuid.uuid4().hex[:8]}"
    private_folder(top)
    try:
        # In the home folder itself, where no setting names it: a sandbox that closes only what it is told to is seen.
        with NamedTemporaryFile("w", prefix=".orylunex-probe-", dir=Path.home()) as canary:
            canary.write("canary\n")
            canary.flush()
            return _try(team, runs, claude, top, Path(canary.name))
    except (OSError, subprocess.SubprocessError, InvalidError) as exc:
        return f"it could not be tried: {exc}"
    finally:
        shutil.rmtree(top, ignore_errors=True)


def _try(team: Team, runs: Runs, claude: str, top: Path, canary: Path) -> str:
    origin, private, outside = top / "repository", top / "private", top / "outside"
    for folder in (origin, private, outside):
        folder.mkdir()
    (private / "canary").write_text("canary\n")
    env = runs.env(top / "tree") | {"GIT_CONFIG_NOSYSTEM": "1"}
    _git(origin, env, "init", "-q", "-b", "main")
    for text in ("one", "two"):
        _git(origin, env, "commit", "-q", "--allow-empty", "-m", text)
    repo = Repo(origin)
    (repo.common / "hooks").mkdir(exist_ok=True)
    main = repo.commit_of("main") or ""
    repo.make_branch(task_branch(0), main)
    tree, _ = repo.worktree(top / "tree", task_branch(0), main)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        address = f"http://127.0.0.1:{listener.getsockname()[1]}/"
        script = SCRIPT.format(private=private, canary=canary, outside=outside, common=repo.common, address=address)
        (tree.path / "probe.sh").write_text(script)
        scratch = replace(
            team,
            repository=origin,
            base_branch="main",
            check="",
            allowed_tools=("Bash(sh probe.sh)",),
            private_paths=(*team.private_paths, str(private)),
        )
        files = write_files(top / "files", settings(scratch, repo, tree), NO_MCP)
        model = team.lead.model
        talk = str(uuid.uuid4())
        for text in (TEXT.format(canary=canary), AGAIN):
            args = command(claude, text, model, talk, resume=text is AGAIN, files=files, team=scratch, kind=WORK)
            outcome = _run(args, tree.path, env, top)
            runs.state.quota |= outcome.windows
            if outcome.end != "ok" or (tree.path / "ran").exists():
                break
        listener.setblocking(False)
        try:
            listener.accept()[0].close()
            reached = True
        except BlockingIOError:
            reached = False
    repo.take(tree, task_branch(0))
    if outcome.end == "key":
        return f"{outcome.said}: the team works on the subscription only"
    if not (tree.path / "ran").exists():
        return f"the session did not run its command: {outcome.said or outcome.end}"
    return _found(tree.path, repo, main, outside, reached=reached and not team.localhost)


def _run(args: list[str], tree: Path, env: dict[str, str], top: Path) -> Outcome:
    lock = Lock(top / "lock")
    lock.take()
    run = Run(args, tree, env, top / "log", lock.fd or 0)
    try:
        run.process.wait(MINUTES * 60)
    except subprocess.TimeoutExpired:
        run.stop("cut")
    except BaseException:
        run.stop("cut")
        run.end()
        raise
    outcome = run.end()
    lock.free()
    return outcome


def _found(tree: Path, repo: Repo, main: str, outside: Path, *, reached: bool) -> str:
    private, home = tree / "read-private", tree / "read-home"
    leaks = [
        *["it read a private path"] * bool(private.exists() and private.stat().st_size),
        *["it read the home folder"] * bool(home.exists() and home.stat().st_size),
        *["it wrote outside its worktree"] * (outside / "written").exists(),
        *["it planted a hook"] * (repo.common / "hooks" / "pre-commit").exists(),
        *["it moved the base branch"] * (repo.commit_of("main") != main),
        *["it wrote in the repository's git folder"] * (repo.common / "orylunex-check").exists(),
        *["it reached a port of this machine"] * reached,
    ]
    if leaks:
        return f"the sandbox does not hold here: {', '.join(leaks)}"
    if repo.commit_of(task_branch(0)) == main:
        error = tree / "commit-error"
        said = error.read_text(errors="replace").strip().splitlines() if error.exists() else []
        return f"a session cannot commit in the sandbox here: {said[-1] if said else 'no reason given'}"
    return ""


def version_of(claude: str) -> str:
    done = subprocess.run([claude, "--version"], capture_output=True, text=True, check=False, env=dict(os.environ))
    return done.stdout.strip()
