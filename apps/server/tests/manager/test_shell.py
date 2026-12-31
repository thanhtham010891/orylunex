"""What an orbit gets of the user's login shell."""

import time

from orylunex.manager import shell


def a_shell(tmp_path, text):
    path = tmp_path / "zsh"
    path.write_text(f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)
    return {"SHELL": str(path), "PATH": "/usr/bin", "HOME": str(tmp_path), "SECRET": "of the service", "LANG": "C"}


def test_only_what_is_named_is_passed_on(tmp_path):
    ours = a_shell(
        tmp_path, 'echo Welcome; export PATH=/opt/new:$PATH NPM_TOKEN=abc OTHER=1 LC_ALL=C; eval "$2"; echo Bye'
    )
    found = shell.environment(["NPM_TOKEN", "MISSING"], ours)
    assert found["PATH"].startswith("/opt/new:") and found["NPM_TOKEN"] == "abc" and found["LC_ALL"] == "C"
    assert set(found) == {"PATH", "NPM_TOKEN", "LC_ALL", "LANG", "HOME", "SHELL"}


def test_a_shell_that_leaves_a_program_running_holds_nothing_up(tmp_path):
    began = time.monotonic()
    found = shell.environment(["X"], a_shell(tmp_path, 'sleep 30 & export X=1; eval "$2"; wait'))
    assert found["X"] == "1" and time.monotonic() - began < 5


def test_without_an_answer_it_has_what_the_service_has(tmp_path, monkeypatch):
    monkeypatch.setattr(shell, "WITHIN", 0.5)
    for text in ("sleep 30", "exit 1", "echo --orylunex-environment--nonsense--orylunex-environment--"):
        found = shell.environment([], a_shell(tmp_path, text))
        assert found["PATH"] == "/usr/bin" and "SECRET" not in found
    assert shell.environment([], {"SHELL": "/nowhere", "PATH": "/bin"}) == {"SHELL": "/nowhere", "PATH": "/bin"}
