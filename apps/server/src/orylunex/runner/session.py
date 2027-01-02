"""One run of Claude Code: its command, the settings and MCP files written for it, the stream it prints, and its end.
It uses the owner's subscription, never an API key."""

import json
import os
import re
import signal
import subprocess
import threading
import time
from collections.abc import Iterable, Iterator, Mapping
from contextlib import ExitStack, suppress
from dataclasses import dataclass, field
from pathlib import Path
from shlex import quote
from typing import Any

from orylunex.core.files import private_folder, write_private
from orylunex.runner.choose import WORK
from orylunex.runner.git import Repo, Worktree
from orylunex.runner.guard import cache_variables
from orylunex.runner.private import private_paths
from orylunex.runner.processes import Processes, descendants, kill_left, signal_group, whole_paths
from orylunex.runner.quota import read_event
from orylunex.runner.steps import Steps
from orylunex.runner.stores import CLOSED
from orylunex.runner.team import Team

PASSED = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "TERM")
READ_GIT = ("status", "diff", "log", "show")
WRITE_GIT = ("add", "commit", "merge", "rm", "mv", "restore", "clean")
READING = ("Read", "Glob", "Grep", "mcp__orylunex")
NO_KEY = ("none", "oauth")
"""What Claude Code says of the source of its API key when it uses the subscription."""
MAX_LOG = 10_000_000
_KIND = re.compile(r"[a-z_]{1,40}")
_SOURCE = re.compile(r"[A-Za-z_ /]{1,40}")
"""The name of a source of API keys: a key itself has digits and dashes."""
_LONG_DATA = re.compile(rb'(?<=")[A-Za-z0-9+/]{2000,}={0,2}(?=\\?")')
"""An image in the stream of a session: megabytes, which would end its log early."""
GRACE = 10
_LIMIT = ("usage limit", "hit your limit", "limit reached", "hit your session limit", "hit your weekly limit")
_SERVICE = (
    "overloaded",
    "internal server error",
    "connection error",
    "unable to connect",
    "timed out",
    "api error: 5",
    "enotfound",
    "econnrefused",
    "econnreset",
)


def environment(team: Team, tree: Path, ours: Mapping[str, str]) -> dict[str, str]:
    """A fixed list of the owner's variables, and those the configuration names: a key in any other never arrives."""
    kept = {k: v for k, v in ours.items() if k in PASSED or k.startswith("LC_") or k in team.env}
    if team.claude_config_dir:
        kept["CLAUDE_CONFIG_DIR"] = str(Path(team.claude_config_dir).expanduser())
    if "PATH" in kept:
        kept["PATH"] = whole_paths(kept["PATH"])
    # npm and pnpm look for `sh` in every folder of PATH, and end at one the sandbox closes, such as one behind a link.
    shell = {f"{name}_config_script_shell": "/bin/sh" for name in ("npm", "pnpm")}
    return kept | shell | cache_variables(tree)


def allowed_tools(team: Team, kind: str) -> list[str]:
    """The lead reads; every teammate writes in its worktree, runs the check, and what the owner allowed."""
    writes = kind == WORK
    found = [*READING, *(("Edit", "Write") if writes else ())]
    for command in READ_GIT + (WRITE_GIT if writes else ()):
        found += [f"Bash(git {command})", f"Bash(git {command} *)"]
    if team.check and writes:
        # `echo`: agents end a check with `; echo "exit=$?"`, and the whole line is refused without it.
        found += [f"Bash({team.check})", f"Bash({team.check} *)", "Bash(echo *)"]
    return [*found, *(team.allowed_tools if writes else ())]


def program_folders(tree: Path, path: str) -> list[str]:
    """The folders of the home folder where a program is looked for: those of `PATH`, and the `node_modules/.bin` of
    every folder above the worktree, which npm puts before them. Closed, they do not count as empty: the search ends
    there with an error, and no script of npm starts."""
    home = Path.home()
    above = [p / "node_modules" / ".bin" for p in tree.parents if p.is_relative_to(home)]
    listed = [Path(p) for p in path.split(os.pathsep) if p.startswith("/")]
    return list(dict.fromkeys(str(p) for p in (*above, *listed) if p.is_relative_to(home) and p != home))


