#!/bin/sh
# Every check of the web UI (apps/web): the API types, ESLint, Prettier, Vitest with the coverage floor, the build and
# the size budget. Used by the pre-commit hook for changes to apps/web/ and scripts/web/. Runs from any folder.
set -e
cd "$(dirname "$0")/../../apps/web"
pnpm run check
