"""The orbit file `orylunex orbit` reads on the owner's machine: a pure function of the machine, the lead and its
token. Every text is written by a JSON encoder, whose strings are TOML's for texts without control characters."""

import json
from collections.abc import Sequence
from datetime import date

from orylunex.launch.models import FileLead, Machine


def text(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def build(machine: Machine, code: str, lead: FileLead, private: Sequence[str], today: date) -> str:
    """`private`: the folders of Orylunex's own data, when it surely runs on the machine the file is for. Without them
    the runner, which is on that machine, asks for them if it finds Orylunex there."""
    kept = ", ".join(text(p) for p in private)
    unknown = "" if private else "# If Orylunex's data is on this machine, name its folder here.\n"
    return f"""\
# The team of {code}, written by Orylunex on {today.isoformat()}.
# It holds the token of the lead, who forms the team: only you may read it.
#   chmod 600 orbit.toml; orylunex orbit
# Keep it in a folder of its own, outside any git repository, and start it there.

project = {text(code)}
server = {text(machine.mcp_url)}
repository = {text(machine.repository)}
base_branch = {text(machine.base_branch)}
# In each new worktree, and when a package was added. It runs outside the sandbox, so without the packages' scripts.
setup = {text(machine.setup)}
check = {text(machine.check_command)}
# The folder of the Claude Code login the sessions use, such as "~/.claude-work"; empty: the usual one.
claude_config_dir = {text(machine.claude_config_dir)}
# What the teammates may run besides git and the check, such as "Bash(node *)" to try their work with it.
allowed_tools = []
# No session reads these: who opens Orylunex's database can approve a plan as you.
{unknown}private_paths = [{kept}]
# Other keys, each with what it is without a line of its own:
# setup_runs_scripts = false   # true lets `setup` be any command, such as "uv sync"; you are then asked about every
#                              # changed manifest, lock file, Makefile and setup.py
# guarded = []                 # more files and folders whose changes wait for your yes, such as those `setup` runs
# sandbox = true               # false: what the sessions run reaches all that you can on this machine
# env = []                     # names of your environment variables that the sessions get
# Folders the commands of the sessions may read outside the repository, such as that of node when it is in your home.
allow_read = []
# Domains they may reach, and whether they may reach this machine's own ports (a test server, a database).
network = []
localhost = false

# The project manager in Orylunex. Its token works for this file only: a newer file stops it.
[lead]
id = {text(lead.public_id)}
token = {text(lead.token)}
model = {text(lead.model)}

[limits]
sessions = 3
unfinished_tasks = 5
minutes = 60
turns = 200
runs_per_task = 20
pm_every_minutes = 60

# Shares of your account's limits, in percent, from which the team slows down and stops: the rest is yours.
[quota]
no_new_work_from = 60
stop_from = 80
week_stop_from = 85
week_ahead = 10
"""
