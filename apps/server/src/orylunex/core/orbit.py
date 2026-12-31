"""What an orbit file may say, whoever reads it: the runner in a terminal (runner/orbitfile.py), or the web app for the
configuration of a project (core/orbit_config.py)."""

import re
from dataclasses import dataclass

MODELS = ("opus", "sonnet", "haiku", "fable")
# What would make a session led astray reach the owner's accounts, beside the private paths of the orbit file.
PRIVATE = (
    "~/.orylunex",
    "~/.ssh",
    "~/.aws",
    "~/.azure",
    "~/.kube",
    "~/.docker",
    "~/.gnupg",
    "~/.netrc",
    "~/.gitconfig",
    "~/.config/git",
    "~/.git-credentials",
    "~/.npmrc",
    "~/.config/gcloud",
    "~/.config/gh",
    "~/.claude",
    "~/.claude.json",
    "~/Library/Keychains",
)
# A key, a token, a base address or another provider: with one, `claude -p` is billed apart from the subscription.
NEVER_PASSED = re.compile(r"(ANTHROPIC_|CLAUDE_CODE_USE_|CLAUDE_CODE_OAUTH|AWS_BEARER|ORYLUNEX_).*")
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TOKEN = re.compile(r"oryl_[A-Za-z0-9_-]+")
DOMAIN = re.compile(r"(\*\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class Limits:
    sessions: int = 3
    unfinished_tasks: int = 5
    minutes: int = 60
    turns: int = 200
    runs_per_task: int = 20
    pm_every_minutes: int = 60


@dataclass(frozen=True)
class QuotaLimits:
    """Shares in percent of the account's windows: the rest is the owner's own use."""

    no_new_work_from: int = 60
    stop_from: int = 80
    week_stop_from: int = 85
    week_ahead: int = 10
