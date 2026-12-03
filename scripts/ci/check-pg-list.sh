#!/usr/bin/env bash
# Every test file that uses the database fixtures is listed in scripts/ci/pg-tests.txt, and every listed file exists.
# A fixture uses the database when it asks, directly or through other fixtures, for one of the base fixtures.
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


def _dotted(node):
    if isinstance(node, ast.Call):
        node = node.func
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _params(node):
    args = node.args
    return {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}


def _marks_fixtures(marks):
    names = set()
    for mark in marks:
        if isinstance(mark, ast.Call) and _dotted(mark).endswith("usefixtures"):
            names |= {a.value for a in mark.args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
    return names


def _usefixtures(node):
    return _marks_fixtures(node.decorator_list)


def _module_usefixtures(tree):
    """`pytestmark = pytest.mark.usefixtures(...)` or a list/tuple of marks at module level."""
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets):
            value = node.value
            names |= _marks_fixtures(value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value])
    return names


def _autouse(deco):
    return isinstance(deco, ast.Call) and any(
        kw.arg == "autouse" and isinstance(kw.value, ast.Constant) and kw.value.value is True for kw in deco.keywords)


def _uses_helper(node):
    return any(isinstance(n, ast.Name) and n.id in HELPERS for n in ast.walk(node))


def fixtures_of(tree, autouse):
    """{fixture name: (fixtures it asks for, whether it calls a database helper)}; autouse names in `autouse`."""
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if _dotted(deco).split(".")[-1] != "fixture":
                continue
            name = node.name
            if isinstance(deco, ast.Call):
                for kw in deco.keywords:
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                        name = kw.value.value
            found[name] = (_params(node) | _usefixtures(node), _uses_helper(node))
            if _autouse(deco):
                autouse.add(name)
    return found


def database_fixtures(known):
    """The closure: base fixtures, fixtures that call a helper, and every fixture asking for one of them."""
    db = set(FIXTURES) | {name for name, (_, helper) in known.items() if helper}
    grown = True
    while grown:
        grown = False
        for name, (asks, _) in known.items():
            if name not in db and asks & db:
                db.add(name)
                grown = True
    return db


tests = root / "backend/tests"
shared, shared_autouse = {}, set()
for path in sorted([tests / "conftest.py", *(tests / "support").glob("*.py")]):
    if path.is_file():
        shared.update(fixtures_of(ast.parse(path.read_text()), shared_autouse))


def uses_database(path):
    tree = ast.parse(path.read_text())
    autouse = set(shared_autouse)
    known = {**shared, **fixtures_of(tree, autouse)}
    db = database_fixtures(known)
    # fixtures no test names: autouse ones and module-level pytestmark
    if (autouse | _module_usefixtures(tree)) & db:
        return True
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test") and (_params(node) | _usefixtures(node)) & db:
                return True
        elif isinstance(node, ast.ClassDef):
            if _usefixtures(node) & db:
                return True
        elif isinstance(node, ast.ImportFrom):
            if any(a.name in HELPERS for a in node.names):
                return True
    return False


bad = 0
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
