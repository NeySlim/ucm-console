#!/usr/bin/env bash
# Every `uses:` of a workflow or composite action is pinned by a full 40-hex SHA with its version in a comment,
# and every container image (`image:` of a service or a container) by its sha256 digest, with its version too.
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
  while IFS= read -r line; do
    ref=$(printf '%s' "$line" | sed -E 's/^[[:space:]]*-?[[:space:]]*(image|container):[[:space:]]*//; s/[[:space:]]+#.*$//; s/["'"'"']//g')
    if ! printf '%s' "$ref" | grep -qE '@sha256:[0-9a-f]{64}$'; then
      echo "$file: image not pinned by its sha256 digest: $ref" >&2; status=1
    elif ! printf '%s' "$line" | grep -qE '#[[:space:]]*v?[0-9]+(\.[0-9]+)*'; then
      echo "$file: no version comment: $ref" >&2; status=1
    fi
  done < <(grep -E '^[[:space:]]*-?[[:space:]]*(image:[[:space:]]*[^[:space:]#]|container:[[:space:]]*[^[:space:]#])' "$file" || true)
done < <(find "$ROOT/.github" \( -name '*.yml' -o -name '*.yaml' \) -type f 2>/dev/null | sort)
exit $status
