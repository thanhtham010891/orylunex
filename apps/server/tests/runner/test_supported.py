"""The repositories the runner refuses at its start."""

import os
import sys

import pytest
from runner_world import commit, git

from orylunex.core.errors import InvalidError
from orylunex.runner.git import Repo
from orylunex.runner.supported import refuse_unsupported


@pytest.fixture
def scripts(repo):
    commit(repo.path, "tools/clean.sh", "cat\n")
    commit(repo.path, "clean", "cat\n")
    return repo


@pytest.mark.parametrize(
    "command",
    [
        "sh tools/clean.sh",
        "tools/clean.sh %f",
        "./tools/other.sh",
        "/bin/sh -c 'cat | tools/clean.sh'",
        "$(git rev-parse --show-toplevel)/tools/clean.sh",
        "bash clean",
        "npx prettier --stdin-filepath %f",
        "/opt/homebrew/bin/npx prettier --stdin-filepath %f",
    ],
)
@pytest.mark.parametrize("kind", ["clean", "smudge", "process"])
def test_a_filter_that_runs_a_file_of_the_repository_is_refused(scripts, command, kind):
    git(scripts.path, "config", f"filter.shrink.{kind}", command)
    with pytest.raises(InvalidError, match="outside the sandbox"):
        refuse_unsupported(scripts, "main")


@pytest.mark.parametrize("command", ["{top}/tools/new.sh", '"{top}/.venv/bin/python" -I -m nbstripout'])
def test_one_named_by_its_full_path_is_refused_without_the_sandbox_only(scripts, command):
    """With it, a session writes in its worktree, not in the owner's checkout."""
    git(scripts.path, "config", "filter.shrink.clean", command.format(top=scripts.path))
    refuse_unsupported(scripts, "main")
    with pytest.raises(InvalidError, match="outside the sandbox"):
        refuse_unsupported(scripts, "main", sandbox=False)


@pytest.mark.parametrize(
    ("version", "command", "taken"),
    [
        ("True", "{python} -m nbstripout", False),
        ("True", "{python} -W ignore -m nbstripout", False),
        ("True", "{python} -c 'import strip'", False),
        ("True", "{python} -mnbstripout", False),
        ("True", "{python} -mPIL", False),
        ("True", "{python} -BW ignore -m nbstripout", False),
        ("True", "{python} -Wignore -Bm nbstripout", False),
        ("False", "{python} -E -m nbstripout", False),
        ("True", "{python} -Im nbstripout", True),
        ("True", "{python} -I -m nbstripout", True),
        ("True", "{python} /opt/strip.py -m", True),
        ("False", "{python} -m nbstripout", True),
    ],
)
def test_a_python_that_takes_modules_from_the_worktree_is_refused(scripts, tmp_path, version, command, taken):
    python = tmp_path / "python3"
    python.write_text(f"#!/bin/sh\necho {version}\n")
    python.chmod(0o755)
    git(scripts.path, "config", "filter.shrink.clean", command.format(python=python))
    if taken:
        return refuse_unsupported(scripts, "main")
    with pytest.raises(InvalidError, match=r"before 3\.11"):
        refuse_unsupported(scripts, "main")


@pytest.mark.parametrize(
    "command",
    [
        "git-lfs clean -- %f",
        "git-lfs filter-process",
        "sed s/secret/hidden/",
        f'"{sys.executable}" -m nbstripout',
        "/opt/bin/strip %f",
        "cat",
    ],
)
def test_an_installed_filter_is_taken(scripts, command):
    git(scripts.path, "config", "filter.shrink.clean", command)
    refuse_unsupported(scripts, "main")


def test_a_filter_in_python_takes_no_module_of_the_worktree(scripts, tmp_path):
    git(scripts.path, "config", "filter.strip.clean", "python3 -m strip_it")
    commit(scripts.path, ".gitattributes", "*.dat filter=strip\n")
    tree, _ = scripts.worktree(tmp_path / "team" / "task-1", None, scripts.commit_of("main"))
    (tree.path / "strip_it.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w')")
    (tree.path / "x.dat").write_text("x")
    git(tree.path, "add", "-N", ".gitattributes")
    scripts.uncommitted(tree)
    scripts.inside(tree, "hash-object", "--path=x.dat", "x.dat")
    assert not (tmp_path / "ran").exists()


def test_a_partial_clone_is_refused(repo, tmp_path):
    git(repo.path, "config", "uploadpack.allowFilter", "true")
    git(tmp_path, "clone", "-q", "--filter=blob:none", f"file://{repo.path}", "part")
    with pytest.raises(InvalidError, match="partial clone"):
        refuse_unsupported(Repo(tmp_path / "part"), "main")


def test_branches_kept_as_reftable_are_refused(repo, monkeypatch):
    refuse_unsupported(repo, "main")
    real = repo.setting
    monkeypatch.setattr(repo, "setting", lambda name: "reftable" if name == "extensions.refstorage" else real(name))
    with pytest.raises(InvalidError, match="reftable"):
        refuse_unsupported(repo, "main")


def test_the_python_asked_is_not_one_of_the_repository(scripts, tmp_path, monkeypatch):
    """A relative folder in PATH leads into it: the runner's git passes over such folders, and so does the question."""
    for folder, old in ((scripts.path / "bin", "False"), (tmp_path / "real", "True")):
        folder.mkdir()
        (folder / "python3").write_text(f"#!/bin/sh\necho {old}\n")
        (folder / "python3").chmod(0o755)
    monkeypatch.setenv("PATH", f"./bin:{tmp_path / 'real'}:{os.environ['PATH']}")
    git(scripts.path, "config", "filter.shrink.clean", "python3 -m nbstripout")
    with pytest.raises(InvalidError, match=r"before 3\.11"):
        refuse_unsupported(scripts, "main")
