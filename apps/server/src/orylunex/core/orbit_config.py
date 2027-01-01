"""The configuration of a project's orbit, as an admin writes it on the web: the text of `orbit.toml`, checked before it
is stored. Every problem is found at once, and none repeats a value: a password can be in any of them."""

import os.path
import re
import sys
import tomllib
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, fields
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from orylunex.core.errors import InvalidError
from orylunex.core.machine import (
    clean_branch,
    clean_check_command,
    clean_config_dir,
    clean_repository,
    clean_setup,
    one_command,
)
from orylunex.core.orbit import DOMAIN, MODELS, NEVER_PASSED, PRIVATE, TOKEN, VARIABLE, Limits, QuotaLimits

MAX_TEXT = 50_000
MAX_NAME = 100
MAX_ENTRIES = 200
EXAMPLE = """\
# The folder of your repository on this machine, and the branch the team starts from.
# Without code yet, leave it out: orbit then makes an empty repository in a folder of its own.
# repository = "/Users/me/code/shop"
base_branch = "main"

# How the team tests its work, and what installs the packages in each new folder.
check = "npm test"
setup = "npm install --ignore-scripts"

# The folder of your Claude Code login. Left out: ~/.claude
# claude_config_dir = "~/.claude-work"

# The name on the commits of the team.
# [git]
# name = "Shop team"
# email = "team@shop.example"

# The project manager's model: opus, sonnet, haiku or fable.
# [lead]
# model = "opus"
"""
WORKSPACES = "~/.orylunex-workspaces"
_KNOWN_ALREADY = "Orylunex knows it already: delete this line"
_NOT_PASSED_EITHER = ("CLAUDE_CONFIG_DIR", "NODE_OPTIONS")
_KEY = r"(?:[\"']([A-Za-z0-9_-]+)[\"']|([A-Za-z0-9_.-]+))"  # in quotes, a dot is part of the name
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_TYPES = {
    str: 'a text in quotes, such as "main"',
    bool: "true or false",
    int: "a whole number",
    list: "a list of texts",
}


@dataclass(frozen=True)
class Problem:
    """`line` and `key` where they are known."""

    text: str
    key: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class Programs:
    """Absolute paths; empty: found by the machine."""

    claude: str = ""
    git: str = ""
    node: str = ""


@dataclass(frozen=True)
class Author:
    """Of the team's commits. Never the user's own."""

    name: str = "Orylunex"
    email: str = "orbit@orylunex.invalid"


@dataclass(frozen=True)
class Configuration:
    repository: Path | None = None  # None: orbit makes one
    base_branch: str = "main"
    setup: tuple[str, ...] = ()
    setup_runs_scripts: bool = False
    check: str = ""
    allowed_tools: tuple[str, ...] = ()
    claude_config_dir: str = ""
    private_paths: tuple[str, ...] = ()
    guarded: tuple[str, ...] = ()
    sandbox: bool = True
    network: tuple[str, ...] = ()
    localhost: bool = False
    allow_read: tuple[str, ...] = ()
    env: tuple[str, ...] = ()
    lead_model: str = "opus"
    programs: Programs = Programs()
    author: Author = Author()
    limits: Limits = field(default_factory=Limits)
    quota: QuotaLimits = field(default_factory=QuotaLimits)


_KEYS = [f.name for f in fields(Configuration) if f.name not in ("lead_model", "author")] + ["lead", "git"]


@dataclass(frozen=True)
class Checked:
    """`configuration` is None when there is a problem. The suggestions stop nothing."""

    configuration: Configuration | None
    problems: tuple[Problem, ...] = ()
    suggestions: tuple[Problem, ...] = ()


def check(text: str, data_folders: Sequence[str] = ()) -> Checked:
    """`data_folders`: where Orylunex keeps its data, which no session may read."""
    if len(text) > MAX_TEXT:
        return Checked(None, (Problem(f"The configuration has at most {MAX_TEXT} characters"),))
    if found := TOKEN.search(text):  # before anything reads it: also in a comment, or in TOML that is broken
        return Checked(None, (_token(text.count("\n", 0, found.start()) + 1),))
    try:
        text.encode()
        table = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return Checked(None, (_broken(exc, text),))
    except (RecursionError, ValueError):  # nested very deep, a number of thousands of digits, half a character
        return Checked(None, (Problem("This is not TOML that can be read"),))
    if _holds_token(table):  # written with escapes
        return Checked(None, (_token(None),))
    return _Reader(text, table, data_folders).read()


