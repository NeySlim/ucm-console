#!/usr/bin/env bash
# Every test file that uses the database fixtures is listed in scripts/ci/pg-tests.txt, and every listed file exists.
# Usage: check-pg-list.sh [root]
set -euo pipefail
ROOT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
exec python3 -I - "$ROOT" <<'PY'
import ast, pathlib, sys

root = pathlib.Path(sys.argv[1])
FIXTURES = {"db_url", "config", "app", "client"}
HELPERS = {"fresh_database_url", "on_postgres"}
listed = set()
for line in (root / "scripts/ci/pg-tests.txt").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#"):
        listed.add(line)

def uses_database(path):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            names = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}
            if node.name.startswith("test") and names & FIXTURES:
                return True
        elif isinstance(node, ast.ImportFrom):
            if any(a.name in HELPERS for a in node.names):
                return True
    return False

bad = 0
tests = root / "backend/tests"
for path in sorted(tests.glob("test_*.py")):
    rel = f"tests/{path.name}"
    if uses_database(path) and rel not in listed:
        print(f"{rel} uses the database but is missing from scripts/ci/pg-tests.txt", file=sys.stderr)
        bad = 1
for rel in sorted(listed):
    if not (root / "backend" / rel).is_file():
        print(f"scripts/ci/pg-tests.txt lists {rel}, which does not exist", file=sys.stderr)
        bad = 1
sys.exit(bad)
PY
