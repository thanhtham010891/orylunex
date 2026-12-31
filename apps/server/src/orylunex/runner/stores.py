"""The git store of a worktree: a repository of its own in the worktree's `.git`, which only reads the owner's. A
session has to write in git to commit, so what it may write in must be nobody else's: neither branches, nor settings,
nor the commits another one starts from. Its commits come over by a fetch, for which git computes every id itself."""

import os
import shutil
from contextlib import suppress
from pathlib import Path

NOT_THE_OWNERS = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.excludesFile",
    "GIT_CONFIG_VALUE_0": "/dev/null",
    "GIT_CONFIG_KEY_1": "core.attributesFile",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}
"""For the git of a session. Without the two settings it reads ~/.config/git all the same, and would not show work that
the runner finds."""
HOOKS = "hooks"
CLOSED = ("config", "commondir", HOOKS, "info", "objects/info")
"""What the runner writes and the session must not. All of it is there before a session starts."""
_NEVER = ("config.worktree", "info/grafts")
_BEGUN = ("index", "HEAD", "ORIG_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
_MERGE = ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE")
_BEGUN_FOLDERS = ("rebase-merge", "rebase-apply", "sequencer")


def _quoted(path: Path) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _settings(common: Path, tree: Path, object_format: str) -> str:
    """The owner's settings of the repository, read where they are, and those of this store around them."""
    lines = ["[core]", f"\trepositoryformatversion = {int(object_format != 'sha1')}"]
    lines += [f"\thooksPath = {_quoted(common / HOOKS)}"]
    if object_format != "sha1":
        lines += ["[extensions]", f"\tobjectFormat = {object_format}"]
    lines += ["[lfs]", f"\tstorage = {_quoted(common / 'lfs')}"]
    lines += ["[include]", f"\tpath = {_quoted(common / 'config')}"]
    lines += ["[core]", "\tbare = false", f"\tworktree = {_quoted(tree)}", "[gc]", "\tauto = 0"]
    return "\n".join(lines) + "\n"


def away(path: Path) -> None:
    """Whatever it is."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def drop_links(git_dir: Path) -> None:
    """In a folder of git that a session writes in, git itself makes files and folders only. It would write through a
    link, and wait for ever for a pipe."""
    todo = [git_dir]
    while todo:
        with suppress(FileNotFoundError), os.scandir(todo.pop()) as entries:  # a git at work removes folders
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    todo.append(Path(entry.path))
                elif not entry.is_file(follow_symlinks=False):
                    Path(entry.path).unlink(missing_ok=True)


def _write(path: Path, text: str) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    if not path.is_file() or path.read_text(errors="surrogateescape") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, errors="surrogateescape")


def set_right(common: Path, tree: Path, git_dir: Path, object_format: str) -> None:
    """Before each use: what the store was made with, whatever a session wrote there."""
    drop_links(git_dir)
    for name in _NEVER:
        away(git_dir / name)
    (git_dir / HOOKS).mkdir(exist_ok=True)
    _write(git_dir / "config", _settings(common, tree, object_format))
    _write(git_dir / "commondir", ".\n")  # itself; without one, a session could name another folder
    _write(git_dir / "objects" / "info" / "alternates", f"{common / 'objects'}\n")
    for name in ("info/exclude", "info/attributes", "shallow"):
        if (common / name).is_file():
            _write(git_dir / name, (common / name).read_text(errors="surrogateescape"))
        else:
            away(git_dir / name)


def share_refs(git_dir: Path, listed: str) -> None:
    """The owner's branches and tags as they are now, the worktree's own among them; a stash stays."""
    drop_links(git_dir)
    new = git_dir / "packed-refs.new"
    new.write_text(listed + "\n" if listed else "", errors="surrogateescape")
    new.replace(git_dir / "packed-refs")
    for name in ("heads", "tags", "remotes"):
        shutil.rmtree(git_dir / "refs" / name, ignore_errors=True)
    (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)


def _no_files(folder: str, names: list[str]) -> set[str]:
    """Links and pipes: git makes none there."""
    paths = {name: Path(folder) / name for name in names}
    return {name for name, p in paths.items() if p.is_symlink() or not (p.is_file() or p.is_dir())}


def take_over(old: Path, new: Path) -> None:
    """What was begun in a worktree of an earlier version: its index, where it stands, a merge or rebase
    that was not ended."""
    for name in (*_BEGUN, *_MERGE, *(p.name for p in old.glob("sharedindex.*"))):
        if (old / name).is_file() and not (old / name).is_symlink():
            shutil.copy2(old / name, new / name)
    for name in _BEGUN_FOLDERS:
        if (old / name).is_dir() and not (old / name).is_symlink():
            shutil.copytree(old / name, new / name, ignore=_no_files)
