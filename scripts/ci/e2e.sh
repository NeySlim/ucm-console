#!/usr/bin/env bash
# End-to-end tests of the interface (Playwright, Chromium). Arguments go to `playwright test`.
# CONSOLE_E2E_MODE=static (default): the built interface served alone by `vite preview`, every /api/v1 call
# answered by the test (frontend/e2e/support/static.js).
# CONSOLE_E2E_CHROMIUM: a Chromium to use instead of the one Playwright downloads.
set -euo pipefail
mode=${CONSOLE_E2E_MODE:-static}
cd "$(dirname "$0")/../../frontend"
case $mode in
  static) ;;
  *) echo "e2e.sh: unknown mode '$mode' (static)" >&2; exit 2 ;;
esac
[ -d node_modules ] || npm ci --no-audit --no-fund
npm run build
if [ -z "${CONSOLE_E2E_CHROMIUM:-}" ] && ! npx playwright install chromium; then
  for candidate in /usr/bin/chromium /usr/bin/chromium-browser; do
    if [ -x "$candidate" ]; then export CONSOLE_E2E_CHROMIUM=$candidate; break; fi
  done
  [ -n "${CONSOLE_E2E_CHROMIUM:-}" ] || { echo "e2e.sh: no Chromium to run the tests" >&2; exit 2; }
fi
exec npx playwright test "$@"
