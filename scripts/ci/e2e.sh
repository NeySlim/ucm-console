#!/usr/bin/env bash
# End-to-end tests of the interface (Playwright, Chromium). Arguments go to `playwright test`.
# CONSOLE_E2E_MODE:
#   static  the built interface served alone by `vite preview`, every /api/v1 call answered by the test
#           (frontend/e2e/support/static.js);
#   real    the console itself on a new base: migrate, a first console_admin by the CLI (random temporary
#           password), served over HTTPS on 127.0.0.1 with the loopback seam and fake instances
#           (backend/tests/support/serve_with_seam.py); only the specs of the real console run;
#   fleet   the real console in front of the simulated fleet (frontend/e2e/fleet): the mockup's twelve instances
#           served, enrolled by the API and read by the collector for several rounds; the fleet specs run;
#   all     (default) static and real, then fleet with a console started again in front of the simulated fleet;
#           with spec arguments, static and real only.
# CONSOLE_E2E_CHROMIUM: a Chromium to use instead of the one Playwright downloads.
set -euo pipefail
mode=${CONSOLE_E2E_MODE:-all}
cd "$(dirname "$0")/../../frontend"
case $mode in
  static|real|fleet|all) ;;
  *) echo "e2e.sh: unknown mode '$mode' (static, real, fleet, all)" >&2; exit 2 ;;
esac
[ -d node_modules ] || npm ci --no-audit --no-fund
npm run build
if [ -z "${CONSOLE_E2E_CHROMIUM:-}" ] && ! npx playwright install chromium; then
  for candidate in /usr/bin/chromium /usr/bin/chromium-browser; do
    if [ -x "$candidate" ]; then export CONSOLE_E2E_CHROMIUM=$candidate; break; fi
  done
  [ -n "${CONSOLE_E2E_CHROMIUM:-}" ] || { echo "e2e.sh: no Chromium to run the tests" >&2; exit 2; }
fi

console_pid=
work=
stop_console() {
  if [ -n "$console_pid" ]; then kill "$console_pid" 2>/dev/null || true; wait "$console_pid" 2>/dev/null || true; fi
  if [ -n "$work" ]; then rm -rf "$work"; fi
  console_pid= work=
}

# The real console: its own data directory, key and base, removed at the exit
start_console() {
  local py backend port out
  py=${CONSOLE_E2E_PYTHON:-$(command -v python3 || command -v python)}
  backend=$(cd ../backend && pwd)
  port=${CONSOLE_E2E_CONSOLE_PORT:-8443}
  work=$(mktemp -d)
  trap stop_console EXIT
  export CONSOLE_E2E_PYTHON=$py CONSOLE_E2E_BACKEND=$backend
  export CONSOLE_DATA_DIR=$work/data CONSOLE_BIND=127.0.0.1:$port CONSOLE_WORKERS=1
  export CONSOLE_FRONTEND_DIST=$PWD/dist
  # each test signs in from an address of its own (X-Forwarded-For): no lockout or rate limit crosses tests
  export CONSOLE_TRUSTED_PROXIES=127.0.0.1/32
  CONSOLE_KEY_ENCRYPTION_KEY=$(cd "$backend" && "$py" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
  export CONSOLE_KEY_ENCRYPTION_KEY
  (cd "$backend" && "$py" -m ucm_console migrate) >/dev/null
  out=$(cd "$backend" && "$py" -m ucm_console create-admin --username admin --display-name "Dana Martin" 2>/dev/null)
  CONSOLE_E2E_ADMIN_PASSWORD=$(printf '%s\n' "$out" | sed -n 's/.*(shown once): //p')
  [ -n "$CONSOLE_E2E_ADMIN_PASSWORD" ] || { echo "e2e.sh: create-admin gave no temporary password" >&2; exit 2; }
  export CONSOLE_E2E_ADMIN_USERNAME=admin CONSOLE_E2E_ADMIN_PASSWORD
  export CONSOLE_E2E_MANIFEST=$work/instances.json CONSOLE_E2E_CONTROL=$work/control
  # fake instances reached by names reserved for examples; the address guard stays whole
  if [ "$mode" = fleet ]; then
    (cd "$backend" && exec "$py" ../frontend/e2e/fleet/serve.py \
      --manifest "$CONSOLE_E2E_MANIFEST" --control "$CONSOLE_E2E_CONTROL") >"$work/console.log" 2>&1 &
  else
    local fakes=()
    for n in $(seq -w 1 12); do fakes+=(--fake "enroll-$n.example.com"); done
    (cd "$backend" && exec "$py" -m tests.support.serve_with_seam "${fakes[@]}" \
      --manifest "$CONSOLE_E2E_MANIFEST" --control "$CONSOLE_E2E_CONTROL") >"$work/console.log" 2>&1 &
  fi
  console_pid=$!
  export CONSOLE_E2E_URL=https://127.0.0.1:$port
  for _ in $(seq 1 120); do
    if curl -ksf "$CONSOLE_E2E_URL/health" >/dev/null 2>&1; then enrol_fleet; return 0; fi
    kill -0 "$console_pid" 2>/dev/null || break
    sleep 0.5
  done
  echo "e2e.sh: the console did not start" >&2
  tail -n 30 "$work/console.log" >&2
  exit 2
}

# the fleet is enrolled by the API, then read by the collector: the accounts the specs sign in with are kept
enrol_fleet() {
  [ "$mode" = fleet ] || return 0
  export CONSOLE_E2E_FLEET=$work/fleet-accounts.json
  "$CONSOLE_E2E_PYTHON" ../frontend/e2e/fleet/enroll.py --url "$CONSOLE_E2E_URL" --manifest "$CONSOLE_E2E_MANIFEST" \
    --control "$CONSOLE_E2E_CONTROL" --out "$CONSOLE_E2E_FLEET" || {
    echo "e2e.sh: the fleet was not enrolled" >&2
    tail -n 30 "$work/console.log" >&2
    exit 2
  }
}

projects=()
case $mode in
  static) unset CONSOLE_E2E_URL ;;
  real) start_console; projects=(--project=real) ;;
  fleet) start_console; projects=(--project=fleet --project=fleet-grid) ;;
  all) start_console ;;
esac
status=0
play() {
  local rc=0
  npx playwright test "$@" || rc=$?
  if [ "$rc" != 0 ] && [ -n "$work" ] && [ -f "$work/console.log" ]; then
    echo "--- console log (tail) ---" >&2
    tail -n 40 "$work/console.log" >&2
  fi
  [ "$rc" = 0 ] || status=$rc
}
# a run limited to some files plays only them, not the projects they depend on (fleet-grid on fleet)
deps=()
[ $# -eq 0 ] || deps=(--no-deps)
play "${projects[@]}" "${deps[@]}" "$@"
# the whole suite also plays the simulated fleet, which needs a console of its own
if [ "$mode" = all ] && [ $# -eq 0 ]; then
  stop_console
  mode=fleet
  start_console
  play --project=fleet --project=fleet-grid
fi
exit "$status"
