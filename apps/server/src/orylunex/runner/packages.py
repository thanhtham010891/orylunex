"""What an install without scripts would fetch from elsewhere than the registry, or write outside the worktree, read
from the manifests and the lock files. A lock file written in a way that its own tool never writes is not guessed at:
the owner is asked."""

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from orylunex.runner.git import PRIVATE_DIR, Repo, Worktree

NOT_READ = {"package.yaml", "package.json5"}
"""Manifests that pnpm takes where there is no package.json. Not read here: any change of one is asked about."""
MANIFESTS = {"package.json", "pyproject.toml"} | NOT_READ
JSON_LOCKS = {"package-lock.json", "npm-shrinkwrap.json"}
LOCKS = JSON_LOCKS | {"pnpm-lock.yaml", "yarn.lock", "uv.lock", "poetry.lock"}
SKIPPED = {".git", "node_modules", ".venv", PRIVATE_DIR}
"""Not walked for guarded files: installed packages are not the repository's."""

UNREADABLE = "it cannot be read"
_REGISTRY = re.compile(
    r"https://(registry\.npmjs\.org|registry\.yarnpkg\.com|pypi\.org|files\.pythonhosted\.org)/", re.IGNORECASE
)
_URL = re.compile(r"https?:", re.IGNORECASE)
_SPEC = re.compile(
    r"(?<![\w.-])(git\+\w+:|git@[\w.-]+:(?=\S)"
    r"|(git|ssh|github|gitlab|bitbucket|gist|file|link|portal):(?=[^\s'\"]))",
    re.IGNORECASE,
)
"""A source, not a name that ends the same way (`jsonfile: 6.1.0`, `simple-git: 3.2.0`)."""
_PACKED = re.compile(r"\.(tgz|tar|tar\.gz)$", re.IGNORECASE)
_NAME = re.compile(r"(@[^/\\]+/)?[^/\\]+")
_INFORMATION = {"url", "funding", "homepage", "deprecated", "license"}
"""In a package-lock.json, links for people, never fetched."""
_KEYS = ("packageManager", "devEngines", "workspaces", "pnpm")
_DEPENDENCIES = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
    "overrides",
    "resolutions",
)
_DEPENDENCIES_LOCKED = {*_DEPENDENCIES, "requires"}


