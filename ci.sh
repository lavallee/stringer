#!/usr/bin/env bash
# Every check, from a clean checkout. Tests that need flip, pallet or vizier skip when those are
# missing, and pytest's summary says how many were skipped and why (-rs).
set -euo pipefail
cd "$(dirname "$0")"
step() { printf '\n== %s\n' "$*"; }

step "uv sync --extra dev"
uv sync --extra dev
step "ruff check backend"
uv run ruff check backend
step "pytest backend"
uv run pytest -q -rs backend
step "ui: npm ci"
(cd ui && npm ci --no-audit --no-fund)
step "ui: npm test"
(cd ui && npm test)
step "ui: tsc --noEmit"
(cd ui && npx tsc --noEmit)
step "ui: npm run build"
(cd ui && npm run build)
step "web/index.html"
test -s web/index.html
echo "ci: pass"
