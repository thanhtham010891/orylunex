"""Coverage floor of the server: the line coverage of apps/server/src/orylunex must not fall below
apps/server/coverage-baseline.json. Reads the JSON report that `pytest --cov=orylunex --cov-report=json:<file>`
writes. With --update, raises the floor to the current coverage; it never lowers it: that is a decision, made by
editing the file, with a reason in the commit.

    uv run python scripts/server/check/coverage.py <report.json> [--update]
"""

import json
import math
import sys
from pathlib import Path

BASELINE = Path(__file__).parents[3] / "apps" / "server" / "coverage-baseline.json"


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    try:
        totals = json.loads(Path(argv[0]).read_text())["totals"]
    except (OSError, ValueError, KeyError):
        print(f"No coverage report at {argv[0]}: run pytest with --cov-report=json:{argv[0]} first.")
        return 1
    percent = math.floor(totals["covered_lines"] / totals["num_statements"] * 10_000) / 100
    floor = json.loads(BASELINE.read_text())["linesPercent"]
    if "--update" in argv[1:] and percent >= floor:
        BASELINE.write_text(json.dumps({"linesPercent": percent}, indent=2) + "\n")
        print(f"server  {percent:6.2f} % of lines: written as the new baseline")
        return 0
    verdict = (
        "BELOW the baseline" if percent < floor else "above the baseline" if percent > floor else "at the baseline"
    )
    print(f"server  {percent:6.2f} % of lines; baseline {floor:.2f} % ({verdict})")
    if percent < floor:
        print("Add tests for the code you changed, or lower the baseline with a reason in the commit.")
        return 1
    if percent > floor:
        print("Raise the floor: uv run python scripts/server/check/coverage.py <report.json> --update")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