def _token(line: int | None) -> Problem:
    return Problem("This holds an Orylunex token. Orylunex needs none here: delete the line", line=line)


def _holds_token(value: Any) -> bool:
    left = [value]  # no recursion: a key such as a.a.a can nest deeper than Python goes
    while left:
        part = left.pop()
        if isinstance(part, dict):
            left += [*part.keys(), *part.values()]
        elif isinstance(part, list):
            left += part
        elif isinstance(part, str) and TOKEN.search(part):
            return True
    return False


def _broken(exc: tomllib.TOMLDecodeError, text: str) -> Problem:
    """Where, and what the parser says of it, unless it quotes something of the text."""
    said, _, _ = str(exc).partition(" (at ")
    if re.search("['\"]", said) and not said.startswith("Expected "):  # what is expected are signs, such as '='
        said = "Something here is not as TOML has it"
    at = re.search(r"\(at line (\d+), column (\d+)\)$", str(exc))
    where = f" (column {at[2]})" if at else ""
    line = int(at[1]) if at else text.rstrip().count("\n") + 1  # "at end of document"
    return Problem(f"This is not TOML: {said[:1].lower()}{said[1:]}{where}", line=line)


def _lines(text: str) -> dict[str, int]:
    """The line of each key, such as `limits.sessions`. None at all with a text over several lines, where what looks
    like a key can be part of it."""
    if '"""' in text or "'''" in text:
        return {}
    found: dict[str, int] = {}
    table = ""
    for number, line in enumerate(text.split("\n"), 1):
        if head := re.match(rf"\s*\[\s*{_KEY}\s*\]", line):
            name = head[1] or head[2]
            table = f"{name}."
            found.setdefault(name, number)
        elif named := re.match(rf"\s*{_KEY}\s*=", line):
            found.setdefault(table + (named[1] or named[2]), number)
    return found


def _in_order(notes: list[Problem]) -> tuple[Problem, ...]:
    return tuple(sorted(notes, key=lambda note: note.line or 0))


