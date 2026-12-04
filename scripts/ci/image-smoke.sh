#!/usr/bin/env bash
# Builds the image, starts it with the compose example (SQLite, or PostgreSQL with `postgres`) and checks the
# invariants of the image. Every line `check: <name>: ok|FAILED`; exit 1 when one failed.
# Everything created carries $CONSOLE_RUN_PREFIX (a random prefix when unset) and is removed at the exit.
# No port is published: the console is reached from a control container on the run's network.
# CONSOLE_IMAGE_EXPORT=<file> keeps a copy of the exported image tar there (default $CONSOLE_RUN_DIR/image.tar
# when the run has a directory), for scripts/ci/scan-image.sh.
# CONSOLE_SMOKE_IMAGE=<name>@sha256:<digest> plays that pushed image instead of building the tree.
# Usage: scripts/ci/image-smoke.sh [postgres]
set -u
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
MODE=${1:-sqlite}
case "$MODE" in sqlite|postgres) ;; *) echo "usage: $0 [postgres]" >&2; exit 2;; esac
SOURCE=${CONSOLE_SMOKE_IMAGE:-}
if [ -n "$SOURCE" ] && ! printf '%s' "$SOURCE" | grep -qxE '[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}'; then
  echo "image-smoke: CONSOLE_SMOKE_IMAGE must name an image by its sha256 digest" >&2; exit 2
fi
P=${CONSOLE_RUN_PREFIX:-console-smoke-$(head -c6 /dev/urandom | od -An -tx1 | tr -d ' \n')}
LABEL=${CONSOLE_RUN_LABEL:-ucm.console.smoke=$P}
LABEL_KEY=${LABEL%%=*}; LABEL_VAL=${LABEL#*=}
IMAGE=$P-console:smoke
NET=${P}_default
CERTS=$P-certs
WORK=$(mktemp -d "${CONSOLE_RUN_DIR:-${TMPDIR:-/tmp}}/smoke.XXXXXX")
chmod 700 "$WORK"
if [ "$MODE" = postgres ]; then COMPOSE=docker-compose.postgres.yml; else COMPOSE=docker-compose.yml; fi
FAILED=0

export CONSOLE_IMAGE=$IMAGE
export CONSOLE_DB_PASSWORD=$(head -c16 /dev/urandom | od -An -tx1 | tr -d ' \n')
unset CONSOLE_KEY_ENCRYPTION_KEY CONSOLE_TLS_CERT CONSOLE_TLS_KEY CONSOLE_PORT

check() { # <name> <exit code>
  if [ "$2" = 0 ]; then echo "check: $1: ok"; else echo "check: $1: FAILED"; FAILED=1; fi
}

# The override takes the published port away and labels what compose creates
write_override() { # <file> [certificate directory volume]
  {
    echo "services:"
    echo "  console:"
    echo "    ports: !reset []"
    echo "    labels: {$LABEL_KEY: \"$LABEL_VAL\"}"
    if [ -n "${2:-}" ]; then
      echo "    environment: {CONSOLE_TLS_CERT: /certs/tls.crt, CONSOLE_TLS_KEY: /certs/tls.key}"
      echo "    volumes: [\"$2:/certs:ro\"]"
    fi
    if [ "$MODE" = postgres ]; then echo "  postgres:"; echo "    labels: {$LABEL_KEY: \"$LABEL_VAL\"}"; fi
    echo "networks:"
    echo "  default: {labels: {$LABEL_KEY: \"$LABEL_VAL\"}}"
    echo "volumes:"
    echo "  data: {labels: {$LABEL_KEY: \"$LABEL_VAL\"}}"
    [ "$MODE" = postgres ] && echo "  pgdata: {labels: {$LABEL_KEY: \"$LABEL_VAL\"}}"
    if [ -n "${2:-}" ]; then echo "  $2: {external: true}"; fi
  } > "$1"
}
OVERRIDE=$WORK/override.yml
write_override "$OVERRIDE"
CERT_OVERRIDE=$WORK/override-cert.yml
write_override "$CERT_OVERRIDE" "$CERTS"

dc() { docker compose -p "$P" -f "$ROOT/$COMPOSE" -f "$1" "${@:2}"; }
up() { dc "$1" up -d --no-build "${@:2}"; }

cleanup() {
  dc "$CERT_OVERRIDE" down -v --remove-orphans >/dev/null 2>&1
  dc "$OVERRIDE" down -v --remove-orphans >/dev/null 2>&1
  docker volume rm -f "$CERTS" >/dev/null 2>&1
  docker rmi -f "$IMAGE" >/dev/null 2>&1
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# --- control container: Python of the image itself, on the run's network, nothing published
read -r -d '' PY_GET <<'PY'
import ssl, sys, urllib.error, urllib.request
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
data = sys.argv[2].encode() if len(sys.argv) > 2 else None
req = urllib.request.Request(sys.argv[1], data=data, headers={"Content-Type": "application/json"} if data else {})
try:
    r = urllib.request.urlopen(req, context=ctx, timeout=5)
    print(r.status, r.read().decode())
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode())
except Exception as e:
    print(0, type(e).__name__); sys.exit(1)
PY
read -r -d '' PY_FINGERPRINT <<'PY'
import hashlib, ssl, sys
host, port = sys.argv[1].rsplit(":", 1)
print(hashlib.sha256(ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate((host, int(port))))).hexdigest())
PY
read -r -d '' PY_MAKE_CERT <<'PY'
import datetime, hashlib, os
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
key = ec.generate_private_key(ec.SECP256R1())
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "provided.smoke")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("console")]), critical=False)
        .sign(key, hashes.SHA256()))
