"""Enrols the simulated fleet in a running console, by its API only (nothing is written to the base).

    python enroll.py --url https://127.0.0.1:8443 --manifest M.json --control DIR --out accounts.json

Signs in as the administrator `CONSOLE_E2E_ADMIN_USERNAME` / `CONSOLE_E2E_ADMIN_PASSWORD` (a first access),
adds the twelve instances with their labels, creates `fleet_operator` (scope client:a) and `fleet_viewer`
(whole fleet), puts the instances in the state the mockup shows, and waits for the collector's rounds through
`POST /instances/<id>/poll`, then two more on the unreachable one so that its alert opens, and three on `root`, whose
maintenance alert of the first rounds closes. The accounts, with their second factors, are written to `--out`.
"""
import argparse
import http.client
import http.cookiejar
import json
import os
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import pyotp

HERE = Path(__file__).resolve().parent
PASSWORD = "a passphrase chosen at first sign-in"
BEFORE_FIRST_ROUND = ("maintenance", "degraded", "refused", "no_route")
AFTER_FIRST_ROUND = ("certificate_changed", "down")
ROUNDS_AFTER = 3   # a failing instance is `down` at the third consecutive failure
ALERT_READS = 3    # an alert opens at the third poll that sees its cause (docs/ALERTS.md)
CLOSE_READS = 3    # and closes at the third poll without it
CLOSED = "root"    # in maintenance for the first rounds, then back: the fleet at rest holds one closed alert


class Refused(Exception):
    pass


