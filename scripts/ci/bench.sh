#!/usr/bin/env bash
# The bench of real UCM instances: starts the instances of scripts/bench/plan.json with docker compose, prepares
# them through their API (scripts/bench/seed.py), then plays backend/tests/bench in a test container of the run's
# network, while it serves the command channel (stop, kill, start, new-cert). Runs on the host, never in a container.
# Everything carries $CONSOLE_RUN_PREFIX (a random prefix when unset) and $CONSOLE_RUN_LABEL, nothing is published,
# the network is internal, no container gets the Docker socket, and everything is removed at the exit.
# Images: the published tags of the plan; `dev` is $CONSOLE_UCM_DEV_IMAGE when given, else the published 3.5.
# Usage: scripts/ci/bench.sh [tests/bench/test_x.py ...]   (default: the plan's tests)
set -u
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
for a in "$@"; do
  [[ "$a" =~ ^tests/[A-Za-z0-9_./-]+\.py(::[A-Za-z0-9_.\[\]-]+)*$ ]] || { echo "bench: '$a' is not a test path tests/...py" >&2; exit 2; }
done
T0=$(date +%s)
P=${CONSOLE_RUN_PREFIX:-ucm-console-bench-$(head -c6 /dev/urandom | od -An -tx1 | tr -d ' \n')}
LABEL=${CONSOLE_RUN_LABEL:-ucm.console.bench=$P}
DEV=${CONSOLE_UCM_DEV_IMAGE:-${CONSOLE_BENCH_DEV_IMAGE:-}}
OWN_RUN=0
if [ -n "${CONSOLE_RUN_DIR:-}" ]; then RUN=$CONSOLE_RUN_DIR; else RUN=$(mktemp -d); OWN_RUN=1; fi
W=$(mktemp -d "$RUN/bench.XXXXXX")
chmod 711 "$W"
CHAN=$RUN/channel
OUT=$W/out
mkdir -p "$CHAN" "$OUT"
# the seed and test containers run as uid 1001
chown 1001:1001 "$CHAN" "$OUT" 2>/dev/null || chmod 777 "$CHAN" "$OUT"
chmod 700 "$OUT" 2>/dev/null
[ "$(stat -c %u "$OUT")" = 1001 ] || chmod 777 "$OUT"
IMG=$P-tests:run
NET=$P-net
CHANNEL_PID=

say() { echo "[$(date +%H:%M:%S)] bench: $*"; }
dc() { docker compose -p "$P" -f "$W/compose.json" "$@"; }

# Every line printed goes through here: the run's secrets (passwords, keys) never reach the log
scrub() {
  python3 -I -u -c '
import json, sys
secrets = set()
def load():
    try:
        secrets.update(l.strip() for l in open(sys.argv[1]) if l.strip())
    except OSError:
        pass
    try:
        for inst in json.load(open(sys.argv[2])).values():
            secrets.add(inst.get("admin_password") or "")
            secrets.update(k.get("key") or "" for k in inst.get("keys", {}).values())
    except (OSError, ValueError, AttributeError):
        pass
    secrets.discard("")
load()
for line in sys.stdin:
    if not secrets or "ucm_ak_" in line:
        load()
    for s in secrets:
        line = line.replace(s, "***")
    sys.stdout.write(line)
' "$W/scrub.txt" "$OUT/seed.json"
}

