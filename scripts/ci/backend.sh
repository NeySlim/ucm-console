#!/usr/bin/env bash
# Backend checks on SQLite: pyflakes gate, then the whole suite on four workers (extra arguments go to pytest).
# pytest exits 5 when it collects nothing: a job cannot go green without playing a test.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ruff check "$ROOT/backend/" --select F
cd "$ROOT/backend"
exec pytest -n 4 "$@"
