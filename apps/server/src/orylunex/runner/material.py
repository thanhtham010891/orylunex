"""What a question is about, for who answers it on the web and has no terminal beside it: the commits, the files and
the lines, up to a size. Whatever is left out is said, with the command that shows it."""

from dataclasses import dataclass, field
from shlex import quote

from orylunex.runner.commits import Commits

MOST_COMMITS, MOST_FILES, MOST_LINES = 100, 300, 20_000
LONGEST_LINE = 300


@dataclass(frozen=True)
class Material:
    """`is_diff`: each line of `text` begins with what happens to it. `whole`: nothing is left out. `command`: shows all
    of it on the machine of the orbit. `more_commits`, `more_files`: how many are not named. `undone`: refused, orbit
    can take it out of the task."""

    text: str = ""
    is_diff: bool = False
    commits: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    whole: bool = True
    command: str = ""
    more_commits: int = 0
    more_files: int = 0
    undone: bool = True


def between(repo: Commits, old: str, new: str, *, gone: bool = False) -> Material:
    """What comes with `new` for who has `old`. `gone`: also the commits of `old` that are not in it."""
    commits, more = _commits(repo, new, old)
    if gone:
        went, more_went = _commits(repo, old, new)
        commits, more = commits + [f"No longer in it: {line}" for line in went], more + more_went
    return _changes(repo, old, new, commits=commits, more_commits=more)


def compared(repo: Commits, milestone: str, base: str) -> Material:
    """How the base branch has the files that a milestone changes: `-` as the milestone, `+` as the base branch."""
    start = repo.merge_base(milestone, base)
    its = None if start is None else [path for _, path, _ in _files(repo, start, milestone)]
    return _changes(repo, milestone, base, only=its)


def readable(text: str) -> str:
    """Without the carriage returns when every line that counts ends with one: else they are what differs."""
    lines = [line for line in text.split("\n") if line]
    changed = [line for line in lines if line[0] in "+-" and not line.startswith(("+++ ", "--- "))]
    if not all(line.endswith("\r") for line in changed or lines):
        return text
    return "\n".join(line.removesuffix("\r") for line in text.split("\n"))


def cut(line: str) -> str:
    return line if len(line) <= LONGEST_LINE else line[: LONGEST_LINE - 1] + "…"


def _commits(repo: Commits, of: str, without: str) -> tuple[list[str], int]:
    """The newest, and how many more there are."""
    log = repo.git("log", "--format=%h %an: %s", f"--max-count={MOST_COMMITS}", of, f"^{without}")
    lines = [cut(line) for line in log.split("\n") if line]  # only there: a subject may hold other ends of a line
    return lines, max(0, repo.count(of, without) - len(lines))


def _files(repo: Commits, old: str, new: str) -> list[tuple[int, str, bool]]:
    """Each file that differs, with how many lines do, and whether git takes it for no text."""
    found = []
    for entry in repo.git("diff", "--numstat", "-z", "--no-renames", old, new).split("\0"):
        if entry:
            added, removed, path = entry.split("\t", 2)
            found.append((sum(int(n) for n in (added, removed) if n.isdecimal()), path, added == "-"))
    return found


def _changes(
    repo: Commits,
    old: str,
    new: str,
    *,
    commits: list[str] | None = None,
    more_commits: int = 0,
    only: list[str] | None = None,
) -> Material:
    files = [each for each in _files(repo, old, new) if only is None or each[1] in set(only)]
    shown, lines = list[str](), 0
    for number, path, _ in files[:MOST_FILES]:
        if lines + number <= MOST_LINES:  # one that is too long hides none after it
            lines += number
            shown.append(path)
    plain = ("--no-renames", "--no-color", "--no-ext-diff", "--no-textconv")
    text = ""
    if shown:
        text = repo.exactly("diff", *plain, old, new, "--", *shown, env={"GIT_LITERAL_PATHSPECS": "1"})
        text = text.removesuffix("\n")
    no_text = any(is_no_text for *_, is_no_text in files)
    return Material(
        readable(text),
        True,
        commits or [],
        [path for _, path, _ in files[:MOST_FILES]],
        len(shown) == len(files) and not more_commits and not no_text,
        f"git -C {quote(str(repo.path))} diff {'--text ' * no_text}{old[:12]} {new[:12]}",
        more_commits,
        len(files) - len(files[:MOST_FILES]),
    )


def nothing_known(exc: Exception, shown: str) -> Material:
    """`shown`: what a terminal would show."""
    return Material(f"What it is about cannot be read: {exc}\n\n{shown}".strip(), whole=False)
