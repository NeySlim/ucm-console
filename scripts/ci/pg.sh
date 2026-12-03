#!/usr/bin/env bash
# Plays the files of scripts/ci/pg-tests.txt on PostgreSQL. Without CONSOLE_TEST_PG_URL the tests would
# silently fall back to SQLite, so this script refuses to run instead.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
if [ -z "${CONSOLE_TEST_PG_URL:-}" ]; then
  echo "pg.sh: CONSOLE_TEST_PG_URL is not set; refusing to play the PostgreSQL tests on SQLite" >&2
  exit 2
fi
files=$(grep -vE '^[[:space:]]*(#|$)' "$ROOT/scripts/ci/pg-tests.txt" || true)
if [ -z "$files" ]; then
  echo "pg.sh: scripts/ci/pg-tests.txt lists no test file" >&2
  exit 2
fi
cd "$ROOT/backend"
# shellcheck disable=SC2086
exec pytest $files "$@"
