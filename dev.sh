#!/usr/bin/env bash
# Run the server from this checkout, on 8896 (or $PORT). Point it at a scratch desk and its own
# config directory, never at ones in use:
#   STRINGER_DESK=/tmp/desk STRINGER_CONFIG=/tmp/desk-config ./dev.sh
# By default it runs in development mode: a fixed local identity that holds every role, no
# sign-in. With --signin it runs as a self-hosted desk does (STRINGER_AUTH=local): it prints the
# owner's sign-in link at start, and everyone else signs in with a link from Settings.
#
# One worker only: the server refuses to start a second process on the same config directory.
# A browser tab holding the event stream open would otherwise block shutdown for good, so
# shutdown waits at most three seconds for open connections.
set -euo pipefail
cd "$(dirname "$0")"
test -s web/index.html || (cd ui && npm ci --no-audit --no-fund && npm run build)
if [ "${1:-}" = "--signin" ]; then
  unset STRINGER_ADMIN_MODE
  export STRINGER_AUTH="${STRINGER_AUTH:-local}"
  export STRINGER_URL="${STRINGER_URL:-http://127.0.0.1:${PORT:-8896}}"  # so the owner's link is printed whole
else
  export STRINGER_ADMIN_MODE=dev
fi
exec uv run uvicorn stringer.app:app --app-dir backend --workers 1 --timeout-graceful-shutdown 3 \
  --host 127.0.0.1 --port "${PORT:-8896}"