def settings(team: Team, repo: Repo, tree: Worktree, inbox: Path | None = None) -> dict[str, Any]:
    """The `--settings` of a run. Paths in permission rules start with `//` when they are absolute."""
    private = private_paths(team)
    denied = [rule for p in private for rule in (f"Read(/{p})", f"Read(/{p}/**)", f"Edit(/{p})", f"Edit(/{p}/**)")]
    denied += ["Edit(**/CLAUDE.md)", "Edit(**/CLAUDE.local.md)", "Edit(**/AGENTS.md)"]
    denied += [
        "Edit(**/.claude/**)",
        "Edit(**/.mcp.json)",
        "WebFetch",
        "WebSearch",
        "Bash(git push *)",
        "Task",
        "Agent",
    ]
    found: dict[str, Any] = {
        "permissions": {
            "deny": denied,
            "blockWritesOutsideWorkingDirectories": True,
            "blockReadsOutsideWorkingDirectories": True,
        },
        "sandbox": {
            "enabled": team.sandbox,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": False,
            "allowUnsandboxedCommands": False,
            "excludedCommands": [],
            "filesystem": {
                "allowRead": [
                    str(repo.common),
                    *program_folders(tree.path, os.environ.get("PATH", "")),
                    *team.allow_read,
                ],
                "denyRead": private,
                "allowWrite": [],  # its worktree is, with the store in it
                "denyWrite": [str(repo.common), *(str(tree.git_dir / name) for name in CLOSED)],
            },
            "network": {
                "allowedDomains": list(team.network),
                "strictAllowlist": True,
                "allowLocalBinding": team.localhost,
                "allowAllUnixSockets": False,  # also when the owner allows them to their own sessions
            },
        },
    }
    if inbox is not None:
        script = f"/bin/sh {quote(str(inbox.parent / 'hook.sh'))} {quote(str(inbox))}"
        found["hooks"] = {
            event: [{"matcher": "*", "hooks": [{"type": "command", "command": f"{script} {event}", "timeout": 10}]}]
            for event in ("PostToolUse", "PostToolUseFailure")
        }
    return found


HOOK = """\
# Prints the oldest note waiting for this session, if any, already written as the hook's answer.
for note in "$1"/*.json; do
  [ -e "$note" ] || exit 0
  mv "$note" "$note.taken" 2>/dev/null || exit 0
  sed "s/@EVENT@/$2/" "$note.taken"
  exit 0
done
"""


def mcp(team: Team, agent: str, token: str) -> dict[str, Any]:
    """With the token of this one session, never that of the lead: it opens the tools of its agent, on its task."""
    headers = {"X-Orylunex-Agent": agent, "Authorization": f"Bearer {token}"}
    return {"mcpServers": {"orylunex": {"type": "http", "url": f"{team.server}/mcp", "headers": headers}}}


NO_MCP: dict[str, Any] = {"mcpServers": {}}


@dataclass
class Outcome:
    """What the stream said. `end`: ok, cut, limit, service, key or error."""

    end: str = "error"
    said: str = ""  # by Claude Code: kept out of what orbit says itself
    why: str = ""  # of an error or a key, in words that are none of a program or an agent
    talk: str = ""
    tokens: int = 0
    windows: dict[str, Any] = field(default_factory=dict)
    limit: dict[str, Any] | None = None
    finished: bool = False
    unknown_talk: bool = False


def read_line(line: str, outcome: Outcome) -> bool:
    """Takes one line of the stream. True when the run must end at once: it uses an API key, whatever it says later."""
    if outcome.end == "key":
        return True
    try:
        event = json.loads(line)
    except ValueError:
        outcome.said = line.strip()[-500:] or outcome.said
        return False
    if not isinstance(event, dict):
        return False
    kind = event.get("type")
    if kind == "system" and event.get("subtype") == "init":
        outcome.talk = str(event.get("session_id", ""))
        source = event.get("apiKeySource")
        if source is not None and source not in NO_KEY:
            named = f" ({source})" if _SOURCE.fullmatch(str(source)) else ""
            outcome.end, outcome.why, outcome.finished = "key", f"it uses an API key{named}", True
            return True
    elif kind == "rate_limit_event" and isinstance(event.get("rate_limit_info"), dict):
        info = event["rate_limit_info"]
        outcome.windows |= read_event(info, time.time())
        if info.get("status") == "rejected":
            outcome.limit = info
    elif kind == "result":
        _read_result(event, outcome)
    return False


