"""What no session may read, whatever else is open to it."""

import os
from pathlib import Path

from orylunex.core.orbit_config import WORKSPACES
from orylunex.runner.commits import settings_of
from orylunex.runner.orbitfile import PRIVATE, Team

_INCLUDES = r"^include(if\..*)?\.path$"


def private_paths(team: Team) -> list[str]:
    home = [str(Path(p).expanduser()) for p in PRIVATE]
    profile = [str(Path(team.claude_config_dir).expanduser())] if team.claude_config_dir else []
    settings = git_settings(team.programs.git or "git")
    theirs = [str(team.repository)] if team.workspace is not None else []  # the sessions have the copy
    found = [str(team.path), *home, *profile, *team.private_paths, *_copies(team), *theirs, *settings]
    return list(dict.fromkeys(found))


def _copies(team: Team) -> list[str]:
    """Orbit's copies of the repositories of other projects. Not the folder of them all: the worktree is in it, and what
    closes a folder beats what opens one inside."""
    folder = Path(WORKSPACES).expanduser()
    if team.workspace is None:
        return [str(folder)]
    return sorted(str(p) for p in folder.iterdir() if p != team.workspace) if folder.is_dir() else []


def git_settings(git: str = "git") -> list[str]:
    """The files of the owner's settings of git, and those they include, wherever they are: a token can be in any."""
    elsewhere = os.environ.get("XDG_CONFIG_HOME", "")
    folder = Path(elsewhere) if elsewhere.startswith("/") else Path.home() / ".config"
    todo = [Path.home() / ".gitconfig", folder / "git" / "config"]
    if named := os.environ.get("GIT_CONFIG_GLOBAL"):
        todo.append(Path(named))
    found: dict[str, None] = {str(folder / "git"): None}  # the passwords it keeps are beside its settings
    while todo:
        file = todo.pop()
        if str(file) in found or not file.is_file():
            continue
        found[str(file)] = None
        todo += [file.parent / Path(value).expanduser() for _, value in settings_of(file, _INCLUDES, git)]
    return sorted(os.path.normpath(path) for path in found)
