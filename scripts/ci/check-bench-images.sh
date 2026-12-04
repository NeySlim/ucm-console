#!/usr/bin/env bash
# Every image tag of the bench plan has a digest in scripts/bench/images.lock (`dev` runs the newest one), the oldest
# instance outside `legacy` is the minimum docs/COMPATIBILITY.md announces, and `legacy` is older than it.
# Usage: check-bench-images.sh [root]
set -euo pipefail
ROOT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
COMPOSE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../bench" && pwd)/compose.py"
exec python3 -I - "$ROOT" "$COMPOSE" <<'PY'
import importlib.util, json, re, sys

root = sys.argv[1]
errors = []
try:
    plan = json.load(open(f"{root}/scripts/bench/plan.json"))
    doc = open(f"{root}/docs/COMPATIBILITY.md", encoding="utf-8").read()
    lock_lines = open(f"{root}/scripts/bench/images.lock", encoding="utf-8").read().splitlines()
except (OSError, ValueError) as exc:
    sys.exit(f"check-bench-images: {exc}")
lock = {}
for line in lock_lines:
    line = line.split("#", 1)[0].strip()
    if not line:
        continue
    m = re.fullmatch(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?) (sha256:[0-9a-f]{64})", line)
    if not m:
        errors.append(f"images.lock: not `<tag> sha256:<64 hex>`: {line}")
    else:
        lock[m.group(1)] = m.group(2)
def ver(tag):
    return tuple(int(p) for p in tag.split(".")[:2])
# the threshold of the recent generation is compose.py's, never a copy of it
spec = importlib.util.spec_from_file_location("bench_compose", sys.argv[2])
compose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compose)
RECENT_FROM = compose.RECENT_FROM
if lock and ver(max(lock, key=ver)) < RECENT_FROM:
    errors.append(f"images.lock: the newest tag {max(lock, key=ver)} is older than {RECENT_FROM[0]}.{RECENT_FROM[1]}, which `dev` must run")
tags = {i["name"]: i["image"] for i in plan["instances"]}
for name, tag in tags.items():
    key = max(lock, key=ver) if tag == "dev" and lock else tag
    if key not in lock:
        errors.append(f"instance {name}: image {tag} has no digest in images.lock")
row = re.search(r"^\|\s*(\d+\.\d+) to \d+\.\d+\s*\|\s*yes\s*\|", doc, re.M)
if not row:
    errors.append("COMPATIBILITY.md: no `X.Y to X.Z | yes` row")
else:
    minimum = ver(row.group(1))
    published = [ver(t) for n, t in tags.items() if n != "legacy" and t != "dev"]
    if not published or min(published) != minimum:
        errors.append(f"the oldest instance outside legacy is not the documented minimum {row.group(1)}")
    if "legacy" not in tags or ver(tags["legacy"]) >= minimum:
        errors.append("the legacy instance is missing or not older than the documented minimum")
for e in errors:
    print(f"check-bench-images: {e}", file=sys.stderr)
sys.exit(1 if errors else 0)
PY
