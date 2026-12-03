#!/usr/bin/env bash
# Frontend checks: lint, unit tests, build, and check:i18n once the package defines it.
# Dependencies are installed beforehand with `npm ci`. vitest fails when it finds no test file.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT/frontend"
npm run lint
npm test
npm run build
if node -e 'process.exit(require("./package.json").scripts?.["check:i18n"] ? 0 : 1)'; then
  npm run check:i18n
fi
