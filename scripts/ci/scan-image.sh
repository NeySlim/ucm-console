#!/usr/bin/env bash
# Scans an exported image (docker save tar) for critical vulnerabilities that have a fix, in a container with no
# socket and no mount but the tar, the dated exceptions and a cache. An exception of
# scripts/ci/vuln-exceptions.txt (`<id> <expiry YYYY-MM-DD> <reason>`) stops counting after its expiry,
# and may not run past 90 days after the day of the scan.
# Usage: scan-image.sh <image.tar>
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TAR=${1:?usage: scan-image.sh <image.tar>}
[ -f "$TAR" ] || { echo "scan-image: $TAR is not a file" >&2; exit 2; }
TRIVY=aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
EXCEPTIONS=${CONSOLE_VULN_EXCEPTIONS:-$ROOT/scripts/ci/vuln-exceptions.txt}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
chmod 700 "$WORK"

TODAY=$(date -u +%F)
python3 -I - "$EXCEPTIONS" "$TODAY" "$WORK/ignore" <<'PY'
import datetime, re, sys
path, today, out = sys.argv[1:]
day = datetime.date.fromisoformat(today)
limit = day + datetime.timedelta(days=90)
live, bad = [], []
for n, line in enumerate(open(path, encoding="utf-8"), 1):
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    parts = line.split(None, 2)
    expiry = None
    if len(parts) == 3 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[1]):
        try:
            expiry = datetime.date.fromisoformat(parts[1])
        except ValueError:
            pass
    if len(parts) < 3 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[1]):
        bad.append(f"{path}:{n}: expected `<id> <expiry YYYY-MM-DD> <reason>`")
    elif expiry is None:
        bad.append(f"{path}:{n}: the expiry {parts[1]} of {parts[0]} is not a date")
    elif expiry > limit:
        bad.append(f"{path}:{n}: the exception for {parts[0]} runs to {parts[1]}, more than 90 days after today ({today})")
    elif expiry < day:
        bad.append(f"{path}:{n}: the exception for {parts[0]} expired on {parts[1]}")
    else:
        live.append(parts[0])
        print(f"scan-image: exception {parts[0]} until {parts[1]}: {parts[2]}")
for b in bad:
    print(f"scan-image: {b}", file=sys.stderr)
open(out, "w").write("".join(i + "\n" for i in live))
sys.exit(1 if bad else 0)
PY
cp "$TAR" "$WORK/image.tar"
echo "scan-image: $TRIVY on $(basename "$TAR")"
P=${CONSOLE_RUN_PREFIX:-console-scan-$$}
LABEL=${CONSOLE_RUN_LABEL:-ucm.console.scan=$P}
docker run --rm --name "$P-scan" --label "$LABEL" --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --memory 2g \
  -v "$WORK:/work" -e TRIVY_CACHE_DIR=/work/cache -e TRIVY_NO_PROGRESS=true \
  "$TRIVY" image --input /work/image.tar --scanners vuln --severity CRITICAL --ignore-unfixed --ignorefile /work/ignore \
  --exit-code 1 </dev/null