class Session:
    """One signed-in browser's worth of requests: cookies, CSRF token, a client address of its own."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # the console's own self-signed certificate
        self.csrf = None
        self.address = f"198.18.{random.randint(0, 255)}.{random.randint(1, 255)}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                                  urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, data=None, code=None, ok=(200, 201, 202)):
        headers = {"X-Forwarded-For": self.address, "Content-Type": "application/json"}
        if self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        if code:
            headers["X-Fresh-Code"] = code
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(f"{self.base}/api/v1{path}", data=body, headers=headers, method=method)
        try:
            res = self.opener.open(req, timeout=60)
        except urllib.error.HTTPError as exc:
            res = exc
        raw = res.read()
        self.csrf = res.headers.get("X-CSRF-Token") or self.csrf
        payload = json.loads(raw) if raw else None
        if res.status not in ok:
            raise Refused(f"{method} {path}: {res.status} {json.dumps((payload or {}).get('error'))}", res.status, res.headers)
        return (payload or {}).get("data")


class Account:
    def __init__(self, username, password):
        self.username, self.password = username, password
        self.secret, self.backup_codes, self.last_step = None, [], -1

    def view(self):
        return {"username": self.username, "password": self.password, "secret": self.secret,
                "backupCodes": self.backup_codes, "lastStep": self.last_step}

    def next_code(self):
        step = max(int(time.time() // 30), self.last_step + 1)
        while int(time.time() // 30) < step - 1:
            time.sleep(0.5)
        self.last_step = step
        return pyotp.TOTP(self.secret).at(step * 30)

    def first_access(self, base):
        s = Session(base)
        s.call("POST", "/auth/login", {"username": self.username, "password": self.password})
        s.call("POST", "/auth/enroll/password", {"new_password": PASSWORD})
        self.password = PASSWORD
        self.secret = s.call("POST", "/auth/enroll/totp")["secret"]
        self.backup_codes = s.call("POST", "/auth/enroll/totp/confirm", {"code": self.next_code()})["backup_codes"]

    def sign_in(self, base):
        s = Session(base)
        s.call("POST", "/auth/login", {"username": self.username, "password": self.password})
        s.call("POST", "/auth/second-factor", {"code": self.backup_codes.pop(0)})
        return s

    def fresh(self, session):
        """A code for one write; the last one renews the set (which costs a code too)."""
        if len(self.backup_codes) == 1:
            self.backup_codes = session.call("POST", "/account/backup-codes", code=self.backup_codes.pop(0))["backup_codes"]
        return self.backup_codes.pop(0)


def send(control, command, timeout=15):
    """One command of the control channel; its answer."""
    ident = uuid.uuid4().hex[:12]
    part, req, done = control / f"{ident}.w", control / f"{ident}.req", control / f"{ident}.done"
    part.write_text(command + "\n")
    part.rename(req)
    end = time.time() + timeout
    while not done.exists():
        if time.time() > end:
            raise RuntimeError(f"no answer to {command!r}")
        time.sleep(0.1)
    answer = done.read_text().strip()
    if not answer.startswith("ok"):
        raise RuntimeError(f"{command!r}: {answer}")
    return answer


def state_of(admin, ident):
    return admin.call("GET", f"/instances/{ident}/state")


def rounds(admin, ids, count):
    """`count` polls of each instance, asked through the API, each read in `last_poll_at` before the next."""
    for _ in range(count):
        before = {i: state_of(admin, i)["last_poll_at"] for i in ids}
        pending = set(ids)
        end = time.time() + 180
        while pending:
            for ident in sorted(pending):
                try:
                    admin.call("POST", f"/instances/{ident}/poll")
                except Refused as exc:
                    if exc.args[1] not in (409, 429):   # too soon, or suspended: nothing to ask
                        raise
                    if exc.args[1] == 409:
                        pending.discard(ident)
                        continue
            time.sleep(2)
            for ident in sorted(pending):
                if state_of(admin, ident)["last_poll_at"] != before[ident]:
                    pending.discard(ident)
            if pending and time.time() > end:
                raise RuntimeError(f"no round for instances {sorted(pending)}")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--control", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--fleet", default=str(HERE / "fleet.json"))
    args = p.parse_args(argv)
    fleet = json.load(open(args.fleet, encoding="utf-8"))["instances"]
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    control = Path(args.control)

    admin_account = Account(os.environ["CONSOLE_E2E_ADMIN_USERNAME"], os.environ["CONSOLE_E2E_ADMIN_PASSWORD"])
    admin_account.first_access(args.url)
    admin = admin_account.sign_in(args.url)

    ids = {}
    for entry in fleet:
        found = manifest[entry["host"]]
        body = {"name": entry["name"], "url": found["url"], "api_key": found["api_key"],
                "trust": {"mode": "pin"}, "fingerprint": found["sha256"], "labels": entry["labels"]}
        ids[entry["id"]] = admin.call("POST", "/instances", body, code=admin_account.fresh(admin))["id"]

    accounts = {"admin": admin_account}
    for username, scope in (("fleet_operator", {"kind": "labels", "values": ["client:a"]}),
                            ("fleet_viewer", {"kind": "all", "values": []})):
        made = admin.call("POST", "/operators", {"username": username, "display_name": username.replace("_", " ").title(),
                                                  "role": username, "scope": scope}, code=admin_account.fresh(admin))
        account = Account(username, made["temporary_password"])
        account.first_access(args.url)
        accounts[username] = account

    modes = {e["id"]: e["answers"] for e in fleet}
    hosts = {e["id"]: e["host"] for e in fleet}
    for key, mode in modes.items():
        if mode in BEFORE_FIRST_ROUND:
            send(control, f"mode {hosts[key]} {mode}")
    send(control, f"mode {hosts[CLOSED]} maintenance")
    rounds(admin, list(ids.values()), 1)
    for key, mode in modes.items():
        if mode in AFTER_FIRST_ROUND:
            send(control, f"mode {hosts[key]} {mode}")
    rounds(admin, list(ids.values()), ROUNDS_AFTER)
    send(control, f"mode {hosts[CLOSED]} up")
    # `down` is first seen at the last of those rounds: its own passes open its alert, whatever the collector does
    down = [ids[key] for key, mode in modes.items() if mode == "down"]
    rounds(admin, down + [ids[CLOSED]], ALERT_READS - 1)
    rounds(admin, [ids[CLOSED]], CLOSE_READS - (ALERT_READS - 1))
    closed = [a for a in admin.call("GET", "/alerts?state=all&days=1")["alerts"]
              if a["instance_id"] == ids[CLOSED] and a["nature"] == "maintenance"]
    if [a["state"] for a in closed] != ["closed"]:
        raise RuntimeError(f"the maintenance alert of {CLOSED} did not close: {closed}")

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"ids": ids, "accounts": {k: a.view() for k, a in accounts.items()}}, f, indent=2)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Refused, RuntimeError) as exc:
        print(f"enroll.py: {exc}", file=sys.stderr)
        sys.exit(1)