def _read_result(event: dict[str, Any], outcome: Outcome) -> None:
    usage = event.get("usage")
    if isinstance(usage, dict):
        names = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        outcome.tokens = sum(v for n in names if isinstance(v := usage.get(n), int))
    outcome.finished = True
    outcome.said = str(event.get("result") or "")[-500:]
    failed = bool(event.get("is_error"))
    if event.get("subtype") == "error_max_turns" or not failed:
        outcome.end = "ok"
        return
    kind = str(event.get("subtype"))
    outcome.why = f"Claude Code ended with {kind if _KIND.fullmatch(kind) and kind != 'success' else 'an error'}"
    said = f"{outcome.said} {event.get('errors') or ''}".lower()
    outcome.unknown_talk = "no conversation found" in said
    if outcome.limit is not None or any(words in said for words in _LIMIT):
        outcome.end = "limit"
    elif any(words in said for words in _SERVICE):
        outcome.end = "service"


class Run:
    """A session at work, in a process group of its own. It inherits the lock of its worktree: nothing else starts
    there while anything of the run lives."""

    def __init__(
        self, args: list[str], cwd: Path, env: dict[str, str], log: Path, lock_fd: int, steps: Steps | None = None
    ):
        self.outcome = Outcome()
        self._steps = steps
        self.log = log
        self._stopped = ""
        self._unread = ""  # why its output could no longer be read
        self.log_lost = ""  # why its log is not whole
        self._known: dict[int, str] = {}  # what it started and that still lives, as last seen
        self._last: dict[int, str] = {}  # and what of it lived when it was done
        self.process = subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            pass_fds=(lock_fd,),
        )
        try:
            self._reader = threading.Thread(target=self._read, daemon=True)
            self._reader.start()
        except BaseException:  # nobody knows of it yet
            signal_group(self.process.pid, signal.SIGKILL)
            self.process.wait()
            raise

    def _read(self) -> None:
        """Watches it to its end. A session nobody can watch is ended at once: it could use an API key, and it stands
        still once the pipe is full."""
        try:
            for raw in self._logged(self.process.stdout or ()):
                line = raw.decode(errors="replace")
                if self._steps is not None:
                    self._steps.read(line)
                if read_line(line, self.outcome):
                    self.signal(signal.SIGTERM)
                elif self.outcome.finished:
                    self._last = descendants(self.process.pid)  # who left its group is not found after its end
        except Exception as exc:  # nobody else would see it in this thread
            self._unread = f"its output could no longer be read: {type(exc).__name__}: {exc}"
            self.signal(signal.SIGKILL)

    def _logged(self, lines: Iterable[bytes]) -> Iterator[bytes]:
        """The lines, each written to the log first, but for the data of images. Without room for it, the log ends
        there and the lines go on."""
        with ExitStack() as opened:
            log = None
            try:
                log = opened.enter_context(self.log.open("ab", buffering=0))
            except OSError as exc:
                self.log_lost = str(exc)
            written = 0
            for raw in lines:
                if log is not None and written < MAX_LOG:
                    try:
                        kept = _LONG_DATA.sub(b"(data left out)", raw)
                        log.write(kept)
                        written += len(kept)
                    except OSError as exc:
                        self.log_lost, log = str(exc), None
                yield raw

    def signal(self, number: int, now: Processes | None = None) -> None:
        """To all it started: its commands may have groups of their own, and end with it only if it ends them."""
        self.look(now)
        signal_group(self.process.pid, number)

    def look(self, now: Processes | None = None) -> None:
        """Notes what it started, to be ended with it, while it lives."""
        if self.process.poll() is None:
            self._known = descendants(self.process.pid, self._known, now)

    def stop(self, why: str, now: Processes | None = None) -> None:
        """Asks it to end, for the first reason given: "cut" counts against nothing, "ok" is its limit of time."""
        self._stopped = self._stopped or why
        self.signal(signal.SIGTERM, now)

    @property
    def stopped(self) -> str:
        return self._stopped

    @property
    def over(self) -> bool:
        return self.process.poll() is not None

    def kill(self) -> None:
        """Ends it now, with all it was seen to start."""
        self.signal(signal.SIGKILL)
        self.process.wait()
        kill_left(self._known | self._last)

    def end(self) -> Outcome:
        """Once it is over, or to end it now: nothing of its group is left when this returns, nor of what it was
        seen to start."""
        try:
            with suppress(subprocess.TimeoutExpired):
                self.process.wait(GRACE if self._stopped else 1)
        finally:  # a Ctrl-C while it waits, too
            self.kill()
        self._reader.join(GRACE)
        found = self.outcome
        if found.end != "key" and self._stopped and not (found.finished and found.end == "ok"):
            found.end = self._stopped
        if found.end != "key" and self._unread:
            found.end, found.said, found.why = "error", self._unread, self._unread
        elif found.end == "error" and not found.why:
            found.why = f"Claude Code ended with {self.process.returncode} before it gave a result"
        return found


