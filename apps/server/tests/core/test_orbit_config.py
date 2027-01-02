"""The configuration of a project's orbit, as an admin writes it on the web (core/orbit_config.py)."""

import sys
import time
from pathlib import Path

import pytest

from orylunex.core.orbit import PRIVATE, Limits
from orylunex.core.orbit_config import EXAMPLE, MAX_TEXT, Author, Programs, check

NEEDED = 'repository = "/work/shop"\nbase_branch = "main"\n'
SECRET = "hunter2-Zq9"


def problems(text, *folders):
    checked = check(text, folders)
    assert (checked.configuration is None) == bool(checked.problems)
    return [(p.key, p.line) for p in checked.problems]


def test_two_lines_are_enough():
    checked = check(NEEDED)
    made = checked.configuration
    assert (made.repository, made.base_branch, made.lead_model) == (Path("/work/shop"), "main", "opus")
    assert (made.author, made.sandbox, made.limits) == (Author("Orylunex", "orbit@orylunex.invalid"), True, Limits())
    assert [s.key for s in checked.suggestions] == ["check", "setup"]


def test_every_key_is_read(monkeypatch):
    monkeypatch.setenv("HOME", "/users/lan")
    checked = check(
        NEEDED
        + """
setup = "uv sync"
setup_runs_scripts = true
check = "npm test"
claude_config_dir = "~/.claude-work"
allowed_tools = ["Bash(node *)"]
guarded = ["Makefile", "ci/"]
network = ["registry.npmjs.org", "*.shop.example"]
env = ["TZ"]
private_paths = ["~/notes"]
allow_read = ["/opt/node"]
sandbox = false
localhost = true
[programs]
claude = "/opt/bin/claude"
[git]
name = "Shop team"
email = "team@shop.example"
[lead]
model = "sonnet"
[limits]
sessions = 2
[quota]
stop_from = 70
"""
    )
    made = checked.configuration
    assert (made.setup, made.check, made.claude_config_dir) == (("uv", "sync"), "npm test", "~/.claude-work")
    assert (made.allowed_tools, made.guarded, made.env) == (("Bash(node *)",), ("Makefile", "ci/"), ("TZ",))
    assert (made.private_paths, made.allow_read) == (("/users/lan/notes",), ("/opt/node",))
    assert (made.sandbox, made.localhost, made.lead_model) == (False, True, "sonnet")
    assert (made.programs, made.author) == (Programs("/opt/bin/claude"), Author("Shop team", "team@shop.example"))
    assert (made.limits.sessions, made.limits.turns, made.quota.stop_from) == (2, 200, 70)
    assert [(s.key, s.line) for s in checked.suggestions] == [("setup_runs_scripts", 5), ("sandbox", 14)]


def test_the_example_is_right_also_with_its_comments_taken_away():
    assert check(EXAMPLE).problems == ()
    opened = "\n".join(
        line[2:] if line.startswith("# ") and ("=" in line or "[" in line) else line for line in EXAMPLE.split("\n")
    )
    made = check(opened).configuration
    assert (made.author.name, made.claude_config_dir) == ("Shop team", "~/.claude-work")


@pytest.mark.parametrize(
    "text",
    [
        f'# [lead] token = "oryl_{SECRET}"\n{NEEDED}',
        f'{NEEDED}[lead]\ntoken = "oryl_{SECRET}"\n',
        f"this is no TOML oryl_{SECRET}",
        f'{NEEDED}check = "\\u006fryl_{SECRET}"',
    ],
)
def test_a_token_is_refused_wherever_it_is(text):
    checked = check(text)
    assert checked.configuration is None and "token" in checked.problems[0].text
    assert SECRET not in repr(checked)


def test_a_file_of_before_names_every_line_to_delete():
    text = f'project = "SHP"\nserver = "http://127.0.0.1:8765"\n{NEEDED}[lead]\nid = "act_pm000000"\ntoken = "x"\n'
    assert problems(text) == [("project", 1), ("server", 2), ("lead.id", 6), ("lead.token", 7)]


