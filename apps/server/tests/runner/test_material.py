"""What the web shows of a question about commits."""

import pytest
from runner_world import commit, git

from orylunex.runner import guard, material
from orylunex.runner.material import between, compared


def test_the_commits_the_files_and_the_lines_that_come(repo):
    old = repo.commit_of("main")
    new = commit(repo.path, "a.txt", "one\ntwo\n")
    found = between(repo, old, new)
    assert len(found.commits) == 1 and found.commits[0].startswith(new[:7]) and "O: work" in found.commits[0]
    assert found.files == ["a.txt"] and found.is_diff and found.whole
    assert "\n+two" in found.text
    assert found.command == f"git -C {repo.path} diff {old[:12]} {new[:12]}"


def test_a_rewritten_branch_names_what_went(repo):
    old = commit(repo.path, "gone.txt", "x\n")
    git(repo.path, "reset", "-q", "--hard", "HEAD~1")
    new = commit(repo.path, "new.txt", "x\n")
    commits = between(repo, old, new, gone=True).commits
    assert commits[0].startswith(new[:7]) and commits[1].startswith(f"No longer in it: {old[:7]}")


def test_a_long_file_hides_no_other_and_what_is_left_out_is_said(repo, monkeypatch):
    monkeypatch.setattr(material, "MOST_LINES", 50)
    monkeypatch.setattr(material, "MOST_FILES", 3)
    old = repo.commit_of("main")
    commit(repo.path, "aaa.lock", "x\n" * 60)
    found = between(repo, old, commit(repo.path, "b:*.txt", "seen\n"))
    assert "+seen" in found.text and "aaa.lock" not in found.text
    assert found.files == ["aaa.lock", "b:*.txt"] and not found.whole
    commit(repo.path, "c", "")
    found = between(repo, old, commit(repo.path, "d", ""))
    assert len(found.files) == 3 and found.more_files == 1 and not found.whole


def test_many_commits_are_counted(repo, monkeypatch):
    monkeypatch.setattr(material, "MOST_COMMITS", 1)
    old = repo.commit_of("main")
    commit(repo.path, "b", "1\n")
    found = between(repo, old, commit(repo.path, "b", "2\n"))
    assert len(found.commits) == 1 and found.more_commits == 1 and not found.whole


def test_a_milestone_is_compared_in_its_own_files_alone(repo):
    git(repo.path, "switch", "-q", "-c", "m")
    its = commit(repo.path, "a.txt", "of the milestone\n")
    git(repo.path, "switch", "-q", "main")
    commit(repo.path, "other.txt", "x\n")
    base = commit(repo.path, "a.txt", "changed since\n")
    found = compared(repo, its, base)
    assert found.files == ["a.txt"] and "-of the milestone\n+changed since" in found.text


def test_a_subject_makes_no_commit_of_its_own(repo):
    old = repo.commit_of("main")
    new = commit(repo.path, "b", "1\n")
    git(repo.path, "commit", "-q", "--amend", "-m", "one\u2028abcdef0 O: another")
    assert len(between(repo, old, git(repo.path, "rev-parse", "HEAD")).commits) == 1 and new


def test_a_file_that_is_no_text_is_not_shown_whole(repo):
    old = repo.commit_of("main")
    found = between(repo, old, commit(repo.path, "run.sh", "echo\0\n"))
    assert not found.whole and " diff --text " in found.command


def test_line_endings_that_stay_are_not_shown(repo):
    old = commit(repo.path, "a.txt", "one\r\n")
    assert "\r" not in between(repo, old, commit(repo.path, "a.txt", "one\r\ntwo\r\n")).text


def test_line_endings_show_where_they_differ(repo):
    old = commit(repo.path, "a.sh", "one\ntwo\n")
    found = between(repo, old, commit(repo.path, "a.sh", "one\r\ntwo\n"))
    assert "-one\n+one\r\n" in found.text


@pytest.mark.parametrize(
    ("before", "after", "says"),
    [
        ("one\n", "one\r\n", "+one\r"),
        ("# x\frm\n", "# x\nrm\n", "-# x\frm\n+# x\n+rm"),
        ("# x\u2028rm\n", "# x\nrm\n", "+rm"),
        ("one", "one\n", "+"),
    ],
)
def test_nothing_of_a_guarded_file_changes_unseen(before, after, says):
    found = guard.material(guard.Change("d", "a.md", "changed", before, after), "less a.md")
    assert says in found.text and found.is_diff and found.whole and found.undone


def test_a_guarded_file_is_read_as_it_is(repo):
    commit(repo.path, "a.sh", "one\r\ntwo \n")
    blob = repo.files(repo.commit_of("main"))["a.sh"]
    assert repo.text(blob) == guard._text(repo.path / "a.sh") == "one\r\ntwo \n"


def test_what_cannot_be_shown_is_said():
    same = guard.material(guard.Change("d", "a.md", "changed", "\ufffd", "\ufffd"), "less a.md")
    assert "no text" in same.text and not same.whole and same.command == "less a.md"
    assert guard.material(guard.Change("d", "a.md", "new"), "less a.md").text == "It is empty."
    held = guard.Change("d", "s.json", guard.RUNS_OUTSIDE, "", "{}")
    assert not guard.material(held, "less s.json").undone