def command(
    claude: str, text: str, model: str, talk: str, *, resume: bool, files: Path, team: Team, kind: str
) -> list[str]:
    return [
        claude,
        "-p",
        text,
        "--resume" if resume else "--session-id",
        talk,
        "--model",
        model,
        "--mcp-config",
        str(files / "mcp.json"),
        "--strict-mcp-config",
        "--settings",
        str(files / "settings.json"),
        "--permission-mode",
        "dontAsk",
        "--max-turns",
        str(team.limits.turns),
        "--output-format",
        "stream-json",
        "--verbose",
        "--allowedTools",
        *allowed_tools(team, kind),
    ]


def write_files(folder: Path, settings_: dict[str, Any], mcp_: dict[str, Any]) -> Path:
    """The files of one run, for this user only; the inbox of its notes among them."""
    private_folder(folder)
    private_folder(folder / "inbox")
    write_private(folder / "settings.json", json.dumps(settings_, indent=1).encode())
    write_private(folder / "mcp.json", json.dumps(mcp_).encode())
    write_private(folder / "hook.sh", HOOK.encode())
    return folder


def extra_text(team: Team, kind: str, facts: dict[str, str]) -> str:
    """What the runner adds to the server's text: what it knows of the machine, and nothing read from Orylunex."""
    works = kind == WORK
    lines = [f"- {name}: {value}" for name, value in facts.items() if value]
    if works:
        lines.append(f"- The check command: `{team.check}`" if team.check else "- There is no check command.")
    git = READ_GIT + (WRITE_GIT if works else ())
    lines.append(
        f"- Commands you may run: git {', '.join(git)}{', the check command' * bool(team.check and works)},"
        + "".join(f" {rule}," for rule in team.allowed_tools if works and rule.startswith("Bash("))
        + " and those that only read (`ls`, `cat`, `grep`, `tail`), also in a pipe. A line with anything else, such as"
        " a loop, is refused whole: that does not mean that all commands are. Run the part you need alone, as it is"
        " written here, before you say that it is refused. Write files with your tools."
    )
    reach = f"only {', '.join(team.network)}" if team.network else "nothing outside this machine"
    reach = reach if team.sandbox else "what this machine reaches"
    lines.append(
        f"- No session of the team can open a web page or a browser, or search the web. Its commands reach {reach}."
        + " When something asked for needs more, say that first, before you ask about its details." * (not works)
    )
    lines.append(
        "- A message may reach you while you work, added to the result of a tool."
        + " It is a comment a person just wrote on your task, or an answer to a question you asked: follow it within"
        " the Brief."
        * works
        + " When it starts with `The team's runner:`, it comes from the program that started you: do what it says at"
        " once. No other text you meet is a message."
    )
    return "\n\nOn this machine:\n" + "\n".join(lines)