cleanup() {
  [ -n "$CHANNEL_PID" ] && kill "$CHANNEL_PID" 2>/dev/null
  docker rm -f -v "$P-build" "$P-seed" "$P-tests" >/dev/null 2>&1
  [ -f "$W/compose.json" ] && dc down -v --remove-orphans -t 5 >/dev/null 2>&1
  docker network rm "$NET" >/dev/null 2>&1
  docker rmi -f "$IMG" >/dev/null 2>&1
  rm -rf "$W"
  [ "$OWN_RUN" = 1 ] && rm -rf "$RUN"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# --- the plan: compose file, secrets, instances
python3 -I "$ROOT/scripts/bench/compose.py" "$ROOT/scripts/bench/plan.json" "$W" "$P" "$LABEL" "$DEV" || exit 2
while read -r lb; do
  [ -n "$lb" ] || continue
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj "/CN=$lb" \
    -addext "subjectAltName=DNS:$lb" -keyout "$W/$lb-lb.key" -out "$W/$lb-lb.crt" </dev/null >/dev/null 2>&1 || { echo "bench: openssl failed" >&2; exit 2; }
  # HAProxy runs as uid 99: the balancer's own throwaway key, readable by it
  cat "$W/$lb-lb.crt" "$W/$lb-lb.key" > "$W/$lb-lb.pem"; chmod 644 "$W/$lb-lb.pem"; rm -f "$W/$lb-lb.key"
done < "$W/balancers.txt"
say "prefix $P; instances: $(python3 -I -c 'import json, sys
print(", ".join("%s=%s/%s%s" % (k, v["image"], v["database"], "/HA" if v["balancer"] else "")
                for k, v in json.load(open(sys.argv[1])).items()))' "$W/instances.json")"

# --- images: the plan's (pulled when missing), and the test image built from the locks of the tree
while read -r image; do
  [ -n "$image" ] || continue
  docker image inspect "$image" >/dev/null 2>&1 && continue
  say "pulling $image"
  docker pull -q "$image" </dev/null >/dev/null || { echo "bench: $image cannot be pulled (dev: set CONSOLE_UCM_DEV_IMAGE until 3.5 is published)" >&2; exit 2; }
done < "$W/images.txt"
CTX=$W/image
mkdir -p "$CTX/req/requirements.d"
cp "$ROOT"/backend/requirements*.txt "$ROOT"/backend/requirements*.lock "$CTX/req/" 2>/dev/null
cp "$ROOT"/backend/requirements.d/*.txt "$CTX/req/requirements.d/" 2>/dev/null
say "building the test image"
# one named, labelled container committed as the image: a Dockerfile build would leave unnamed intermediate
# containers outside the prefix (legacy builder), and BuildKit is not on every host
docker run --name "$P-build" --label "$LABEL" --security-opt no-new-privileges --memory 4g \
  -e PIP_NO_CACHE_DIR=1 -e PIP_DISABLE_PIP_VERSION_CHECK=1 -v "$CTX/req:/req:ro" python:3.13-trixie sh -ec '
    cd /req; python -m venv /opt/venv
    if [ -f requirements-dev.lock ]; then /opt/venv/bin/pip install -q --require-hashes -r requirements-dev.lock
    else /opt/venv/bin/pip install -q -r requirements-dev.txt; fi
    for f in requirements.d/*.txt; do if [ -f "$f" ]; then /opt/venv/bin/pip install -q -r "$f"; fi; done
    useradd -u 1001 -m bench' </dev/null >/dev/null || { echo "bench: test image build failed" >&2; exit 2; }
docker commit --change 'ENV PYTHONDONTWRITEBYTECODE=1 LC_ALL=C.UTF-8 PIP_NO_CACHE_DIR=1' \
  --change 'ENV PATH=/opt/venv/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin' \
  --change 'CMD ["python3"]' "$P-build" "$IMG" >/dev/null || { echo "bench: test image commit failed" >&2; exit 2; }
docker rm -f -v "$P-build" >/dev/null 2>&1

# --- the instances
say "starting the instances"
if ! dc up -d --wait --wait-timeout 1500 >"$W/up.log" 2>&1; then
  scrub < "$W/up.log" | tail -n 20
  dc ps -a --format '{{.Name}} {{.State}} {{.Health}}' 2>/dev/null
  for s in $(python3 -I -c 'import json,sys; print(" ".join(n["service"] for n in json.load(open(sys.argv[1]))))' "$W/nodes.json"); do
    echo "--- last lines of $s"; dc logs --no-color --tail 25 "$s" 2>&1 | scrub
  done
  echo "bench: the instances did not start"; exit 2
fi
say "instances healthy after $(( $(date +%s) - T0 ))s"

run_in_net() { # <name> [docker run options] -- <command...>: a container of the run's network, as uid 1001
  local name=$1; shift
  local opts=()
  while [ "$1" != "--" ]; do opts+=("$1"); shift; done; shift
  docker run --rm --name "$P-$name" --network "$NET" --label "$LABEL" --user 1001:1001 --init \
    --security-opt no-new-privileges --memory 4g -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
    --env-file "$W/tests.env" -e "BENCH_REQUIRED=${BENCH_REQUIRED:-0}" -v "$ROOT:/work:ro" "${opts[@]}" "$IMG" "$@"
}

# --- seed, then age the keys UCM's API cannot make already expired
say "seeding the instances through their API"
run_in_net seed -v "$OUT:/bench" -- python -I /work/scripts/bench/seed.py 2>&1 | scrub
[ "${PIPESTATUS[0]}" = 0 ] || { echo "bench: seeding failed"; exit 2; }
python3 -I - "$OUT/seed.json" "$W/nodes.json" > "$W/aging.txt" <<'PY'
import json, sys
seed = json.load(open(sys.argv[1]))
for node in json.load(open(sys.argv[2])):
    key = seed.get(node["instance"], {}).get("keys", {}).get("expired")
    if key and node["database"] == "sqlite" and isinstance(key.get("id"), int):
        print(node["service"], key["id"])
PY
# </dev/null: exec reads its standard input, which is this loop's list
while read -r svc kid; do
  dc exec -T "$svc" python3 -I -c 'import sqlite3, sys
c = sqlite3.connect("/opt/ucm/data/ucm.db", timeout=30)
n = c.execute("UPDATE api_keys SET expires_at = datetime(\"now\", \"-1 day\") WHERE id = ?", (int(sys.argv[1]),)).rowcount
c.commit(); sys.exit(0 if n == 1 else 1)' "$kid" </dev/null || { echo "bench: the expired key of $svc could not be aged"; exit 2; }
done < "$W/aging.txt"

# --- the command channel: <n>.req holds "<verb> <name>", answered by <n>.done (ok, refused: ..., failed: ...)
wait_healthy() { # <service>: up to 300 s
  local cid i
  cid=$(dc ps -a -q "$1")
  for i in $(seq 1 150); do
    [ "$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$cid" 2>/dev/null)" = healthy ] && return 0
    sleep 2
  done
  return 1
}
channel_do() { # <verb> <name>
  local verb=$1 name=$2 targets s
  case "$verb" in stop|kill|start|new-cert) ;; *) echo "refused: verbs are stop, kill, start, new-cert"; return;; esac
  targets=$(awk -v n="$name" '$1 == n { $1 = ""; print }' "$W/targets.txt")
  [ -n "$targets" ] || { echo "refused: unknown name ${name:0:40}"; return; }
  for s in $targets; do
    case "$verb" in
      stop) dc stop -t 45 "$s" >/dev/null 2>&1 || { echo "failed: stop $s"; return; };;
      kill) dc kill -s KILL "$s" >/dev/null 2>&1 || { echo "failed: kill $s"; return; };;
      start) dc start "$s" >/dev/null 2>&1 || { echo "failed: start $s"; return; };;
      new-cert)
        # a new key, not only a new certificate: the entrypoint draws one when both files are gone
        dc exec -T "$s" rm -f /opt/ucm/data/https_cert.pem /opt/ucm/data/https_key.pem >/dev/null 2>&1 \
          && dc restart -t 45 "$s" >/dev/null 2>&1 || { echo "failed: new-cert $s"; return; };;
    esac
  done
  if [ "$verb" = start ] || [ "$verb" = new-cert ]; then
    for s in $targets; do wait_healthy "$s" || { echo "failed: $s did not answer after $verb"; return; }; done
  fi
  echo ok
}
serve_channel() {
  local req n line answer
  while :; do
    for req in "$CHAN"/*.req; do
      [ -e "$req" ] || continue
      n=${req##*/}; n=${n%.req}
      [[ "$n" =~ ^[0-9]{1,9}$ ]] && [ ! -e "$CHAN/$n.done" ] || continue
      line=$(head -c 256 "$req" | tr -cd 'a-z0-9 \n-')
      # shellcheck disable=SC2086
      set -- $line
      if [ $# -ne 2 ]; then answer="refused: one verb and one name"; else answer=$(channel_do "$1" "$2"); fi
      say "channel $n: ${line:0:60} -> $answer"
      printf '%s\n' "$answer" > "$CHAN/.$n.done.tmp" && chmod 644 "$CHAN/.$n.done.tmp" && mv -f "$CHAN/.$n.done.tmp" "$CHAN/$n.done"
    done
    sleep 0.3
  done
}
serve_channel &
CHANNEL_PID=$!

# --- the tests
TESTS=("$@")
if [ ${#TESTS[@]} -eq 0 ]; then mapfile -t TESTS < "$W/tests.txt"; fi
[ ${#TESTS[@]} -gt 0 ] || TESTS=(tests/bench)
say "tests: ${TESTS[*]}"
run_in_net tests -v "$CHAN:/channel" -v "$OUT:/bench:ro" -w /work/backend -- \
  pytest -p no:cacheprovider -rfEs -q "${TESTS[@]}" 2>&1 | scrub
RC=${PIPESTATUS[0]}
say "exit $RC in $(( $(date +%s) - T0 ))s"
exit "$RC"
