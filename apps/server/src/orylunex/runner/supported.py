"""What the runner refuses to work in, looked at once before it starts: repositories its git cannot handle, and
filters that would run a file of the repository outside the sandbox."""

import os
import re
import subprocess
from pathlib import Path

from orylunex.core.errors import InvalidError
from orylunex.runner.commits import GitError
from orylunex.runner.git import Repo
from orylunex.runner.processes import whole_paths

_FILTERS = r"^filter\..*\.(clean|smudge|process)$"
_BETWEEN = re.compile(r"""[\s;|&(){}"'`=<>]+""")
_PYTHON = re.compile(r"python[\d.]*")
_READS_A_FILE = re.compile(r"((ba|da|z|k)?sh|python[\d.]*|node|ruby|perl|php|deno|bun|\.|source|exec|env)")
_FROM_THE_FOLDER = {"npx", "npm", "pnpm", "pnpx", "yarn", "bunx"}
"""They run what is installed in the folder they start in."""


def refuse_unsupported(repo: Repo, base_branch: str, *, sandbox: bool = True) -> None:
    """InvalidError, with what to do about it. With the `sandbox` no session writes in the owner's own checkout: what
    runs from there by its full path is taken."""
    if repo.setting("extensions.refstorage") not in ("", "files"):
        raise InvalidError(
            f"{repo.path} keeps its branches as reftable, which the team cannot work with: clone it with"
            " --ref-format=files"
        )
    if repo.setting("extensions.partialclone") or _settings(repo, r"^remote\..*\.promisor$"):
        raise InvalidError(
            f"{repo.path} is a partial clone: it lacks files the team needs, and the team fetches nothing. Clone it"
            " whole, without --filter"
        )
    commit = repo.commit_of(base_branch)
    files = set(repo.files(commit)) if commit is not None else set()
    for name, command in _settings(repo, _FILTERS):
        if found := _of_the_repository(command, repo.path, files, sandbox=sandbox):
            raise InvalidError(
                f"git runs {found} of the repository for {name} ({command}): a session could change it, and it would"
                " run outside the sandbox. Install that program outside the repository, name it there, or take the"
                " filter out of git config"
            )
        if python := _takes_modules_from_its_folder(command, repo.path):
            raise InvalidError(
                f"git runs {python} for {name} ({command}): before 3.11, or with -E, Python takes a module from the"
                " folder it starts in, where a session could put one, and it would run outside the sandbox. Name a"
                " newer Python there, or add -I after it"
            )


def _settings(repo: Repo, pattern: str) -> list[tuple[str, str]]:
    try:
        listed = repo.git("config", "-z", "--get-regexp", pattern)
    except GitError:  # there is none
        return []
    pairs = (entry.partition("\n") for entry in listed.split("\0") if entry)
    return [(name, value) for name, _, value in pairs]


def _of_the_repository(command: str, top: Path, files: set[str], *, sandbox: bool) -> str:
    """The first file of the repository a command names, or a program that looks for its own there; else nothing. A
    filter starts in the worktree. A bare word counts only after a program that reads a file by its name."""
    before = ""
    for word in (w for w in _BETWEEN.split(command) if w):
        if sandbox and word.startswith(f"{top}/"):
            before = word
            continue
        inside = os.path.normpath(word.removeprefix(f"{top}/").removeprefix("/"))
        named = "/" in word or "." in word or _READS_A_FILE.fullmatch(os.path.basename(before)) is not None
        starts_there = not before and "/" in word and not word.startswith(("/", "~", "$"))
        if starts_there or os.path.basename(word) in _FROM_THE_FOLDER or word.startswith(f"{top}/"):
            return word
        if named and (inside in files or (top / inside).is_file()):
            return word
        before = word
    return ""


def _takes_modules_from_its_folder(command: str, top: Path) -> str:
    """The Python of a command with -m or -c that looks in the folder it starts in, whatever PYTHONSAFEPATH says: one
    too old for it, or told by -E to pass over it."""
    python = before = ""
    passes_over = False
    for word in (w for w in _BETWEEN.split(command) if w):
        value, before = re.fullmatch(r"-\w*[WX]", before) is not None, word
        if value:
            continue
        if _PYTHON.fullmatch(os.path.basename(word)):
            python, passes_over = word, False
        elif python and not word.startswith("-"):
            python = ""
        elif python and not word.startswith("--"):
            for letter in word[1:]:
                if letter in "IP":
                    python = ""
                    break
                if letter in "mc":
                    return python if passes_over or _is_old(python, top) else ""
                if letter in "WX":  # the rest is its value
                    break
                passes_over |= letter == "E"
    return ""


def _is_old(python: str, top: Path) -> bool:
    """Asked in the repository, as a tool such as pyenv chooses by the folder; found as the runner's git finds it."""
    env = {**os.environ, "PATH": whole_paths(os.environ.get("PATH", os.defpath))}
    try:
        asked = [os.path.expanduser(python), "-I", "-c", "import sys; print(sys.version_info < (3, 11))"]
        said = subprocess.run(asked, cwd=top, env=env, capture_output=True, text=True, check=False, timeout=30).stdout
    except OSError:  # it is not there: git cannot run it either
        return False
    except subprocess.TimeoutExpired:
        return True
    return said.strip() != "False"