class _Reader:
    """Reads one table of TOML, and goes on after a problem."""

    def __init__(self, text: str, table: dict[str, Any], data_folders: Sequence[str]):
        self._table, self._data = table, data_folders
        self._lines = _lines(text)
        self._problems: list[Problem] = []
        self._suggestions: list[Problem] = []

    def read(self) -> Checked:
        for key in ("project", "server"):
            if self._table.pop(key, None) is not None:
                self._wrong(key, _KNOWN_ALREADY)
        if self._table.pop("agents", None) is not None:
            self._wrong("agents", "The project manager forms the team now: delete this part")
        scripts = self._take("setup_runs_scripts", bool, False)
        no_setup: tuple[str, ...] = ()
        made = Configuration(
            repository=self._repository(),
            base_branch=self._cleaned("base_branch", clean_branch, Configuration.base_branch),
            setup_runs_scripts=scripts,
            setup=self._cleaned("setup", lambda text: clean_setup(text, scripts), no_setup),
            check=self._cleaned("check", _check_command, ""),
            claude_config_dir=self._cleaned("claude_config_dir", clean_config_dir, ""),
            allowed_tools=self._texts("allowed_tools"),
            guarded=self._each("guarded", _inside, "is not a file or folder inside the repository"),
            network=self._each("network", DOMAIN.fullmatch, "is not a domain, such as registry.npmjs.org"),
            env=self._each("env", _passed, "is not a variable that a session may get"),
            private_paths=self._folders("private_paths"),
            allow_read=self._folders("allow_read"),
            sandbox=self._take("sandbox", bool, True),
            localhost=self._take("localhost", bool, False),
            programs=self._programs(),
            lead_model=self._lead(),
            author=self._author(),
            limits=self._numbers("limits", Limits, 1000),
            quota=self._numbers("quota", QuotaLimits, 100),
        )
        self._nothing_left(self._table, "", _KEYS)
        self._opens_nothing_private(made)
        self._programs_outside(made)
        if self._problems:
            return Checked(None, _in_order(self._problems))
        self._suggest(made)
        return Checked(made, suggestions=_in_order(self._suggestions))

    def _wrong(self, key: str, message: str) -> None:
        self._problems.append(Problem(message, key, self._lines.get(key)))

    # ---------------- one key ----------------

    def _take[T](self, key: str, kind: type[T], default: T) -> T:
        """The value of `key`, such as `lead.model`, taken out of its table; the default when left out or wrong."""
        *path, name = key.split(".")
        table = self._table
        for part in path:
            table = table[part]
        if name not in table:
            return default
        value = table.pop(name)
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            self._wrong(key, f"This is {_TYPES[kind]}")
            return default
        return value

    def _cleaned[T](self, key: str, clean: Callable[[str], T], default: T) -> T:
        """`clean` says what is wrong without the value (core/machine.py)."""
        text = self._take(key, str, "")
        try:
            return clean(text) if text else default
        except InvalidError as exc:
            self._wrong(key, str(exc))
            return default

    def _repository(self) -> Path | None:
        """Empty is not left out: a folder was to be named there."""
        if self._table.get("repository") == "":
            del self._table["repository"]
            self._wrong("repository", "This is empty: name a folder, or delete the line and orbit makes a repository")
        found = self._cleaned("repository", _repository, "")
        if found and within(places(found), places(WORKSPACES)):
            self._wrong("repository", "This is orbit's own folder: to work on with the code there, delete the line")
        return Path(found) if found else None

    def _texts(self, key: str) -> tuple[str, ...]:
        found = self._take(key, list, [])
        if len(found) > MAX_ENTRIES:
            self._wrong(key, f"This has at most {MAX_ENTRIES} entries")
            return ()
        if any(not isinstance(v, str) or not v.strip() or _CONTROL.search(v) for v in found):
            self._wrong(key, 'This is a list of texts, such as ["one", "two"]')
            return ()
        return tuple(v.strip() for v in found)

    def _each(self, key: str, right: Callable[[str], object], wrong: str) -> tuple[str, ...]:
        found = self._texts(key)
        for number, text in enumerate(found, 1):
            if not right(text):
                self._wrong(key, f"Entry {number} {wrong}")
        return found

    def _folders(self, key: str) -> tuple[str, ...]:
        found = self._each(
            key, _absolute, "is not an absolute folder: it starts with / or ~/, and has no . or .. in it"
        )
        return tuple(str(Path(p).expanduser()) for p in found if _absolute(p))

    # ---------------- tables ----------------

    def _open(self, key: str) -> bool:
        """Whether there is such a table to read."""
        if key not in self._table:
            return False
        if isinstance(self._table[key], dict):
            return True
        del self._table[key]
        self._wrong(key, f"This is a part of its own: write [{key}] on a line, and its keys below")
        return False

    def _close(self, key: str, known: Sequence[str]) -> None:
        self._nothing_left(self._table.pop(key), f"{key}.", known)

    def _nothing_left(self, table: dict[str, Any], where: str, known: Sequence[str]) -> None:
        for name in table:
            shown = name if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name) else None
            near = get_close_matches(name, known, 1)
            hint = f": did you mean {near[0]}?" if near else ""
            message = f"There is no such key{hint}"
            self._problems.append(Problem(message, shown and where + shown, self._lines.get(where + name)))

    def _programs(self) -> Programs:
        names = [f.name for f in fields(Programs)]
        if not self._open("programs"):
            return Programs()
        found = {name: self._cleaned(f"programs.{name}", _program, "") for name in names}
        self._close("programs", names)
        return Programs(**found)

    def _lead(self) -> str:
        default = Configuration.lead_model
        if not self._open("lead"):
            return default
        for name in ("id", "token"):
            if self._table["lead"].pop(name, None) is not None:
                self._wrong(f"lead.{name}", _KNOWN_ALREADY)
        model = self._take("lead.model", str, default)
        if model not in MODELS:
            self._wrong("lead.model", f"This is one of {', '.join(MODELS)}")
        self._close("lead", ["model"])
        return model

    def _author(self) -> Author:
        if not self._open("git"):
            return Author()
        name = self._cleaned("git.name", _author_name, Author.name)
        email = self._cleaned("git.email", _author_email, Author.email)
        self._close("git", ["name", "email"])
        return Author(name, email)

    def _numbers[N: (Limits, QuotaLimits)](self, key: str, kind: type[N], most: int) -> N:
        if not self._open(key):
            return kind()
        names = [f.name for f in fields(kind)]
        given = {name: self._take(f"{key}.{name}", int, 1) for name in names if name in self._table[key]}
        for name, value in given.items():
            if not 1 <= value <= most:
                self._wrong(f"{key}.{name}", f"This is a number from 1 to {most}")
        self._close(key, names)
        return kind(**given)

    # ---------------- what goes together ----------------

    def _opens_nothing_private(self, made: Configuration) -> None:
        repository = str(made.repository or "")
        listed = (*PRIVATE, WORKSPACES, made.claude_config_dir, *self._data, repository)
        always = [places(p) for p in listed if p]
        added = [places(p) for p in made.private_paths]  # a folder inside one of these may be opened by its name
        for number, folder in enumerate(made.allow_read, 1):
            opened = places(folder)
            if any(within(p, opened) for p in (*always, *added)) or any(within(opened, p) for p in always):
                self._wrong(
                    "allow_read",
                    f"Entry {number} would open something private, such as a login or Orylunex's own data: leave it"
                    " out",
                )

    def _programs_outside(self, made: Configuration) -> None:
        changed = [places(WORKSPACES)]
        if made.repository is not None:
            changed.append(places(str(made.repository)))
        for name in (f.name for f in fields(Programs)):
            path = getattr(made.programs, name)
            if path and any(within(places(path), folder) for folder in changed):
                self._wrong(f"programs.{name}", "This is in a folder that the team changes: name one outside")

    def _suggest(self, made: Configuration) -> None:
        said = {
            "repository": (
                made.repository is None,
                "Left out, orbit makes an empty repository itself, and merges each milestone you approve into it.",
            ),
            "check": (not made.check, "Left out, the team cannot run your tests."),
            "setup": (not made.setup, "Left out, no packages are installed for the team."),
            "setup_runs_scripts": (
                made.setup_runs_scripts,
                "Scripts of the packages then run with all your rights, outside the sandbox.",
            ),
            "sandbox": (
                not made.sandbox,
                "When it is off, the team's commands reach all that you can on this machine, Orylunex's data too.",
            ),
        }
        self._suggestions += [Problem(text, key, self._lines.get(key)) for key, (say, text) in said.items() if say]


