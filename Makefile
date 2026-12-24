# Shortcuts for working on Orylunex. Each target runs the commands or scripts/ it names, nothing more:
# `make help` lists them. GNU make 3.81 or later; run it from this folder.

.DEFAULT_GOAL := help
.PHONY: help setup browsers build dev serve sample check check-server check-web e2e format api bench perf load clean

# The development database, in this clone; without it, orylunex uses the one in your home folder.
DB ?= $(or $(ORYLUNEX_DB),data/orylunex.db)
SAMPLE_DB ?= /tmp/orylunex-sample/sample.db
SERVER_PY := apps/server/src apps/server/tests scripts/server

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{ printf "  %-13s %s\n", $$1, $$2 }'

# Setup

setup: ## Install the Python and JavaScript packages, build the UI, turn on the git hook
	uv sync
	pnpm install
	pnpm -C apps/web run build
	@# A clone that already has its own hooks keeps them.
	@git config core.hooksPath >/dev/null || git config core.hooksPath .githooks

browsers: ## Install Chromium for the end-to-end tests and perf (once per machine)
	pnpm -C apps/web exec playwright install chromium

# Running

build: ## Build the web UI into the Python package
	pnpm -C apps/web run build

dev: ## The API with reload on :8764 and the UI on http://localhost:5173, together (Ctrl+C stops both)
	@# The API runs in the foreground, so Ctrl+C reaches it; Vite runs in the background (where a shell ignores
	@# Ctrl+C) and is stopped when the API stops.
	@(cd apps/web && exec node_modules/.bin/vite) & vite=$$!; trap 'kill $$vite 2>/dev/null' EXIT INT TERM; \
	uv run orylunex --db "$(DB)" serve --reload

serve: build ## Build the UI, then serve the app on http://127.0.0.1:8764 (DB, data/orylunex.db by default)
	uv run orylunex --db "$(DB)" serve

sample: build ## Serve a database of sample data, made once (SAMPLE_DB, in /tmp by default)
	@echo 'Its admin, once, in another terminal: uv run orylunex --db "$(SAMPLE_DB)" account setup'
	@test -f "$(SAMPLE_DB)" || uv run orylunex --db "$(SAMPLE_DB)" sample
	uv run orylunex --db "$(SAMPLE_DB)" serve

# Checks

check: check-server check-web ## Every check of the server and the web UI

check-server: ## Lint, formatting, types, tests and coverage of the server
	scripts/server/check.sh

check-web: ## API types, lint, formatting, tests, coverage, build and size of the web UI
	scripts/web/check.sh

e2e: ## User flows in Chromium, against a server on a new database
	pnpm -C apps/web run e2e

format: ## Format and fix what the linters can: Python with ruff, the web UI and its scripts with prettier
	uv run ruff format $(SERVER_PY)
	uv run ruff check --fix $(SERVER_PY)
	pnpm -C apps/web run format

api: ## After an API change: update the OpenAPI snapshot, then the web UI's types
	cd apps/server && ORYLUNEX_UPDATE_SNAPSHOT=1 uv run pytest -q tests/test_api_contract.py
	pnpm -C apps/web run api-types

# Measures: they check nothing; compare two versions on the same machine

bench: ## Time the main requests and agent tools against their budgets (ARGS="10000 --json")
	uv run python scripts/server/bench.py $(ARGS)

perf: ## Time the heavy screens in Chromium with the production build
	pnpm -C apps/web run perf

load: ## Load test of a local server (ARGS="10000 --users 8 --seconds 15")
	uv run python scripts/server/load.py $(ARGS)

# Cleaning

clean: ## Delete builds, reports and caches; never data/, .venv or node_modules
	rm -rf apps/server/src/orylunex/static apps/web/coverage apps/web/test-results apps/web/playwright-report
	rm -rf apps/web/tsconfig.tsbuildinfo apps/server/.coverage
	rm -rf .ruff_cache apps/server/.ruff_cache apps/server/.mypy_cache apps/server/.pytest_cache apps/server/.hypothesis
	find apps scripts -name __pycache__ -type d -prune -exec rm -rf {} +
