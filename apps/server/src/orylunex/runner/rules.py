"""Which files of a repository the owner agrees to before they are used, by their names."""

import os
import unicodedata
from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path

from orylunex.runner.orbitfile import Team
from orylunex.runner.packages import LOCKS, MANIFESTS

STEERING = {"claude.md", "claude.local.md", "agents.md", ".mcp.json"}
INSTALLING = {".npmrc", ".yarnrc", ".pnpmfile.cjs", ".pnpmfile.mjs", "pnpm-workspace.yaml", ".yarnrc.yml"}
WITH_SCRIPTS = {"setup.py", "makefile"}
CI_FILES = {
    *(
        f"{name}.{end}"
        for name in (
            ".gitlab-ci",
            ".travis",
            ".drone",
            ".woodpecker",
            ".cirrus",
            ".appveyor",
            "appveyor",
            "azure-pipelines",
            "bitbucket-pipelines",
            ".pre-commit-config",
            "lefthook",
            ".lefthook",
        )
        for end in ("yml", "yaml")
    ),
    "jenkinsfile",
    ".envrc",
}
CI_FOLDERS = {
    ".github/workflows",
    ".github/actions",
    ".gitea/workflows",
    ".forgejo/workflows",
    ".gitlab",
    ".circleci",
    ".buildkite",
    ".woodpecker",
    ".husky",
    ".githooks",
    ".vscode/tasks.json",
}
"""They run on the owner's machine, or with the secrets of the project, once the owner committed or pushed the work."""
CLAUDE_SETTINGS = (".claude/settings.json", ".claude/settings.local.json")
UNHELD = {
    "apiKeyHelper",
    "awsAuthRefresh",
    "awsCredentialExport",
    "enabledPlugins",
    "env",
    "extraKnownMarketplaces",
    "gcpAuthRefresh",
    "hooks",
    "otelHeadersHelper",
    "sandbox",
    "statusLine",
}
"""What of those settings Claude Code obeys outside the sandbox."""


def is_guarded(path: str, team: Team) -> bool:
    parts = Path(path.casefold()).parts
    names = STEERING | INSTALLING | CI_FILES
    if team.setup_runs_scripts:
        names = names | WITH_SCRIPTS | MANIFESTS | LOCKS
    by_owner = any(parts[: len(g)] == g for g in (Path(g.casefold()).parts for g in team.guarded))
    yarns = {".yarn/releases", ".yarn/plugins"} & {"/".join(pair) for pair in pairwise(parts)}
    return parts[-1] in names or ".claude" in parts or bool(yarns) or is_ci(path) or by_owner


def is_ci(path: str) -> bool:
    parts = Path(path.casefold()).parts
    return parts[-1] in CI_FILES or parts[0] in CI_FOLDERS or "/".join(parts[:2]) in CI_FOLDERS


def with_folders(paths: Iterable[str]) -> set[str]:
    found = set(paths)
    for path in paths:
        folder = os.path.dirname(path)
        while folder and folder not in found:
            found.add(folder)
            folder = os.path.dirname(folder)
    return found


def one_case(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()
