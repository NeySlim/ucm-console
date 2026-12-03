#!/usr/bin/env bash
# Every `uses:` of a workflow or composite action is pinned by a full 40-hex SHA with its version in a comment.
# Usage: check-action-pins.sh [root]
set -euo pipefail
ROOT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
status=0
while IFS= read -r file; do
  while IFS= read -r line; do
    ref=$(printf '%s' "$line" | sed -E 's/^[[:space:]]*-?[[:space:]]*uses:[[:space:]]*//; s/[[:space:]]+#.*$//; s/["'"'"']//g')
    case "$ref" in ./*) continue;; esac
    if ! printf '%s' "$ref" | grep -qE '@[0-9a-f]{40}$'; then
      echo "$file: not pinned by a full SHA: $ref" >&2; status=1
    elif ! printf '%s' "$line" | grep -qE '#[[:space:]]*v?[0-9]+(\.[0-9]+)*'; then
      echo "$file: no version comment: $ref" >&2; status=1
    fi
  done < <(grep -E '^[[:space:]]*-?[[:space:]]*uses:' "$file" || true)
done < <(find "$ROOT/.github" \( -name '*.yml' -o -name '*.yaml' \) -type f 2>/dev/null | sort)
exit $status
