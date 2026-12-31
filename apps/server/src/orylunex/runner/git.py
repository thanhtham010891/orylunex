"""The runner's own git: branches and worktrees, outside the sandbox, in folders that agents write in. So it never
trusts what it finds there: hooks and the file monitor are off, and the folders git works on come from the
repository's own list, never from the worktree."""

import shutil
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from shlex import quote

from orylunex.core.errors import InvalidError
from orylunex.core.orbit_config import Author
from orylunex.runner import stores
from orylunex.runner.commits import OWN, PREFIX, Commits, GitError

PRIVATE_DIR = ".orylunex"
"""An ignored folder in each worktree: the package caches of its sessions."""
_IGNORED = (f"/{PRIVATE_DIR}/", ".DS_Store")


def _head_of(git_dir: Path) -> str:
    head = git_dir / "HEAD"
    return head.read_text(errors="replace").strip() if head.is_file() else ""


def _missing(checked: str) -> set[str]:
    return {line.split()[0] for line in checked.splitlines() if line.endswith(" missing")}


@dataclass(frozen=True)
class Worktree:
    path: Path
    git_dir: Path  # a repository of its own, in it (stores.py)


class OutError(GitError):
    """The owner has the branch checked out: it is moved once they switch to another."""


class Repo(Commits):
    def __init__(self, path: Path, *, is_copy: bool = False, program: str = "git"):
        """`is_copy`: orbit's own, without files (copy.py)."""
        self.path, self.program = path, program
        if is_copy:
            self.common, self.own = path, OWN
            self.object_format = self.git("rev-parse", "--show-object-format")
            return
        if (path / ".git" / "commondir").exists():
            raise InvalidError(f"{path}/.git/commondir sends git to another folder: delete that file")
        top = self._plain("rev-parse", "--show-toplevel")
        if Path(top).resolve() != path.resolve():
            raise InvalidError(f"{path} is not the top folder of a git repository")
        self.common = Path(self._plain("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        self.object_format = self._plain("rev-parse", "--show-object-format")

    def inside(self, tree: Worktree, *args: str, given: str = "") -> str:
        """In a worktree, once its store is as it was made: its settings can name programs that git runs, and git would
        write through a link."""
        if tree.path.is_symlink():
            raise GitError(f"{tree.path} is a link, not the worktree that was made there")
        if tree.git_dir.is_symlink() or not tree.git_dir.is_dir():
            raise GitError(f"{tree.path} has no git folder any more")
        stores.set_right(self.common, tree.path, tree.git_dir, self.object_format)
        if not (tree.git_dir / "HEAD").exists():  # a git folder has one; `put_on` and `reset` say which
            (tree.git_dir / "HEAD").write_text(f"ref: refs/heads/{PREFIX}/none\n")
        where = {"GIT_DIR": tree.git_dir, "GIT_COMMON_DIR": tree.git_dir, "GIT_WORK_TREE": tree.path}
        return self._run(args, tree.path, {k: str(v) for k, v in where.items()}, given).rstrip("\n")

    def unlock(self, branch: str, tree: Worktree | None = None) -> None:
        """Removes the locks a git that was killed left on a branch, and in the worktree on it. The caller knows that no
        git works there: with one left, none ever would."""
        left = [self.common / "refs" / "heads" / f"{branch}.lock"]
        if tree is not None:
            left += [tree.git_dir / name for name in ("index.lock", "HEAD.lock", "packed-refs.lock")]
            left += [tree.git_dir / "refs" / "heads" / f"{branch}.lock"]
        for lock in left:
            lock.unlink(missing_ok=True)

    def checked_out(self, name: str) -> str:
        """Which worktree is on this branch, the owner's first one included, and the way out, in words; nothing when
        none is. Moving the branch would confuse that one."""
        linked = [(git_dir, at) for git_dir, at in self.linked() if not (at / ".git").is_dir()]
        heads = ((self.common, self.path), *linked)
        at = next((at for git_dir, at in heads if _head_of(git_dir) == f"ref: refs/heads/{name}"), None)
        if at is None:
            return ""
        gone = f"if it is gone, run: git worktree remove -f {quote(str(at))}"
        return f"{name} is checked out in {at}: {'switch to another branch there' if at.exists() else gone}"

    def put_on(self, tree: Worktree, branch: str) -> None:
        """Points `HEAD` back at the worktree's own branch, whatever a script made of it."""
        if self.head_branch(tree) != branch:
            self.inside(tree, "symbolic-ref", "HEAD", f"refs/heads/{branch}")

    # ---------------- worktrees ----------------

    def ignore_private_folder(self) -> None:
        """The runner's own folder in each worktree is ignored, by the repository's local list; and what macOS leaves in
        a folder somebody looks at, which would pass for work."""
        exclude = self.common / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        text = exclude.read_text(errors="surrogateescape") if exclude.exists() else ""
        if missing := [line for line in _IGNORED if line not in text.splitlines()]:
            exclude.write_text("\n".join([text.rstrip(), *missing, ""]).lstrip(), errors="surrogateescape")

    def _mark(self, path: Path) -> str:
        """The ref that tells a worktree of the team: the commit its store and the repository last agreed on."""
        return f"refs/{PREFIX}/worktrees/{path.name}"

    def _marked(self, path: Path) -> str:
        return self.git("for-each-ref", "--format=%(objectname)", self._mark(path))

    def find(self, path: Path) -> Worktree | None:
        """The worktree of the team at `path`. One an earlier version made shares the owner's git folder with its
        session: it gets a store of its own now, with what was begun there."""
        tree = Worktree(path, path / ".git")
        if self._marked(path) and tree.git_dir.is_dir():
            return tree
        old = next((git_dir for git_dir, at in self.linked() if at == path.resolve()), None)
        if old is None:
            return tree if self._marked(path) else None
        if path.is_dir() and not path.is_symlink():
            head = _head_of(old)
            at = self.commit_of(head.removeprefix("ref: refs/heads/"))
            if at is None:
                raise GitError(
                    f"{path} stands at {head or 'nothing'}, which is not there: take what you need out of that folder"
                    " and delete it"
                )
            self._new_store(tree, at, old)
            shutil.rmtree(old)
        return tree

    def _new_store(self, tree: Worktree, commit: str, old: Path | None = None) -> None:
        """Puts a store into a folder that has none, or the file `.git` of an earlier version."""
        if tree.path.is_symlink():
            raise GitError(f"{tree.path} is a link, not the worktree that was made there")
        store = tree.path.with_name(f"{tree.path.name}.store")
        shutil.rmtree(store, ignore_errors=True)
        settings = ("-c", "init.defaultRefFormat=files")  # what `share_refs` writes, whatever the owner's own are
        args = (*settings, "init", "--quiet", "--template=", f"--object-format={self.object_format}")
        self._run(args, tree.path.parent, {"GIT_DIR": str(store)})
        (store / "HEAD").write_text(f"{commit}\n")
        if old is not None:
            stores.take_over(old, store)
        stores.set_right(self.common, tree.path, store, self.object_format)
        self._share_refs(store)
        if old is not None:
            self._keep_staged(Worktree(tree.path, store), commit)
        self.git("update-ref", self._mark(tree.path), commit)
        stores.away(tree.git_dir)
        store.rename(tree.git_dir)

    def _keep_staged(self, tree: Worktree, commit: str) -> None:
        """What was staged and never committed is only among the owner's objects, where nothing names it any more: git
        would remove it there one day."""
        try:
            listed = self.inside(tree, "ls-files", "--stage", "-z").split("\0")
        except GitError:  # it cannot be read
            self.show_hidden(tree)
            return
        staged = {entry.split()[1] for entry in listed if entry and not entry.startswith("160000 ")}
        if new := sorted(staged - set(self.files(commit).values())):
            pack = str(tree.git_dir / "objects" / "pack" / "pack")
            with suppress(GitError):  # one that is broken already
                self.inside(tree, "pack-objects", "--quiet", pack, given="\n".join([*new, ""]))

    def _share_refs(self, git_dir: Path) -> None:
        shown = ("refs/heads", "refs/tags", "refs/remotes")
        stores.share_refs(git_dir, self.git("for-each-ref", "--format=%(objectname) %(refname)", *shown))

    def mend(self, tree: Worktree) -> None:
        """Gives a worktree whose `.git` is gone, or is no folder, another one: a session could not commit without."""
        if tree.git_dir.is_symlink() or not tree.git_dir.is_dir():
            self._new_store(tree, self._marked(tree.path))

    def take(self, tree: Worktree, branch: str) -> None:
        """Brings what was committed in a worktree into the repository, or the other way what somebody put on the branch
        there. A session may be at work: it only adds."""
        ref, last, ours = f"refs/heads/{branch}", self._marked(tree.path), self.commit_of(branch)
        try:
            theirs = self.inside(tree, "rev-parse", "--verify", "--quiet", ref)
        except GitError:
            theirs = last  # deleted there
        if theirs == ours == last:
            return
        if theirs == last and ours is not None:
            self.inside(tree, "update-ref", "--no-deref", ref, ours)
            self.git("update-ref", self._mark(tree.path), ours)
            return
        if out := self.checked_out(branch):
            raise OutError(out)
        came = f"refs/{PREFIX}/came/{tree.path.name}"
        options = ("--quiet", "--no-write-fetch-head", "--no-tags", "--no-prune", "--no-recurse-submodules")
        allowed = ("-c", "protocol.file.allow=always", "-c", "maintenance.auto=false", "-c", "fetch.fsckObjects=true")
        stores.drop_links(tree.git_dir)
        # Whatever is written meanwhile: git reads no settings but those of this store.
        served = f"GIT_COMMON_DIR={quote(str(tree.git_dir))} git-upload-pack"
        self.git(*allowed, "fetch", *options, f"--upload-pack={served}", str(tree.git_dir), f"+{ref}:{came}")
        theirs = self.git("rev-parse", "--verify", came)
        if ours is not None and ours != last and self.has(theirs, ours):  # somebody brought it over, and went on
            self.inside(tree, "update-ref", "--no-deref", ref, ours)
            theirs = ours
        if ours not in (None, last, theirs) and not self.has(ours, theirs):
            raise GitError(
                f"{branch} was moved in the repository, and its teammate committed on it too, up to {theirs[:10]}."
                f" To go on with those commits, run: git branch -f {branch} {last}"
            )
        moves = [f"update {ref} {theirs} {ours or '0' * len(theirs)}", f"update {self._mark(tree.path)} {theirs}"]
        self._run(
            ("update-ref", "--no-deref", "--stdin"), self.common, {"GIT_DIR": str(self.common)}, "\n".join([*moves, ""])
        )
        self.git("update-ref", "-d", came)

    def linked(self) -> list[tuple[Path, Path]]:
        """Every worktree of the repository: git's folder for it, and where it is. Git can write that as seen from
        its folder."""
        found = []
        for listed in (self.common / "worktrees").glob("*/gitdir"):
            at = listed.read_text(errors="surrogateescape").strip()
            found.append((listed.parent, (listed.parent / at).parent.resolve()))
        return found

    def _forget(self, path: Path, branch: str | None) -> None:
        """Takes a worktree of the runner that is gone off the repository's list: the one at `path`, and that of the
        same name on the same branch, from before the repository was moved. Never `git worktree prune`: it forgets the
        owner's own too, such as one on a disk that is not there now, with all that was not committed on a branch."""
        for git_dir, at in self.linked():
            same = at.name == path.name and branch is not None and _head_of(git_dir) == f"ref: refs/heads/{branch}"
            gone = not at.exists() or (at == path.resolve() and (at / ".git").is_dir())
            if (at == path.resolve() or same) and gone and not (git_dir / "locked").exists():
                shutil.rmtree(git_dir)

    def worktree(self, path: Path, branch: str | None, commit: str) -> tuple[Worktree, bool]:
        """The worktree at `path`, made on `branch` (None: detached at `commit`) when there is none; and whether it
        was made."""
        self._forget(path, branch)
        found = self.find(path)
        if found is not None and path.is_dir():
            if branch is None:  # nobody commits there: what a session made of its git folder is not even looked at
                self._new_store(found, commit)
                return found, False
            self.mend(found)
            self.take(found, branch)
            self._share_refs(found.git_dir)
            return found, False
        if path.exists():
            raise GitError(f"{path} is in the way: it is no worktree of this repository")
        path.parent.mkdir(mode=0o700, exist_ok=True)
        new = path.with_name(f"{path.name}.new")  # whole, or not there
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir()
        begun = Worktree(new, new / ".git")
        self._new_store(begun, commit)
        self.reset(begun, branch, commit)
        self.git("update-ref", self._mark(path), commit)
        self.git("update-ref", "-d", self._mark(new))
        new.rename(path)
        made = Worktree(path, path / ".git")
        stores.set_right(self.common, path, made.git_dir, self.object_format)
        return made, True

    def show_hidden(self, tree: Worktree) -> None:
        """Takes the marks off the index that make git pass over a file (`assume-unchanged`, `skip-worktree`): with one,
        a file that is missing or changed looks untouched, and a later reset writes it unseen. An index that is gone
        or cannot be read is made again from the commit, and touches no file."""
        try:
            listed = self.inside(tree, "ls-files", "-v", "-z").split("\0")
        except GitError:
            listed = []
            (tree.git_dir / "index").unlink(missing_ok=True)
        if not (tree.git_dir / "index").exists():
            self.inside(tree, "read-tree", "HEAD")
            with suppress(GitError):  # it fails when a file differs; those that do not are not written again
                self.inside(tree, "update-index", "-q", "--refresh")
        marked = [entry[2:] for entry in listed if entry and (entry[0].islower() or entry[0] == "S")]
        if marked:
            for mark in ("--no-assume-unchanged", "--no-skip-worktree"):
                self.inside(tree, "update-index", mark, "-z", "--stdin", given="\0".join(marked) + "\0")

    def uncommitted(self, tree: Worktree) -> set[str]:
        """The files that differ from the worktree's commit, new ones too, ignored ones aside."""
        self.show_hidden(tree)
        # Not into a repository inside this one: git would follow the settings a session wrote there.
        options = ("--porcelain", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=all")
        listed = self.inside(tree, "status", *options)
        return {entry[3:] for entry in listed.split("\0") if entry}

    def put_back(self, tree: Worktree, path: str) -> None:
        """One file as the worktree's commit has it, or gone when it has none."""
        if self.inside(tree, "ls-tree", "--name-only", "HEAD", "--", path):
            self.inside(tree, "checkout", "--quiet", "HEAD", "--", path)
        else:
            (tree.path / path).unlink(missing_ok=True)

    def dirty(self, tree: Worktree) -> bool:
        """Something uncommitted, ignored files aside; or a merge that was not ended."""
        return bool(self.uncommitted(tree)) or (tree.git_dir / "MERGE_HEAD").exists()

    def reset(self, tree: Worktree, branch: str | None, commit: str) -> None:
        """Puts a worktree that nobody works in back on its own branch, at `commit`, without what is not committed;
        ignored files stay. `HEAD` first: a script could have pointed it at another branch, which the reset would
        then move."""
        for lock in ("index.lock", "HEAD.lock"):
            (tree.git_dir / lock).unlink(missing_ok=True)
        if branch is None:
            self.inside(tree, "update-ref", "--no-deref", "HEAD", commit)
        else:
            self.inside(tree, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        self.show_hidden(tree)
        self.inside(tree, "reset", "--quiet", "--hard", commit)
        self.inside(tree, "clean", "-ffdq")

    def undo(self, tree: Worktree, path: str, commit: str) -> None:
        """One file as a commit has it, or gone when it has none. A link on the way to it goes: the commit's own comes
        back."""
        parts = Path(path).parts
        steps = ["/".join(parts[: n + 1]) for n in range(len(parts))]
        target = next((s for s in steps if (tree.path / s).is_symlink()), path)
        if (tree.path / target).is_symlink() or (tree.path / target).is_file():
            (tree.path / target).unlink()
        if self.inside(tree, "ls-tree", "--name-only", commit, "--", target):
            self.inside(tree, "checkout", "--quiet", commit, "--", target)

    def clear_ignored(self, tree: Worktree) -> None:
        """Removes the ignored files of a worktree: a script could have planted a program there."""
        self.inside(tree, "clean", "-ffdXq")

    def head_branch(self, tree: Worktree) -> str:
        try:
            return self.inside(tree, "symbolic-ref", "--short", "HEAD")
        except GitError:
            return ""

    def _only_there(self, tree: Worktree) -> str:
        """A branch, tag or stash of a worktree, or where it stands, whose commit the repository lacks; or nothing."""
        named = self.inside(tree, "for-each-ref", "--format=%(objectname) %(refname)").splitlines()
        with suppress(GitError):
            named.append(f"{self.inside(tree, 'rev-parse', '--verify', '--quiet', 'HEAD')} HEAD")
        names = dict(line.split(" ", 1) for line in named)
        given, check = "\n".join([*names, ""]), ("cat-file", "--batch-check")
        lacks = _missing(self._run(check, self.common, {"GIT_DIR": str(self.common)}, given))
        lacks -= _missing(self.inside(tree, *check, given=given))  # such as a branch the owner deleted since
        return next((name for commit, name in names.items() if commit in lacks), "")

    def remove(self, tree: Worktree) -> None:
        """A worktree with nothing uncommitted, its ignored files with it; its branch stays."""
        if self.dirty(tree):
            raise GitError(f"{tree.path} has uncommitted work")
        if name := self._only_there(tree):
            raise GitError(f"{tree.path} has commits that your repository lacks, in {name}")
        shutil.rmtree(tree.path)
        self._forget(tree.path, None)
        self.git("update-ref", "-d", self._mark(tree.path))


def identity(repo: Repo, author: Author | None = None) -> dict[str, str]:
    """Who the team commits as: the `author` of its configuration, or else the owner, whose own settings of git are out
    of the sessions' reach."""
    found = {**stores.NOT_THE_OWNERS, **repo.own}
    for name in ("name", "email"):
        value = repo.setting(f"user.{name}") if author is None else getattr(author, name)
        if not value:
            raise GitError(f"git does not know who you are: set user.{name} with git config")
        found |= {f"GIT_AUTHOR_{name.upper()}": value, f"GIT_COMMITTER_{name.upper()}": value}
    return found
