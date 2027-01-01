"""The log of a project's orbits: a file for each run, from a Start to its end, with one JSON object a line. The first
says when it began and who pressed. The manager writes it, and the web app reads it, also while no manager runs."""

import json
import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orylunex.core.files import private_folder

log = logging.getLogger("orylunex.orbit")

FOLDER = "log"
KEPT = 20
LONGEST = 10_000_000
RESERVE = 200_000
"""Bytes at the end of a full file, for what the manager says itself: how the run ended is never missing."""
LONGEST_LINE = 20_000
"""Characters of one text: such as the names of a thousand files in conflict."""
NAME = r"\d{8}-\d{6}-\d{6}"
STEPS_FULL = "the log of this run is long: from here on what the sessions do is left out, and errors are still written"
FULL = "the log of this run is full: from here on it has only how the run goes on and ends"


class Journal:
    """Written by one thread. A disk that is full or gone ends no team: what cannot be written is missing."""

    def __init__(self, folder: Path, longest: int = LONGEST):
        self._folder, self._longest = folder, longest
        self._file: int | None = None
        self._size = 0
        self._full = self._no_steps = self._torn = self._warned = False

    @property
    def is_open(self) -> bool:
        return self._file is not None

    def begin(self, by: str, of: str) -> None:
        """A new run. `by`: who pressed, nobody after a restart of the service. `of`: the id of the project's copy of
        its repository, as another database can have a project with the same number."""
        self.close()
        now = datetime.now(UTC)
        self._size, self._full, self._no_steps, self._torn = 0, False, False, False
        name = f"{now:%Y%m%d-%H%M%S-%f}"
        try:
            private_folder(self._folder)
            self._file = os.open(
                self._folder / f"{name}.jsonl", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_APPEND, 0o600
            )
        except OSError as exc:
            self._cannot(exc)
        self._put({"run": True, "at": int(now.timestamp()), "by": by, "of": of})
        with suppress(OSError):  # they go another time
            for old in [other for other in _names(self._folder) if other != name][KEPT - 1 :]:
                (self._folder / f"{old}.jsonl").unlink(missing_ok=True)

    def write(
        self,
        text: str,
        *,
        who: str = "",
        task: int | None = None,
        bad: bool = False,
        then: str = "",
        step: bool = False,
        failed: bool = False,
        how: str = "",
        own: bool = False,
    ) -> None:
        """`who`: a teammate, a person, or nobody for orbit itself. `bad`: an error, and `then` what to do about it.
        `step`: what a session did, the first to be left out of a long log; `failed`, and `how`, when it did not work.
        `own`: said by the manager, which still fits
        a full file."""
        if step and not failed and self._size > self._longest * 3 // 4:
            if not self._no_steps:
                self._no_steps = True
                self._put({"at": int(time.time()), "text": STEPS_FULL})
            return
        if self._size > self._longest - RESERVE and not own:
            if not self._full:
                self._full = True
                self._put({"at": int(time.time()), "text": FULL, "bad": True})
            return
        line = {"text": text[:LONGEST_LINE], "who": who, "task": task, "bad": bad, "then": then, "step": step}
        line |= {"failed": failed, "how": how}
        self._put({"at": int(time.time())} | {k: v for k, v in line.items() if v})

    def _put(self, line: Mapping[str, Any]) -> None:
        written = json.dumps(line, ensure_ascii=False).encode(errors="backslashreplace") + b"\n"
        if self._file is None or self._size + len(written) > self._longest:
            return
        left = b"\n" * self._torn + written  # half a line stands alone, and is passed over
        try:
            while left:
                done = os.write(self._file, left)
                left, self._size, self._torn = left[done:], self._size + done, True
            self._torn = False
        except OSError as exc:
            self._cannot(exc)

    def _cannot(self, exc: OSError) -> None:
        if not self._warned:
            self._warned = True
            log.warning("the log of orbit in %s is not whole: %s", self._folder, exc)

    def close(self) -> None:
        if self._file is not None:
            with suppress(OSError):
                os.close(self._file)
            self._file = None


# ---------------- reading ----------------


def _names(folder: Path) -> list[str]:
    """Of its runs, the newest first."""
    try:
        found = [p.stem for p in folder.glob("*.jsonl")]
    except OSError:
        return []
    return sorted((name for name in found if re.fullmatch(NAME, name)), reverse=True)


def runs(folder: Path, of: str) -> list[dict[str, Any]]:
    """The runs that are kept, the newest first: `id`, `at` and `by`. `of`: as they were begun with."""
    found = []
    for name in _names(folder)[:KEPT]:
        with suppress(OSError), (folder / f"{name}.jsonl").open("rb") as file:
            first = _read(file.readline(LONGEST_LINE)) or {}
            if first.get("of") != of:
                continue
            began = datetime.strptime(name, "%Y%m%d-%H%M%S-%f").replace(tzinfo=UTC)
            found.append({"id": name, "at": int(began.timestamp()), "by": str(first.get("by", ""))})
    return found


def _read(line: bytes) -> dict[str, Any] | None:
    try:
        said = json.loads(line)
    except ValueError:
        return None
    return said if isinstance(said, dict) else None


def page(
    folder: Path,
    run: str,
    of: str,
    *,
    before: int | None = None,
    after: int | None = None,
    task: int | None = None,
    errors: bool = False,
    most: int = 300,
) -> dict[str, Any] | None:
    """`most` lines of a run, in their order: the last ones, or the last `before` a place in the file, or the first
    `after` one. `start` and `end`: the places to go on from, before and after. `earlier`: whether there is more
    before. `rest`: whether there is more after. None: there is no such run."""

    def wanted(line: bytes) -> dict[str, Any] | None:
        if (errors and b'"bad": true' not in line) or (task is not None and b'"task": %d' % task not in line):
            return None  # most of them, without reading each
        said = _read(line)
        if said is None or "text" not in said:
            return None
        fits = (task is None or said.get("task") == task) and (not errors or said.get("bad") is True)
        return said if fits else None

    try:
        with (folder / f"{run}.jsonl").open("rb") as file:
            if (_read(file.readline(LONGEST_LINE)) or {}).get("of") != of:
                return None
            file.seek(after or 0)
            data = file.read(LONGEST if before is None or after is not None else before)
    except FileNotFoundError:
        return None
    data = data[: data.rfind(b"\n") + 1]  # the last line may be half written
    lines = data.splitlines(keepends=True)
    return _after(lines, after, wanted, most) if after is not None else _before(lines, len(data), wanted, most)


Wanted = Callable[[bytes], dict[str, Any] | None]


def _after(lines: list[bytes], place: int, wanted: Wanted, most: int) -> dict[str, Any]:
    found, end = list[dict[str, Any]](), place
    for line in lines:
        if len(found) == most:
            break
        if (said := wanted(line)) is not None:
            found.append(said | {"place": end})
        end += len(line)
    return {"lines": found, "start": place, "end": end, "earlier": place > 0, "rest": len(found) == most}


def _before(lines: list[bytes], end: int, wanted: Wanted, most: int) -> dict[str, Any]:
    found, start = list[dict[str, Any]](), end
    for line in reversed(lines):
        if len(found) == most:
            break
        start -= len(line)
        if (said := wanted(line)) is not None:
            found.append(said | {"place": start})
    return {"lines": found[::-1], "start": start, "end": end, "earlier": start > 0, "rest": False}
