"""Prepares each instance of the bench through its API, as an administrator would, and writes the keys it made.

Run by scripts/ci/bench.sh in a container of the run's network. Reads BENCH_INSTANCES, BENCH_ADMIN_USERNAME and
BENCH_<NAME>_ADMIN_PASSWORD; writes BENCH_SEED (mode 0600): for each instance, every key made, with its id.
Prints no secret. Standard library only.

On every instance: sign-in of the initial administrator, change of its password, sign-in again. Then, on an
instance of 3.1 or later: a CA, the scheduled backup turned on (with its password), and the keys of the tests.
"""
import hashlib
import http.cookiejar
import json
import os
import secrets
import ssl
import string
import sys
import time
import urllib.error
import urllib.request

PRESET = ["read:instance", "read:settings", "write:backups", "write:updates"]
# role -> (permissions, expires_days, allowed_networks); 192.0.2.0/24 holds no address of the bench (RFC 5737)
KEYS = {
    "instance": (["read:instance"], 30, None),
    "preset": (PRESET, 30, None),
    "wide": (["read:instance", "write:certificates"], 30, None),
    "missing": (["write:backups"], 30, None),    # without read:instance: UCM refuses it the state route
    "expired": (["read:instance"], 1, None),    # aged by bench.sh: UCM's API takes no past expiry
    "network": (["read:instance"], 30, ["192.0.2.0/24"]),
    "spare1": (["read:instance"], 30, None),
    "spare2": (["read:instance"], 30, None),
    "observer": (["*"], 30, None),             # the bench's own reads and writes, never given to the console
    "journey": (["read:instance"], 30, None),   # the browser journey's own key (e2e/journey)
}
UNSUPPORTED_KEYS = {"read": (["read:*"], 30, None)}


class SeedError(RuntimeError):
    pass


def new_password():
    alphabet = string.ascii_letters + string.digits
    return "Bench-" + "".join(secrets.choice(alphabet) for _ in range(24)) + "-9z!"


class Session:
    """A browser-like session: cookies, the CSRF token of the last verify, no certificate check (the bench's own
    instances, self-signed)."""

    def __init__(self, url):
        self.url = url
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), urllib.request.HTTPSHandler(context=ctx))
        self.csrf = None

    def call(self, method, path, body=None):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.csrf and method != "GET":
            headers["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=60) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        try:
            return status, json.loads(raw.decode() or "null")
        except ValueError:
            return status, None

    def must(self, method, path, body=None, ok=(200, 201)):
        status, payload = self.call(method, path, body)
        if status not in ok:
            message = payload.get("message") or payload.get("error") if isinstance(payload, dict) else None
            raise SeedError(f"{method} {path}: HTTP {status} {str(message)[:200]}")
        return payload.get("data") if isinstance(payload, dict) else None

    def sign_in(self, username, password):
        for path in ("/api/v2/auth/login/password", "/api/v2/auth/login"):
            status, payload = self.call("POST", path, {"username": username, "password": password})
            if status != 404:
                break
        if status != 200:
            raise SeedError(f"sign-in: HTTP {status}")
        self.csrf = (self.must("GET", "/api/v2/auth/verify") or {}).get("csrf_token")
        return (payload or {}).get("data") or {}


def fingerprint(url):
    """SHA-256 of the certificate the instance presents, as the add wizard shows it (lower case hex)."""
    host, _, port = url.split("//", 1)[1].partition(":")
    pem = ssl.get_server_certificate((host, int(port or 443)))
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


def wait_ready(url, deadline):
    session = Session(url)
    while time.time() < deadline:
        status, _ = session.call("GET", "/api/health")
        if status == 200:
            return
        time.sleep(2)
    raise SeedError("the instance does not answer /api/health")


def seed_instance(name, inst, username, password):
    url = inst["url"]
    wait_ready(url, time.time() + 300)
    session = Session(url)
    session.sign_in(username, password)
    changed = new_password()
    session.must("POST", "/api/v2/account/password", {"current_password": password, "new_password": changed})
    # a new password ends the sessions: sign in again with it
    session = Session(url)
    session.sign_in(username, changed)
    unsupported = inst["generation"] == "unsupported"
    if not unsupported:
        session.must("POST", "/api/v2/cas", {"commonName": f"Bench {name} Root CA", "keyAlgo": "ECDSA",
                                             "keySize": "prime256v1", "validityYears": 2, "type": "root"})
        # a scheduled backup without its password fails at its first run, and UCM then reports that failure
        session.must("PATCH", "/api/v2/settings/general", {"backup_password": new_password()})
        session.must("PATCH", "/api/v2/settings/backup/schedule", {"enabled": True, "frequency": "daily"})
    keys = {}
    for role, (permissions, days, networks) in (UNSUPPORTED_KEYS if unsupported else KEYS).items():
        if role == "expired" and (inst["database"] != "sqlite" or inst["balancer"]):
            continue
        if role == "network" and inst["balancer"]:
            continue
        body = {"name": f"bench-{role}", "permissions": permissions, "expires_days": days,
                # UCM 3.5 asks a session for the password again before it makes a key
                "password": changed}
        if networks:
            body["allowed_networks"] = networks
        made = session.must("POST", "/api/v2/account/apikeys", body)
        if not isinstance(made, dict) or not str(made.get("key", "")).startswith("ucm_ak_"):
            raise SeedError(f"key {role}: the answer holds no key")
        keys[role] = {"key": made["key"], "id": made.get("id")}
    return {"keys": keys, "admin_password": changed, "fingerprint": fingerprint(url)}


def main():
    instances = json.loads(os.environ["BENCH_INSTANCES"])
    username = os.environ.get("BENCH_ADMIN_USERNAME", "admin")
    out = os.environ["BENCH_SEED"]
    seeded, failed = {}, 0
    for name, inst in instances.items():
        started = time.time()
        try:
            seeded[name] = seed_instance(name, inst, username, os.environ[f"BENCH_{name.upper()}_ADMIN_PASSWORD"])
            print(f"seed {name}: {len(seeded[name]['keys'])} keys in {time.time() - started:.0f}s", flush=True)
        except (SeedError, OSError, KeyError) as exc:
            failed = 1
            print(f"seed {name}: FAILED: {exc}", flush=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(seeded, f)
    sys.exit(failed)


if __name__ == "__main__":
    main()