@pytest.mark.parametrize(
    "address",
    [
        f"https://name:{SECRET}@host/shop.git",
        f"https://{SECRET}@host/shop.git",
        f"https://host/shop.git?private_token={SECRET}",
        f"ssh://git:{SECRET}@host/shop.git",
        f"http://host/{SECRET}",
        f"ext::sh -c {SECRET}",
        f"file:///work/{SECRET}",
        f"git@host:{SECRET}/shop.git",
        f"--upload-pack={SECRET}",
        f"work/{SECRET}",
        f"/work/../{SECRET}",
        "/",
    ],
)
def test_only_a_folder_of_this_machine_is_a_repository(address):
    checked = check(f'repository = "{address}"\nbase_branch = "main"\n')
    assert [(p.key, p.line) for p in checked.problems] == [("repository", 1)]
    assert SECRET not in repr(checked)


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ("setup = 'pnpm install'", "setup"),
        (f"setup = 'npm install --ignore-scripts && {SECRET}'", "setup"),
        (f"check = 'npm test; {SECRET}'", "check"),
        ("check = 3", "check"),
        ("sandbox = 'no'", "sandbox"),
        (f"env = ['TZ', 'ANTHROPIC_{SECRET}']", "env"),
        ("env = ['CLAUDE_CONFIG_DIR']", "env"),
        ("env = ['NODE_OPTIONS']", "env"),
        (f"network = ['https://{SECRET}/']", "network"),
        (f"guarded = ['../{SECRET}']", "guarded"),
        ("guarded = 'Makefile'", "guarded"),
        ("private_paths = ['none']", "private_paths"),
        ("allow_read = ['/']", "allow_read"),
        (f"allow_read = ['/srv/../{SECRET}']", "allow_read"),
        (f"claude_config_dir = '{SECRET}'", "claude_config_dir"),
        ("programs = 'claude'", "programs"),
        ("limits = 3", "limits"),
        ("agents = []", "agents"),
        (f"[programs]\nclaude = '{SECRET}'", "programs.claude"),
        (f"[programs]\nnode = '/work/shop/{SECRET}'", "programs.node"),
        (f"[lead]\nmodel = '{SECRET}'", "lead.model"),
        (f"[git]\nname = '<{SECRET}>'", "git.name"),
        ("[programs]\nnode = '//work/shop/node'", "programs.node"),
        ("[programs]\nnode = '~/node'", "programs.node"),
        ("[git]\nname = ',;'", "git.name"),
        (f"[git]\nemail = '{SECRET}'", "git.email"),
        ("[limits]\nsessions = 0", "limits.sessions"),
        ("[limits]\nsessions = true", "limits.sessions"),
        ("[quota]\nstop_from = 101", "quota.stop_from"),
        ("[quota]\nstop_form = 80", "quota.stop_form"),
    ],
)
def test_a_wrong_value_is_named_by_its_key_and_line_never_by_itself(line, key):
    checked = check(f"{NEEDED}{line}\n")
    assert [(p.key, p.line) for p in checked.problems] == [(key, 4 if "\n" in line else 3)]
    assert SECRET not in repr(checked)


def test_all_that_is_wrong_is_said_at_once():
    assert problems("chek = 'npm test'\nsandbox = 1\n") == [
        ("chek", 1),
        ("sandbox", 2),
    ]


def test_a_repository_that_is_left_out_is_made_and_an_empty_name_is_a_mistake():
    made = check("check = 'npm test'\nsetup = 'npm ci --ignore-scripts'")
    assert (made.configuration.repository, made.configuration.base_branch) == (None, "main")
    assert [s.key for s in made.suggestions] == ["repository"]
    assert problems('repository = ""\n') == [("repository", 1)]
    assert problems('repository = "~/.orylunex-workspaces/3/repository"\n') == [("repository", 1)]


def test_a_misspelled_key_gets_the_nearest_name():
    messages = {p.key: p.text for p in check(NEEDED + "chek = 'x'\nxyzzy = 1\n[limits]\nsesions = 2").problems}
    assert messages["chek"].endswith("did you mean check?") and messages["limits.sesions"].endswith("sessions?")
    assert messages["xyzzy"] == "There is no such key"