def listed(repo: Repo, tree: Worktree, names: set[str]) -> list[Path]:
    """The files of a worktree with one of these names, whatever their case, that an install will find: not the ignored
    ones, which a build writes and which go before each install."""
    found = []
    for name in repo.inside(tree, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0"):
        if name.endswith("/"):  # a repository of its own: git names its folder only
            inner = (
                Path(folder).relative_to(tree.path) / file
                for folder, _, files in os.walk(tree.path / name)
                for file in files
            )
            found += [p for p in inner if p.name.casefold() in names]
        elif name and Path(name).name.casefold() in names:
            found.append(Path(name))
    return sorted({p for p in found if not SKIPPED & set(p.parts) and (tree.path / p).is_file()})


def _leaves(folder: str, path: str) -> bool:
    """Whether a path, seen from a folder of the worktree, leads out of it."""
    if path.startswith(("/", "~/")) or "\\" in path:
        return True
    return os.path.normpath(os.path.join(folder, path)).split("/")[0] == ".."


def _from_elsewhere(spec: str, folder: str = "") -> bool:
    """A dependency that is not a version of the registry."""
    if spec.startswith("workspace:"):
        return _leaves(folder, spec.removeprefix("workspace:"))
    if spec.startswith(("npm:", "catalog:")):
        return False
    return ":" in spec or "/" in spec or spec in (".", "..") or _PACKED.search(spec) is not None


def _is_name(name: str) -> bool:
    """A package's: it is the folder it goes into."""
    return _NAME.fullmatch(name) is not None and not {".", ".."} & set(name.split("/"))


def _specs(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _specs(item)


def _names(value: Any) -> Iterator[str]:
    return iter(value) if isinstance(value, dict) else iter(())


# ---------------- manifests ----------------


def manifest_changes(path: str, before: str, after: str) -> list[str]:
    """What a changed `package.json` adds that an install would run, fetch from elsewhere or write elsewhere."""
    if Path(path).name.casefold() in NOT_READ:
        return [] if before == after else [UNREADABLE]
    try:
        new = json.loads(after)
        old = json.loads(before) if before else {}
    except (ValueError, RecursionError):
        return [UNREADABLE]
    if not isinstance(new, dict) or not isinstance(old, dict):
        return [UNREADABLE]
    folder = os.path.dirname(path)
    found = [f"{key}: {json.dumps(new.get(key))}" for key in _KEYS if new.get(key) != old.get(key)]
    known = {s for key in _DEPENDENCIES for s in _specs(old.get(key))}
    found += [s for key in _DEPENDENCIES for s in _specs(new.get(key)) if _from_elsewhere(s, folder) and s not in known]
    named = {n for key in _DEPENDENCIES[:4] for n in _names(old.get(key))}
    return found + [n for key in _DEPENDENCIES[:4] for n in _names(new.get(key)) if not _is_name(n) and n not in named]


# ---------------- lock files ----------------


def lock_changes(before: str, after: str, name: str = "") -> list[str]:
    """What of a lock file names a source other than the registry, or a place outside the worktree, and was not there
    before."""
    read = _json_sources if name in JSON_LOCKS else _pnpm_sources if name == "pnpm-lock.yaml" else _text_sources
    try:
        known = set(read(before)) if before else set()
        return list(dict.fromkeys(line[:300] for line in read(after) if line not in known))
    except (ValueError, RecursionError):
        return [UNREADABLE]


def _is_source(text: str) -> bool:
    left = _REGISTRY.sub("", text)
    return _URL.search(left) is not None or _SPEC.search(left) is not None


def _json_sources(text: str) -> list[str]:
    return list(_in_json(json.loads(text)))


def _in_json(value: Any, key: str = "", within: str = "") -> Iterator[str]:
    """Every text of a package-lock.json that an install may fetch from elsewhere than the registry, or that places a
    package outside the worktree. `within`: the key of the object that holds `key`."""
    if isinstance(value, dict):
        for name, item in value.items():
            if (key == "packages" and _leaves("", name)) or (key in _DEPENDENCIES_LOCKED and not _is_name(name)):
                yield f"{key}: {name}"
            yield from _in_json(item, name, key)
    elif isinstance(value, list):
        for item in value:
            yield from _in_json(item, key, within)
    elif isinstance(value, str):
        if within in _DEPENDENCIES_LOCKED:  # a package may be called `url`
            away = _from_elsewhere(value)
        elif key in _INFORMATION:
            away = False
        elif key == "resolved":
            away = not _REGISTRY.match(value) and (":" in value or _leaves("", value))
        else:
            away = _is_source(value)
        if away:
            yield f"{key}: {value}"


def _text_sources(text: str) -> list[str]:
    return [
        line
        for line in map(str.strip, text.splitlines())
        if (_is_source(line) or "\\" in line or re.search(r"\b(tarball|directory|repo)\W*:", line))
        and not _is_information(line)
    ]


def _is_information(line: str) -> bool:
    """`deprecated: …` and the like: for people, never fetched. A text with another key in it is not taken for one."""
    return re.match(r'"?(url|funding|homepage|deprecated)"?:', line) is not None and not re.search(
        r"(resolved|resolution|tarball|version)\W*[:=]", line, re.IGNORECASE
    )


# ---------------- pnpm-lock.yaml ----------------

_QUOTED = re.compile(r"""'(?:[^']|'')*'|"[^"\\]*\"""")
_NOT_PLAIN = re.compile(r"""['"\\]|(^|:\s+|^-\s+|[,\[{]\s*)([&*!|>@`%]|\?\s|<<)""")
"""Outside of whole quoted texts: an anchor, an alias, a tag, a folded text, or one that goes on on the next line."""
_ONE_TEXT = re.compile(r"""[^\s'"&*!|>@`%\[{?].*|'(?:[^']|'')*'|"(?:[^"\\]|\\.)*\"""")
_FLOW_KEYS = {"resolution", "engines", "cpu", "os", "libc"}
_ELSEWHERE_KEYS = re.compile(r"""(directory|repo|path)['"]?\s*:|tarball['"]?\s*:\s*['"]?(?!https://)""", re.IGNORECASE)
_LINK = re.compile(r"(?<![\w.-])link:([^\s'\"(),}]+)")


def _pnpm_sources(text: str) -> list[str]:
    """Line by line, in the shape pnpm writes: a line of any other shape could hide an address, and is given too."""
    found: list[str] = []
    section, importer, before, opened = "", "", 0, True
    told_from: int | None = None  # within a text for people of several lines, which began at this depth
    for raw in text.split("\n"):
        line, depth = raw.strip(), len(raw) - len(raw.lstrip(" "))
        if told_from is not None:
            if not line or depth > told_from:
                continue
            told_from = None
        if not line or line == "---":
            continue
        plain = _QUOTED.sub("q", line)
        key = re.split(r":(?:\s|$)", line, maxsplit=1)[0].strip("'\"")
        shaped = depth <= before or (opened and depth == before + 2)
        before, opened = depth, plain.endswith(":")
        if depth == 0:
            section, importer = key, ""
        elif section == "importers" and depth == 2:
            importer = key
            if _leaves("", importer):
                found.append(f"importers: {importer}")
        if section == "packages" and depth == 4 and line.startswith("deprecated:"):
            said = line.removeprefix("deprecated:").strip()
            if re.fullmatch(r"[|>][+-]?", said):
                told_from = depth
                continue
            if shaped and _ONE_TEXT.fullmatch(said):
                continue
        away = ("{" in plain and _ELSEWHERE_KEYS.search(line)) or _is_source(_LINK.sub("", line))
        if away or not shaped or not _is_pnpm_line(plain, key):
            found.append(line)
        else:
            found += [f"{importer}: {line}" for to in _LINK.findall(line) if _leaves(importer, to)]
    return found


def _is_pnpm_line(plain: str, key: str) -> bool:
    if _NOT_PLAIN.search(plain) or any(c < " " or c in "\x7f\x85\u2028\u2029" for c in plain):
        return False
    if key == "resolution" and plain.endswith(":"):
        return False
    if plain.count("{") != plain.count("}") or plain.count("[") != plain.count("]"):
        return False
    if re.search(r"[{\[]", plain) and key not in _FLOW_KEYS and not re.search(r":\s(\{\}|\[\])$", plain):
        return False
    return plain.startswith("- ") or re.search(r":(\s|$)", plain) is not None
