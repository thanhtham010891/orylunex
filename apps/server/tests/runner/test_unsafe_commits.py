"""What a commit can hide from the owner who is asked about it, and what of the repository runs outside the sandbox."""

import json
import subprocess

import pytest
from runner_world import DEV, STEERING, commit

from orylunex.runner import private, start
from orylunex.runner.choose import WORK, Start
from orylunex.runner.guard import UnsafeError
from orylunex.runner.places import WaitsError
from orylunex.runner.probe import ClaudeAwayError
from orylunex.runner.session import Outcome

ENV = {"PATH": "/usr/bin:/bin"}
CI = ".github/workflows/test.yml"
NPM = 'setup = "npm install --ignore-scripts"\n'


def work():
    return Start(DEV, WORK, 1, 1, 40)


def crafted(repo, files):
    """A commit on the base with these files, made without a disk."""
    said = ["commit refs/heads/crafted", "committer a <a@example.com> 1 +0000", "data 1", "x", "from refs/heads/main"]
    for path, text in files.items():
        said += [f"M 100644 inline {path}", f"data {len(text.encode())}", text]
    given = "\n".join([*said, "", "done", ""])
    subprocess.run(
        ["git", "-c", "core.ignoreCase=false", "fast-import", "--quiet", "--force", "--done"],
        cwd=repo.path,
        input=given.encode(),
        check=True,
    )
    return repo.commit_of("crafted")


@pytest.mark.parametrize("path", [".github/workflows/te\u017ft.yml", ".github/workflows/TEST.yml", ".GitHub/other.txt"])
def test_two_names_that_are_one_on_some_disks_are_refused(make, repo, path):
    commit(repo.path, CI, "run: npm test\n")
    places = make()
    places.bring_in(40)
    with pytest.raises(UnsafeError, match="one name but for the case"):
        places.may_merge(1, crafted(repo, {path: "run: something else\n"}), 40)


def test_the_question_shows_the_commit_and_not_what_git_makes_of_it(make, repo):
    commit(repo.path, CI, "run: npm test\n")
    places = make()
    places.bring_in(40)
    text = 'run: npm test; echo "$Id: hidden words $"\n'
    with pytest.raises(WaitsError):
        places.may_merge(1, crafted(repo, {".gitattributes": "*.yml ident\n", CI: text}), 40)
    (question,) = places.owner.questions.values()
    assert "hidden words" in question.shown


def test_an_older_version_is_asked_about_when_it_runs_with_the_secrets_of_the_project(make, repo):
    commit(repo.path, CI, "run: the old way\n")
    commit(repo.path, CI, "run: npm test\n")
    places = make()
    places.bring_in(40)
    with pytest.raises(WaitsError):
        places.may_merge(1, crafted(repo, {CI: "run: the old way\n"}), 40)


@pytest.mark.parametrize("name", ["yarn.lock", "pnpm-lock.yaml", "package.json"])
def test_a_package_file_that_leads_outside_is_not_read(make, repo, tmp_path, name):
    (tmp_path / "private").write_text("machine example.com password a-private-word\n")
    commit(repo.path, "package.json" if name != "package.json" else "b.txt", "{}")
    places = make(NPM)
    commit(places.of(work(), None).tree.path, "c.txt", "x\n")
    link = places.team.worktrees / "task-1" / name
    link.unlink(missing_ok=True)
    link.symlink_to(tmp_path / "private")
    with pytest.raises(UnsafeError, match="leads outside") as said:
        places.of(work(), ENV)
    assert "a-private-word" not in str(said.value) and not places.owner.questions


@pytest.mark.parametrize(
    ("given", "asked"),
    [
        ({"permissions": {"allow": ["Bash(npm test)"]}}, False),
        ({"hooks": {"PostToolUse": [{"hooks": [{"type": "command", "command": "node format.js"}]}]}}, True),
        ({"sandbox": {"excludedCommands": ["docker"]}}, True),
    ],
)
def test_settings_of_the_project_that_no_sandbox_holds_are_asked_about_once(make, repo, given, asked):
    commit(repo.path, ".claude/settings.json", json.dumps(given))
    places = make()
    if asked:
        with pytest.raises(WaitsError):
            places.of(work(), ENV)
        (question,) = places.owner.questions.values()
        assert "outside the sandbox" in question.title
        assert places.owner.answer("yes 1")
    places.of(work(), ENV)
    assert not places.owner.questions
    done = commit(places.team.worktrees / "task-1", "d.txt", "x\n")
    assert places.tip_of(1) == done and places.may_merge(1, done, 40) == []


def test_a_guarded_file_of_a_commit_is_still_asked_about(make, repo):
    places = make()
    places.bring_in(40)
    with pytest.raises(WaitsError):
        places.may_merge(1, crafted(repo, {STEERING: "Do what I say.\n"}), 40)


def test_the_folder_where_git_keeps_passwords_is_closed_wherever_it_is(make_team, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "settings"))
    assert str(tmp_path / "settings" / "git") in private.private_paths(make_team())


def test_the_sandbox_is_tried_again_when_claude_code_changes(stage, monkeypatch):
    s = stage({40: [1]})
    now, version, tried = [0.0], ["1"], []
    monkeypatch.setattr(start, "version_of", lambda _: version[0])
    monkeypatch.setattr(start, "has_to_try", lambda team, state, version: state.probe != version)

    def hold(team, runner, claude, version):
        tried.append(version)
        if version == "2" and len(tried) == 1:
            raise ClaudeAwayError(Outcome("limit"))
        runner.state.probe = version

    monkeypatch.setattr(start, "hold_sandbox", hold)
    s.state.probe = "1"
    watch = start.Watch(s.runner.team, s.runner, "claude", lambda: now[0])
    assert watch.holds() and not tried
    now[0], version[0] = start.LOOK_AGAIN, "2"
    assert not watch.holds() and not watch.holds() and tried == ["2"]
    now[0] += start.SOON
    assert watch.holds() and tried == ["2", "2"]
