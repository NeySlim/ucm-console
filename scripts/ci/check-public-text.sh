#!/usr/bin/env bash
# No em dash in README.md, CHANGELOG.md, docs/ or locale files; no Co-authored-by trailer in the commits
# of the pushed branch (BASE, default origin/main). Usage: check-public-text.sh [root]
set -euo pipefail
ROOT=${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
status=0
files=()
for p in README.md CHANGELOG.md; do [ -f "$ROOT/$p" ] && files+=("$ROOT/$p"); done
while IFS= read -r f; do files+=("$f"); done < <(
  { [ -d "$ROOT/docs" ] && find "$ROOT/docs" -type f; \
    find "$ROOT" \( -path '*/node_modules' -o -path '*/.git' \) -prune -o -type d \( -name locales -o -name locale -o -name i18n \) -print0 2>/dev/null | xargs -0 -r -I{} find {} -type f; } | sort -u)
for f in "${files[@]}"; do
  if grep -n $'\xe2\x80\x94' "$f" >&2; then echo "em dash in ${f#"$ROOT"/}" >&2; status=1; fi
done
if git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  base=${BASE:-origin/main}
  if git -C "$ROOT" rev-parse -q --verify "$base" >/dev/null; then range="$base..HEAD"; else range="HEAD"; fi
  if git -C "$ROOT" log --format=%B "$range" | grep -qiE '^co-authored-by:'; then
    echo "Co-authored-by trailer in the commits of $range" >&2; status=1
  fi
fi
exit $status
