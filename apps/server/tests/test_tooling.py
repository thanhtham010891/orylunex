"""The Python tools stay strict.

- Packages not type-checked strictly are listed in pyproject.toml; the list may only shrink. When a package becomes
  strict, remove it from both lists.
- No line of the backend silences a check (`# type: ignore`, `# noqa`): fix the code, or change the rule in
  pyproject.toml with a reason.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]
NOT_STRICT_YET: set[str] = set()
SILENCERS = re.compile(r"#\s*(type:\s*ignore|noqa)\b")


def mypy_relaxed_modules() -> set[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    relaxed: set[str] = set()
    for override in config["tool"]["mypy"].get("overrides", []):
        if override.get("ignore_errors") or override.get("strict") is False:
            relaxed |= set(override["module"])
    return relaxed


def test_mypy_is_strict():
    assert tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["mypy"]["strict"] is True


def test_the_list_of_packages_not_type_checked_only_shrinks():
    relaxed = mypy_relaxed_modules()
    added = relaxed - NOT_STRICT_YET
    assert not added, f"Make these strict instead of relaxing them: {sorted(added)}"
    done = NOT_STRICT_YET - relaxed
    assert not done, f"Remove from NOT_STRICT_YET, they are strict now: {sorted(done)}"


def silenced_lines(paths: list[Path], root: Path = ROOT) -> list[str]:
    return [
        f"{path.relative_to(root)}:{n}"
        for path in paths
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if SILENCERS.search(line)
    ]


def test_no_line_silences_a_check():
    paths = [p for folder in ("src", "tests") for p in (ROOT / folder).rglob("*.py")]
    paths += list((ROOT.parents[1] / "scripts").rglob("*.py"))
    paths = [p for p in paths if p.name != "test_tooling.py" and "static" not in p.parts]
    assert silenced_lines(paths, root=ROOT.parents[1]) == []


def test_the_silencer_check_works(tmp_path):
    """The check itself works: planted silencers are found, the word in a string is not."""
    planted = tmp_path / "x.py"
    planted.write_text("a = 1  # type: ignore[assignment]\nb = 2  # noqa: E731\nc = 'noqa'\n")
    assert silenced_lines([planted], root=tmp_path) == ["x.py:1", "x.py:2"]
