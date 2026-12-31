"""What a session does, one line per tool it uses, for the people who follow it on the web: read from the stream Claude
Code prints. Never the output of a command nor what a file holds; and what looks like a secret is masked before it
leaves this machine."""

import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from orylunex.runner.team import Team

KEPT = 30
MAX_TEXT = 200
_READ = 4000
"""Characters of a command looked at: masked first, then cut."""
# Bounded, and without what comes before the word unless it is needed: an agent writes the text, and a pattern that
# tries every split of a long one would stop the whole runner.
_HIDDEN = "***"
_NAME = r"(?:token|secret|passw(?:or)?d|passphrase|api[_-]?key|access[_-]?key|private[_-]?key|credential)[\w-]{0,40}"
_VALUE = r"(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)"
_SECRETS = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"']+"), rf"\1 {_HIDDEN}"),
    (re.compile(rf"(?i)({_NAME}[\"']?\s{{0,9}}[=:]\s{{0,9}}){_VALUE}"), rf"\1{_HIDDEN}"),
    (re.compile(rf"(?i)((?<![\w-])--?[\w-]{{0,40}}?{_NAME}\s{{1,9}}){_VALUE}"), rf"\1{_HIDDEN}"),
    (re.compile(r"(://[^/\s:@]*:)[^@\s]+@"), rf"\1{_HIDDEN}@"),
    (re.compile(r"\b(?:oryl_|sk-|gh[pousr]_|github_pat_|glpat-|xox[a-z]-|AKIA|eyJ)[\w.-]{8,}"), _HIDDEN),
)
_FILES = {"Read": "Read", "Edit": "Edit", "Write": "Write", "NotebookEdit": "Edit"}
_OURS = "mcp__orylunex__"


class Steps:
    """The last steps of one session, which works with `token`. Its reader's thread writes them, the loop reads them."""

    def __init__(self, team: Team, tree: Path, token: str = "", ended: Callable[[str, bool], None] | None = None):
        """`ended`: told of each step once it ended, and whether it failed; from the thread of the reader."""
        self.changes = 0
        self._ended = ended or (lambda text, failed: None)
        self._found: deque[dict[str, Any]] = deque(maxlen=KEPT)
        self._lock = threading.Lock()
        folders = [(f"{tree}/", ""), (str(tree), "."), (f"{team.repository}/", ""), (f"{Path.home()}/", "~/")]
        self._folders = folders
        known = [team.lead.token, token] + [os.environ.get(name, "") for name in team.env]
        self._known = sorted((v for v in known if len(v) >= 6), key=len, reverse=True)

    def read(self, line: str) -> None:
        """Takes one line of the stream; anything that is not as expected is no step."""
        if '"tool_' not in line:
            return
        try:
            event = json.loads(line)
        except ValueError:
            return
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                self._begin(str(block.get("id")), str(block.get("name")), block.get("input"))
            elif block.get("type") == "tool_result":
                self._end(str(block.get("tool_use_id")), failed=block.get("is_error") is True)

    def _begin(self, use: str, tool: str, given: Any) -> None:
        text = self.shown_text(tool, given if isinstance(given, dict) else {})
        if text:
            with self._lock:
                self._found.append({"use": use, "at": int(time.time()), "state": "running", "text": text})
                self.changes += 1

    def _end(self, use: str, *, failed: bool) -> None:
        with self._lock:
            found = [step for step in self._found if step["use"] == use and step["state"] == "running"]
            for step in found:
                step["state"] = "failed" if failed else "done"
                self.changes += 1
        for step in found:
            self._ended(step["text"], failed)

    def shown_text(self, tool: str, given: dict[str, Any]) -> str:
        """`$ npm test`, `Edit app/db.py`, `Orylunex get_task 12`; empty for what says nothing to a person."""
        if tool == "ToolSearch":
            return ""
        if tool == "Bash":
            return self._clean(f"$ {given.get('command', '')}")
        if tool in _FILES:
            return self._clean(f"{_FILES[tool]} {given.get('file_path') or given.get('notebook_path') or ''}")
        if tool in ("Glob", "Grep"):
            return self._clean(f"{tool} {given.get('pattern', '')} {given.get('path') or ''}")
        if tool.startswith(_OURS):
            task = given.get("id") if isinstance(given.get("id"), int) else ""
            return self._clean(f"Orylunex {tool.removeprefix(_OURS)} {task}")
        return self._clean(tool)

    def _clean(self, text: str) -> str:
        text = text[:_READ]
        for value in self._known:
            text = text.replace(value, _HIDDEN)
        for pattern, instead in _SECRETS:
            text = pattern.sub(instead, text)
        for folder, instead in self._folders:
            text = text.replace(folder, instead)
        text = "".join(c if c.isprintable() else " " for c in text)
        text = " ".join(text.split())
        return text if len(text) <= MAX_TEXT else f"{text[: MAX_TEXT - 1]}…"

    def cut_off(self) -> list[str]:
        """What was under way when the session ended."""
        with self._lock:
            return [step["text"] for step in self._found if step["state"] == "running"]

    def last(self) -> list[dict[str, Any]]:
        """The newest last."""
        with self._lock:
            return [{k: s[k] for k in ("at", "state", "text")} for s in self._found]
