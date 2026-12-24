#!/bin/sh
# Every check of the server (apps/server): lint, formatting, types, then the full pytest with the coverage floor.
# Used by the pre-commit hook for changes to apps/server/ and scripts/server/. Runs from any folder.
set -e
cd "$(dirname "$0")/../.."
echo "check server: ruff check"
uv run ruff check apps/server/src apps/server/tests scripts/server
echo "check server: ruff format --check"
uv run ruff format --check apps/server/src apps/server/tests scripts/server
echo "check server: mypy"
(cd apps/server && uv run mypy)
report="${TMPDIR:-/tmp}/orylunex-coverage-$$.json"
trap 'rm -f "$report"' EXIT
echo "check server: pytest with coverage"
(cd apps/server && uv run pytest -q -n auto --cov=orylunex --cov-report=json:"$report" --cov-report=)
uv run python scripts/server/check/coverage.py "$report" "$@"