# ---------------- where a path leads ----------------


def places(path: str) -> set[str]:
    """A path as it is written and where its links lead, in one spelling for each file."""
    written = "/" + str(Path(path).expanduser()).strip("/")
    return {_spelled(written), _spelled(os.path.realpath(written))}


def _spelled(path: str) -> str:
    # The disk of a Mac takes capitals and small letters for the same, and both ways to write an accent.
    return unicodedata.normalize("NFC", path).casefold() if sys.platform == "darwin" else path


def within(inner: set[str], outer: set[str]) -> bool:
    return any(i == o or i.startswith(o.rstrip("/") + "/") for i in inner for o in outer)


# ---------------- values: InvalidError, without the value ----------------


def _repository(value: str) -> str:
    if not value.startswith("/"):  # an address, or an option of git
        raise InvalidError(
            "Orbit works with a repository on this machine: write the path of its folder, such as /Users/me/code/shop"
        )
    folder = clean_repository(value)
    if {".", ".."} & set(folder.split("/")):
        raise InvalidError("The repository folder is written without . or .. between its /")
    return folder


def _check_command(value: str) -> str:
    one_command(clean_check_command(value), "The check command")
    return value.strip()


def _program(value: str) -> str:
    if (
        not value.startswith("/")
        or value.endswith("/")
        or _CONTROL.search(value)
        or {".", ".."} & set(value.split("/"))
    ):
        raise InvalidError("This is the absolute path of the program, such as /opt/homebrew/bin/node")
    return value


def _author_name(value: str) -> str:
    name = value.strip()
    if len(name) > MAX_NAME or _CONTROL.search(name) or re.search(r"[<>]", name) or not any(map(str.isalnum, name)):
        raise InvalidError(f"This is a name of 1 to {MAX_NAME} characters, with a letter or digit, without < and >")
    return name


def _author_email(value: str) -> str:
    if len(value) > MAX_NAME or not re.fullmatch(r"[^\s<>@\x00-\x1f\x7f]+@[^\s<>@\x00-\x1f\x7f]+", value):
        raise InvalidError("This is an email address, such as team@shop.example")
    return value


def _inside(path: str) -> bool:
    return not path.startswith(("/", "~")) and ".." not in Path(path).parts


def _passed(name: str) -> bool:
    return bool(VARIABLE.fullmatch(name)) and not NEVER_PASSED.fullmatch(name) and name not in _NOT_PASSED_EITHER


def _absolute(path: str) -> bool:
    return path.startswith(("/", "~/")) and path.strip("~/") != "" and not {".", ".."} & set(path.split("/"))