open("/certs/tls.crt", "wb").write(cert.public_bytes(serialization.Encoding.PEM))
fd = os.open("/certs/tls.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
os.write(fd, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
print(hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest())
PY

ctl() { # <python code> [arguments]: runs on the run's network, read-only, no capability
  local code=$1; shift
  docker run --rm --name "$P-ctl-$(date +%s%N)" --network "$NET" --read-only --cap-drop ALL \
    --security-opt no-new-privileges --label "$LABEL" --entrypoint python "$IMAGE" -I -c "$code" "$@"
}
exec_in() { dc "$OVERRIDE" exec -T console "$@"; }
console_id() { dc "$1" ps -q console; }

wait_health() { # <override>: up to 120 s
  local i
  for i in $(seq 1 60); do
    if ctl "$PY_GET" https://console:9443/health 2>/dev/null | grep -q '^200 '; then return 0; fi
    [ "$(docker inspect -f '{{.State.Status}}' "$(console_id "$1")" 2>/dev/null)" = running ] || return 1
    sleep 2
  done
  return 1
}

# --- build (contexts that Docker reads: the tree itself, filtered by .dockerignore)
echo "image-smoke: mode $MODE, prefix $P"
if [ -n "$SOURCE" ]; then
  # the pushed image itself, under the run's local name; the cleanup removes only that name
  docker pull -q "$SOURCE" >/dev/null && docker tag "$SOURCE" "$IMAGE"
  check "pushed image pulled" $?
else
  docker build -q -t "$IMAGE" "$ROOT" >/dev/null
  check "image builds" $?
fi
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "image-smoke: no image, nothing to play"; exit 1; }

if [ "$MODE" = postgres ]; then
  # no default for the database password: the start is refused when it is missing
  ( unset CONSOLE_DB_PASSWORD; dc "$OVERRIDE" config >/dev/null 2>&1 ); [ $? -ne 0 ]
  check "compose refuses to start without the database password" $?
fi

# a console that never answers ends the run: every later check would only repeat the failure
health_or_stop() { # <override> <check name>
  wait_health "$1"; local rc=$?
  check "$2" $rc
  if [ "$rc" != 0 ]; then
    echo "image-smoke: last lines of the console logs:"
    dc "$1" logs --no-color --tail 40 console 2>&1 | sed 's/^/  | /'
    echo "image-smoke: FAILED"
    exit 1
  fi
}

# --- first start
up "$OVERRIDE" >/dev/null 2>&1
health_or_stop "$OVERRIDE" "health answers"
CID=$(console_id "$OVERRIDE")

[ "$(exec_in id -u | tr -d '\r')" = 10001 ]; check "runs as a fixed non-root user" $?
[ "$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' "$CID")" = true ]; check "root filesystem is read-only" $?
[ "$(docker inspect -f '{{.HostConfig.CapDrop}}' "$CID")" = "[ALL]" ]; check "no capability" $?
[ "$(docker image inspect -f '{{len .Config.ExposedPorts}}' "$IMAGE")" = 1 ]; check "one exposed port" $?
[ -z "$(docker port "$CID")" ]; check "no port published" $?

[ "$(exec_in stat -c %a /data/master.key | tr -d '\r')" = 600 ]; check "master.key is created with mode 0600" $?
KEY_SUM=$(exec_in sha256sum /data/master.key | cut -d' ' -f1)
SELF_OK=0
[ "$(exec_in stat -c %a /data/https_key.pem | tr -d '\r')" = 600 ] || SELF_OK=1
FP1=$(ctl "$PY_FINGERPRINT" console:9443)
exec_in sh -c 'grep -q "BEGIN CERTIFICATE" /data/https_cert.pem' || SELF_OK=1
[ -n "$FP1" ] || SELF_OK=1
# a certificate that the volume holds is the one that is served
FILE_FP=$(exec_in python -I -c 'import hashlib,ssl;print(hashlib.sha256(ssl.PEM_cert_to_DER_cert(open("/data/https_cert.pem").read())).hexdigest())' | tr -d '\r')
[ "$FILE_FP" = "$FP1" ] || SELF_OK=1

exec_in sh -c '! find /app -name tests -o -name serve_with_seam.py | grep -q .'; check "image holds no tests" $?
exec_in sh -c 'for t in gcc cc make npm node git pip; do command -v $t >/dev/null && exit 1; done; ! python -m pip --version >/dev/null 2>&1'
check "no build tool in the image" $?

# --- first administrator, sign-in through the API
OUT=$(exec_in python -m ucm_console create-admin --username smoke 2>/dev/null)
TEMP_PW=$(printf '%s\n' "$OUT" | sed -n 's/.*temporary password (shown once): //p' | tr -d '\r')
[ -n "$TEMP_PW" ]; check "create-admin makes an account" $?
RESP=$(ctl "$PY_GET" https://console:9443/api/v1/auth/login "{\"username\":\"smoke\",\"password\":\"$TEMP_PW\"}")
printf '%s' "$RESP" | grep -q '^200 '; check "sign-in answers through the API" $?

# --- logs hold no secret
LOGS=$(dc "$OVERRIDE" logs console 2>&1)
KEY_VALUE=$(exec_in cat /data/master.key | tr -d '\r\n')
# an empty secret proves nothing: the check fails rather than search for it
LEAK=0
for s in "$KEY_VALUE" "$TEMP_PW" "$CONSOLE_DB_PASSWORD"; do
  if [ -z "$s" ]; then LEAK=1; echo "image-smoke: a searched secret is empty"; continue; fi
  printf '%s' "$LOGS" | grep -qF -- "$s" && LEAK=1
done
[ "$LEAK" = 0 ]; check "no secret in startup logs" $?

# --- layers: names and contents of every layer of the exported image, and the history
SAVE=$WORK/image.tar
docker save -o "$SAVE" "$IMAGE" && mkdir "$WORK/export" && tar -xf "$SAVE" -C "$WORK/export"
EXPORT=${CONSOLE_IMAGE_EXPORT:-${CONSOLE_RUN_DIR:+$CONSOLE_RUN_DIR/image.tar}}
[ -z "$EXPORT" ] || cp "$SAVE" "$EXPORT"
HISTORY=$(docker history --no-trunc --format '{{.CreatedBy}}' "$IMAGE")
printf '%s\n' "$HISTORY" > "$WORK/history.txt"
python3 -I - "$WORK/export" "$WORK/history.txt" "$KEY_VALUE" "$TEMP_PW" "$CONSOLE_DB_PASSWORD" <<'PY'
import json, os, re, sys, tarfile

root, history, *secrets = sys.argv[1:]
if not all(secrets):
    print("layers: a searched secret is empty")
    sys.exit(1)
secrets = [s.encode() for s in secrets]
names = re.compile(r"(^|/)(\.git(/|$)|\.env(\..*)?$|master\.key(\..*)?$|https_(cert|key)\.pem$|[^/]+\.db$|node_modules(/|$))")
named_secret = re.compile(rb"(PASSWORD|SECRET|TOKEN|ENCRYPTION_KEY)=\S")
bad = []


def layers():
    top = os.path.join(root, "manifest.json")
    if os.path.exists(top):
        for entry in json.load(open(top)):
            for layer in entry["Layers"]:
                if os.path.exists(os.path.join(root, layer)):
                    yield os.path.join(root, layer)
        return
    blob = lambda d: os.path.join(root, "blobs", d.replace(":", "/"))
    seen = set()

    def walk(digest):
        doc = json.load(open(blob(digest)))
        for m in doc.get("manifests", []):
            yield from walk(m["digest"])
        for layer in doc.get("layers", []):
            if layer["digest"] not in seen:
                seen.add(layer["digest"])
                yield blob(layer["digest"])
    for m in json.load(open(os.path.join(root, "index.json")))["manifests"]:
        yield from walk(m["digest"])


count = 0
for path in layers():
    count += 1
    with tarfile.open(path, "r:*") as tar:
        for member in tar:
            if names.search(member.name):
                bad.append(f"{os.path.basename(path)[:12]}: {member.name}")
            if member.isfile() and member.size < 8_000_000:
                data = tar.extractfile(member).read()
                if any(s in data for s in secrets):
                    bad.append(f"{os.path.basename(path)[:12]}: {member.name} holds a secret of the run")
hist = open(history, "rb").read()
if any(s in hist for s in secrets) or named_secret.search(hist):
    bad.append("docker history shows a secret")
if count == 0:
    bad.append("no layer found in the export")
for line in bad[:20]:
    print("layers:", line)
sys.exit(1 if bad else 0)
PY
check "no secret in layers" $?
[ -z "$(docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$IMAGE" | grep -Ei 'PASSWORD|SECRET|TOKEN|ENCRYPTION_KEY')" ]
check "no secret in the default variables" $?

# the record of applied migrations (version, name, date) read from the console's own database (PYTHONPATH, so no -I)
read -r -d '' PY_MIGRATIONS <<'PY'
from sqlalchemy import text
from ucm_console import config, db
engine = db.make_engine(config.load_config().database_url)
with engine.connect() as conn:
    for row in conn.execute(text("SELECT version, name, applied_at FROM _migrations ORDER BY version")):
        print(*row)
PY
MIGRATIONS1=$(exec_in python -c "$PY_MIGRATIONS" | tr -d '\r')

# --- stop on SIGTERM, then a second start on the same volumes
T0=$(date +%s%N)
docker stop -t 10 "$CID" >/dev/null 2>&1
ELAPSED=$(( ($(date +%s%N) - T0) / 1000000 ))
echo "image-smoke: stop took ${ELAPSED} ms"
[ "$ELAPSED" -lt 10000 ] && [ "$(docker inspect -f '{{.State.ExitCode}}' "$CID")" != 137 ]; check "docker stop ends within 10 seconds" $?

up "$OVERRIDE" >/dev/null 2>&1
health_or_stop "$OVERRIDE" "second start answers"
FP2=$(ctl "$PY_FINGERPRINT" console:9443)
[ -n "$FP2" ] && [ "$FP1" = "$FP2" ] && [ "$KEY_SUM" = "$(exec_in sha256sum /data/master.key | cut -d' ' -f1)" ]
SECOND=$?
check "second start keeps the key and the certificate" $SECOND
[ "$SELF_OK" = 0 ] && [ "$SECOND" = 0 ]; check "self-signed certificate created at first start" $?
# the second start itself left the record as the first one wrote it: nothing applied again, nothing rewritten
[ -n "$MIGRATIONS1" ] && [ "$(exec_in python -c "$PY_MIGRATIONS" | tr -d '\r')" = "$MIGRATIONS1" ]
check "second start replays no migration" $?

# --- a certificate provided by a volume is the one served, and nothing is created beside it
dc "$OVERRIDE" down -v --remove-orphans >/dev/null 2>&1
docker volume create --label "$LABEL" "$CERTS" >/dev/null
PROVIDED_FP=$(docker run --rm --name "$P-gen" --network none --read-only --cap-drop ALL --label "$LABEL" \
  -v "$CERTS:/certs" --entrypoint python "$IMAGE" -I -c "$PY_MAKE_CERT")
up "$CERT_OVERRIDE" >/dev/null 2>&1
wait_health "$CERT_OVERRIDE"
SERVED_FP=$(ctl "$PY_FINGERPRINT" console:9443)
[ -n "$PROVIDED_FP" ] && [ "$PROVIDED_FP" = "$SERVED_FP" ] \
  && dc "$CERT_OVERRIDE" exec -T console sh -c '! ls /data/https_cert.pem /data/https_key.pem >/dev/null 2>&1'
check "provided certificate is served" $?

echo "image-smoke: $([ "$FAILED" = 0 ] && echo ok || echo FAILED)"
exit "$FAILED"