def test_a_key_that_is_a_text_of_its_own_is_not_repeated():
    checked = check(f'{NEEDED}"{SECRET} is my password" = 1\n')
    assert [p.key for p in checked.problems] == [None] and SECRET not in repr(checked)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("repository = ", 1),
        (f'a = 1\nb = "{SECRET}\n', 2),
        ("a = 1\na = 2", 2),
        ("a = 1\na = 2\nb = 3", 2),
        (SECRET, 1),
        (f"a = {{ {SECRET} = 1, {SECRET} = 2 }}", 1),
        (f'["{SECRET} (at line 9, column 9)"]\n' * 2, 2),
        (f"""['"{SECRET}']\n""" * 2, 2),
    ],
)
def test_broken_toml_says_where_and_repeats_nothing(text, line):
    checked = check(text)
    assert [p.line for p in checked.problems] == [line] and checked.problems[0].text.startswith("This is not TOML")
    assert SECRET not in repr(checked)


@pytest.mark.parametrize("text", ["a = " + "[" * 5000, "a = " + "9" * 5000, "a = '\ud800'", "x" * (MAX_TEXT + 1)])
def test_a_text_nobody_wrote_by_hand_is_refused_too(text):
    assert len(check(text).problems) == 1


@pytest.mark.parametrize("line", ["x" + ".a" * 700 + " = 1", "[x" + ".a" * 700 + "]"])
def test_keys_nested_very_deep_are_only_unknown(line):
    assert [p.key for p in check(NEEDED + line).problems] == ["x"]


@pytest.mark.parametrize(
    "text", [f'repository = "{"@" * 49_000}"', f"private_paths = {['/a'] * 6000}\nallow_read = {['/b'] * 2000}"]
)
def test_no_text_keeps_the_server_busy(text):
    started = time.monotonic()
    assert check(text).problems
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("line", ["limits.sessions = 0", '["limits"]\nsessions = 0', "[ 'limits' ]\nsessions = 0"])
def test_a_key_has_its_line_however_it_is_written(line):
    assert problems(NEEDED + line) == [("limits.sessions", 3 + line.count("\n"))]


def test_no_line_is_named_when_a_text_over_several_lines_could_mislead():
    text = f"{NEEDED}allowed_tools = ['''\ncheck = 1\n''']\ncheck = 1\n"
    assert ("check", None) in problems(text)


INSIDE = ["/srv/orylunex/orylunex.db", "~/.ssh/id_rsa", "~/.claude/projects", "~/.orylunex-workspaces/3"]


@pytest.mark.parametrize(
    "opened",
    ["~", "/users/lan", "~/.claude-work", "/users/lan/notes", "/srv", "//srv", "//srv//orylunex", *PRIVATE, *INSIDE],
)
def test_nothing_private_is_opened(monkeypatch, opened):
    monkeypatch.setenv("HOME", "/users/lan")
    more = f"claude_config_dir = '~/.claude-work'\nprivate_paths = ['~/notes']\nallow_read = ['/opt', '{opened}']\n"
    checked = check(NEEDED + more, ["/srv/orylunex"])
    assert [p.key for p in checked.problems] == ["allow_read"] and checked.problems[0].text.startswith("Entry 2")


def test_a_folder_inside_a_private_one_of_the_admin_can_be_opened():
    assert not problems(
        f"{NEEDED}private_paths = ['/work/notes']\nallow_read = ['/work/notes/public', '/srv2']", "/srv"
    )


def test_a_link_opens_nothing_private_either(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "data")
    for opened, data in (("link", "data"), ("data", "link")):
        assert problems(f"{NEEDED}allow_read = ['{tmp_path / opened}']", str(tmp_path / data)) == [("allow_read", 3)]


@pytest.mark.skipif(sys.platform != "darwin", reason="capitals name another folder there")
def test_capitals_are_the_same_folder_on_a_mac():
    assert problems(f"{NEEDED}allow_read = ['/SRV/Orylunex']", "/srv/orylunex") == [("allow_read", 3)]
    assert problems(f"{NEEDED}[programs]\nnode = '/WORK/shop/node'") == [("programs.node", 4)]


def test_no_program_comes_from_where_a_team_works(monkeypatch):
    monkeypatch.setenv("HOME", "/users/lan")
    line = "[programs]\nnode = '/users/lan/.orylunex-workspaces/3/node'"
    assert problems(NEEDED + line) == [("programs.node", 4)]
