#!/usr/bin/env bash
# Says which UCM versions a bench run played, from its log (the `instances:` line of bench.sh), for the job summary.
# The generations come from the plan and images.lock; a dev image given as a reference is named by the version read in it.
# Usage: bench-summary.sh <bench.log> [image the plan's dev instance ran, default: the newest tag of images.lock]
set -u
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
LOG=${1:?usage: bench-summary.sh <bench.log> [dev image]}
line=$(grep -m1 'instances: ' "$LOG" 2>/dev/null | sed 's/^.*instances: //')
echo "### UCM versions played by the bench"
if [ -z "$line" ]; then echo "The bench did not get as far as starting its instances."; exit 0; fi
DEV=${2:-}
if [ -n "$DEV" ]; then
  # the version behind a moving tag: the OCI label of the image, else the VERSION file it ships
  ver=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$DEV" 2>/dev/null </dev/null)
  [ -n "$ver" ] || ver=$(docker run --rm --pull never --network none --cap-drop ALL --security-opt no-new-privileges --entrypoint cat "$DEV" /opt/ucm/VERSION 2>/dev/null </dev/null | head -n1)
  ver=$(printf '%s' "$ver" | tr -cd 'A-Za-z0-9._+-')
  DEV="$DEV (UCM ${ver:-version unknown})"
fi
python3 -I - "$ROOT" "$line" "$DEV" <<'PY'
import importlib.util, json, sys
root, line, dev = sys.argv[1:]
spec = importlib.util.spec_from_file_location("bench_compose", f"{root}/scripts/bench/compose.py")
compose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compose)
lock = compose.read_lock(f"{root}/scripts/bench/images.lock")
dev = dev or f"{compose.newest(lock)} (published image)"
plan = json.load(open(f"{root}/scripts/bench/plan.json"))
tags = sorted({i["image"] for i in plan["instances"] if i["image"] != "dev"}, key=lambda t: tuple(map(int, t.split("."))))
legacy = [t for t in tags if compose.generation(t) == "legacy"]
refused = [t for t in tags if compose.generation(t) == "unsupported"]
print()
print(f"Instances (name=image/database): {line.replace('dev/', dev + '/')}")
print()
print(f"Recent generation (UCM {'.'.join(map(str, compose.RECENT_FROM))} and later): played through the dev instance on {dev}.")
text = f"Legacy generation ({', '.join(legacy)})"
if refused:
    text += f" and the refused {', '.join(refused)}"
print(text + ": played by their instances, pulled by the digests of scripts/bench/images.lock.")
PY
