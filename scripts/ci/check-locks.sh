#!/usr/bin/env bash
# The committed locks match their sources (digest in the header), carry hashes, and no
# backend/requirements.d/*.txt fragment is left unfolded. Usage: check-locks.sh [root]
set -euo pipefail
ROOT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
B="$ROOT/backend"
status=0
for f in "$B"/requirements.d/*.txt; do
  [ -e "$f" ] || continue
  echo "fragment not folded into requirements.txt: ${f#"$ROOT"/}" >&2; status=1
done
check() { # <lock> <files>
  local lock=$1; shift
  if [ ! -f "$B/$lock" ]; then echo "missing $lock" >&2; status=1; return; fi
  local want have
  want=$(cd "$B" && cat "$@" | sha256sum | cut -d' ' -f1)
  have=$(sed -n 's/^# source-sha256: //p' "$B/$lock" | head -n1)
  if [ "$want" != "$have" ]; then echo "$lock is stale: run scripts/ci/lock.sh" >&2; status=1; fi
  grep -q -- '--hash=sha256:' "$B/$lock" || { echo "$lock carries no hashes" >&2; status=1; }
}
check requirements.lock requirements.txt
check requirements-dev.lock requirements.txt requirements-dev.txt
exit $status
