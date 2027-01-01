"""The lines people read of a session at work: short, one per tool, and without a secret."""

import json
import time
from pathlib import Path

import pytest

from orylunex.runner.steps import KEPT, MAX_TEXT, Steps, how_it_failed


@pytest.fixture
def steps(make_team, tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_KEY", "hunter2hunter2")
    return Steps(make_team('env = ["SHOP_KEY"]'), tmp_path / "shop-team" / "worktrees" / "task-1", "oryl_session")


def used(tool, use="t1", **given):
    return json.dumps(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": use, "name": tool, "input": given}]}}
    )


def ended(use="t1", **more):
    block = {"type": "tool_result", "tool_use_id": use, "content": "what it printed", **more}
    return json.dumps({"type": "user", "message": {"content": [block]}})


def test_each_tool_reads_as_a_person_would_say_it(steps, tmp_path):
    tree, shop = tmp_path / "shop-team" / "worktrees" / "task-1", tmp_path / "shop"
    for tool, given, text in (
        ("Bash", {"command": f"cd {tree} && npm test"}, "$ cd . && npm test"),
        (
            "Bash",
            {"command": f"{shop}/.venv/bin/python -m pytest \\\n  -q\x1b[0m"},
            "$ .venv/bin/python -m pytest \\ -q [0m",
        ),
        ("Bash", {"command": f"ls {Path.home()}/x"}, "$ ls ~/x"),
        ("Edit", {"file_path": f"{tree}/app/db.py", "new_string": "the code"}, "Edit app/db.py"),
        ("Write", {"file_path": f"{tree}/a.py", "content": "the code"}, "Write a.py"),
        ("Read", {"file_path": f"{tree}/a.py"}, "Read a.py"),
        ("Grep", {"pattern": "def main"}, "Grep def main"),
        ("mcp__orylunex__get_task", {"id": 12}, "Orylunex get_task 12"),
        ("mcp__orylunex__add_comment", {"id": 12, "body": "the text"}, "Orylunex add_comment 12"),
        ("ToolSearch", {"query": "x"}, ""),
        ("Other", {"any": "thing"}, "Other"),
    ):
        assert steps.shown_text(tool, given) == text


@pytest.mark.parametrize(
    "command",
    [
        "curl -H 'Authorization: Bearer SECRET99' x",
        "API_KEY=SECRET99 npm test",
        "export DB_PASSWORD='SECRET99 with spaces'",
        "mysql --password SECRET99",
        "mysql --password=SECRET99",
        'curl -d \'{"token": "SECRET99"}\' x',
        "psql postgres://me:SECRET99@db/shop",
        "echo oryl_SECRET99abc",
        "echo ghp_SECRET99abc",
        "x" * (MAX_TEXT - 20) + " token=SECRET99SECRET99SECRET99",
    ],
)
def test_what_looks_like_a_secret_is_masked(steps, command):
    text = steps.shown_text("Bash", {"command": command})
    assert "SECRET99" not in text and "***" in text


def test_the_secrets_the_runner_knows_are_masked_wherever_they_are(steps):
    assert steps.shown_text("Bash", {"command": "echo hunter2hunter2 oryl_pm oryl_session"}) == "$ echo *** *** ***"


def test_a_long_command_is_cut(steps):
    text = steps.shown_text("Bash", {"command": "echo " + "a " * 5000})
    assert len(text) <= MAX_TEXT and text.endswith("…")


@pytest.mark.parametrize(
    "text",
    ["token" * 800, "a" * 4000, "-" * 4000, "--token-" * 500, "token " * 700, "://:" * 1000, ("<<" + "a" * 40) * 4000],
)
def test_no_command_keeps_the_masking_busy(steps, text):
    """It holds every thread of the runner while it works."""
    began = time.process_time()
    steps.shown_text("Bash", {"command": text})
    assert time.process_time() - began < 0.5


def test_a_step_runs_then_is_done_or_failed_and_the_last_ones_are_kept(steps):
    steps.read(used("Bash", command="one"))
    steps.read(used("Bash", "t2", command="two"))
    steps.read(ended())
    steps.read(ended("t2", is_error=True))
    steps.read(used("Bash", "t3", command="three"))
    assert [(s["state"], s["text"]) for s in steps.last()] == [
        ("done", "$ one"),
        ("failed", "$ two"),
        ("running", "$ three"),
    ]
    assert steps.changes == 5
    assert "what it printed" not in str(steps.last())
    for n in range(KEPT + 5):
        steps.read(used("Bash", f"u{n}", command=str(n)))
    assert len(steps.last()) == KEPT and steps.last()[-1]["text"] == f"$ {KEPT + 4}"


@pytest.mark.parametrize(
    "line",
    [
        '"tool_ not json',
        '["tool_use"]',
        '{"message": "tool_use"}',
        '{"message": {"content": "\\"tool_"}}',
        '{"message": {"content": [1, {"type": "tool_result"}, "tool_use"]}}',
    ],
)
def test_a_line_of_another_shape_is_no_step(steps, line):
    steps.read(line)
    assert steps.last() == []


def test_each_step_is_told_once_it_ended_and_what_never_did_is_known(make_team, tmp_path):
    told = []
    steps = Steps(make_team(""), tmp_path, "", lambda *how: told.append(how))
    steps.read(used("Bash", "a", command="npm test"))
    steps.read(used("Read", "b", file_path=f"{tmp_path}/a.py"))
    steps.read(used("Bash", "c", command="sleep 9"))
    steps.read(ended("b"))
    steps.read(ended("a", is_error=True, content="Exit code 1\nthe output"))
    steps.read(ended("a"))
    assert told == [("Read a.py", False, ""), ("$ npm test", True, "ended with 1")] and steps.cut_off() == ["$ sleep 9"]


@pytest.mark.parametrize(
    ("content", "how"),
    [
        ("Permission to use Bash has been denied because Claude Code is running in don't ask mode.", "not allowed"),
        ([{"type": "text", "text": "Command timed out after 2m 0.0s"}], "ran out of time"),
        ("Exit code 127\nsh: nope: command not found", "ended with 127"),
        ("<tool_use_error>File does not exist.</tool_use_error>", "no such file"),
        ("a secret that it printed\nExit code 1", ""),
        (None, ""),
    ],
)
def test_how_a_step_failed_is_said_in_our_words(content, how):
    said = how_it_failed(content)
    assert how in said and bool(how) == bool(said) and "secret" not in said


def test_the_log_gets_the_whole_command_with_its_lines(make_team, tmp_path):
    told = []
    steps = Steps(make_team(""), tmp_path, "", lambda *how: told.append(how))
    command = "git commit -m 'one\n" + "line\n" * 100 + "last'"
    steps.read(used("Bash", command=command))
    steps.read(ended())
    assert told[0][0] == f"$ {command}" and len(steps.last()[0]["text"]) == MAX_TEXT


def test_a_secret_at_the_cut_and_what_a_command_writes_into_a_file_are_not_shown(make_team, tmp_path):
    told = []
    steps = Steps(make_team(""), tmp_path, "oryl_thesession", lambda *how: told.append(how[0]))
    for n, command in enumerate(
        (
            "x" * 3990 + " oryl_thesession " + "y" * 3000,
            "x" * 3970 + ' password="hunter2 is my long pass ' + "y" * 3000 + '"',
            "cat > key.pem <<'EOF' && ls\n-----BEGIN KEY-----\nhunter2\nEOF\nls key.pem",
            "cat > key.pem <<EOF\nhunter2, and no end",
            'cat <<-A <<"B"\nhunter2\n\tA\nA hunter2\nB\ngrep x <<< yes\nls',
            "cat <<\\EOF\nhunter2\nEOF\ncat <<'END-KEY'\nhunter2\nEND-KEY\ncat <<$'E.F'\nE.F hunter2\nE.F\nls",
            "cat <<\nhunter2",
        )
    ):
        steps.read(used("Bash", str(n), command=command))
        steps.read(ended(str(n)))
    assert not any("oryl_" in text or "hunter2" in text for text in told) and len(told[0]) <= 4001
    assert told[2] == "$ cat > key.pem <<'EOF' && ls\n(what it writes)\nEOF\nls key.pem"
    assert told[5].endswith("E.F\nls")
    assert told[4] == '$ cat <<-A <<"B"\n(what it writes)\nA\n(what it writes)\nB\ngrep x <<< yes\nls'
