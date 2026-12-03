#!/usr/bin/env bash
# Compares the files copied from UCM (frontend/src/styles/SOURCE) with their originals at the recorded commit.
# Usage: scripts/check-ucm-styles.sh <path of an UCM clone that has the commit>
set -euo pipefail
ucm=${1:?usage: $0 <UCM clone>}
root=$(cd "$(dirname "$0")/.." && pwd)
source_file=$root/frontend/src/styles/SOURCE
commit=$(sed -n 's/^commit \([0-9a-f]\{40\}\)$/\1/p' "$source_file")
[ -n "$commit" ] || { echo "no commit line in $source_file" >&2; exit 2; }
git -C "$ucm" cat-file -e "$commit^{commit}" 2>/dev/null || { echo "$ucm does not have commit $commit (fetch it first)" >&2; exit 2; }
status=0
count=0
while read -r theirs ours; do
  case $theirs in ''|'#'*|commit) continue;; esac
  count=$((count + 1))
  if [ ! -f "$root/$ours" ]; then
    echo "missing: $ours"; status=1; continue
  fi
  if ! git -C "$ucm" cat-file -e "$commit:$theirs" 2>/dev/null; then
    echo "not in UCM at ${commit:0:12}: $theirs"; status=1; continue
  fi
  if ! git -C "$ucm" show "$commit:$theirs" | cmp -s - "$root/$ours"; then
    echo "differs from UCM ${commit:0:12}: $ours"; status=1
  fi
done < "$source_file"
[ "$status" = 0 ] && echo "$count files identical to UCM ${commit:0:12}"
exit $status
