"""The simulated fleet: the mockup's twelve instances as fake UCM instances, and the console served in front of them.

From backend/:  python ../frontend/e2e/fleet/serve.py --manifest M.json --control DIR
Each instance is a FakeInstance (one port, one certificate, one key); the console reaches them through the
loopback seam, so its address guard stays whole. All start answering normally; the control channel then
changes one (`mode HOST up|maintenance|degraded|refused|no_route|down|certificate_changed`, `stop`, `start`,
`new-cert`, `mode-of`, `backup HOST unscheduled|scheduled`) while the console runs.
"""
import argparse
import copy
import datetime
import json
import sys
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend"))

from tests.support import serve_with_seam  # noqa: E402
from tests.support.fake_instance import FakeInstance, _ok, _problem, make_certificate  # noqa: E402
from tests.support.loopback import LoopbackSeam  # noqa: E402
from ucm_console.instance_client import schema  # noqa: E402
from ucm_console.posture.rules import CA_EXPIRY_CRITICAL_DAYS as CA_CRITICAL_DAYS  # noqa: E402
from ucm_console.posture.rules import CA_EXPIRY_WARNING_DAYS as CA_WARNING_DAYS  # noqa: E402

STATE_ROUTE = "/api/v2/system/instance"
MODES = ("up", "maintenance", "degraded", "refused", "no_route", "down", "certificate_changed")
REQUIRED = ("id", "name", "host", "labels", "expected_state", "version", "family", "answers",
            "key_expiry_days", "certificate_days")
STALE_NODE_MINUTES = 8   # UCM reports a dead node as stale from about the 3rd to the 15th minute


def load(path=HERE / "fleet.json"):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for entry in data["instances"]:
        missing = [k for k in REQUIRED if k not in entry]
        if missing:
            raise ValueError(f"{entry.get('id', '?')}: missing {', '.join(missing)}")
    return data


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def url_of(entry):
    return f"https://{entry['host']}" + (f":{entry['port']}" if entry.get("port") else "")


def answer(entry, current, now, mode="up", unscheduled=False, started=None):
    """What `GET /api/v2/system/instance` answers for `entry` at `now` (epoch seconds), in the contract's shape;
    `unscheduled`: as if its scheduled backup had been turned off and never run; `started`: the fleet's start,
    from which the nearest CA end is counted (`now` when not given)."""
    out = copy.deepcopy(schema.load("system_instance")["response"])
    out["instance_id"] = uuid.uuid5(uuid.NAMESPACE_DNS, entry["host"]).hex
    out["generated_at"] = _iso(now)
    out["version"] = entry["version"]
    out["install"] = {"family": entry["family"]}
    nodes = entry.get("nodes")
    if nodes:
        names = [f"node-{chr(97 + i)}" for i in range(nodes["total"])]
        out["mode"] = {"ha": True, "node_id": names[0], "nodes": [
            {"node_id": n, "leader": i == 0, "stopped": False, "stale": False, "version": entry["version"],
             "heartbeat_at": _iso(now - 20), "package_family": entry["family"]} for i, n in enumerate(names)]}
        for node in out["mode"]["nodes"][len(names) - nodes["late"]:]:
            node["stale"] = True
            node["heartbeat_at"] = _iso(now - 60 * (nodes.get("late_minutes") or STALE_NODE_MINUTES))
    if entry.get("database"):
        out["database"] = dict(entry["database"])
    cas = entry.get("cas")
    if cas:
        # UCM counts its active CAs under 90 and 365 days; the file knows the nearest end, so it counts that one.
        # The end is fixed from the start, as a key's: counted from each read, the console's days left would flip
        # by one whenever it reads the posture in the second of the round.
        days = cas["next_expiry_days"]
        out["cas"] = {"total": cas["total"], "active": cas["total"], "expired": 0,
                      "expiring_90_days": int(days <= CA_CRITICAL_DAYS), "expiring_365_days": int(days <= CA_WARNING_DAYS),
                      "next_expiry": _iso((now if started is None else started) + days * 86400)}
    out["update"] = {"available": entry["version"] != current, "latest_version": current if entry["version"] != current else None,
                     "checked_at": _iso(now - 3600)}
    backup = entry.get("backup")
    if backup and not unscheduled:
        at = _iso(now - backup["age_hours"] * 3600)
        out["backup"] = {"scheduled": True, "last_archive_at": at, "last_outcome": backup["outcome"], "last_outcome_at": at}
    else:
        out["backup"] = {"scheduled": False, "last_archive_at": None, "last_outcome": None, "last_outcome_at": None}
    if entry.get("fips"):
        out["fips"] = dict(entry["fips"])
    if mode == "maintenance":
        recorded = schema.load("system_instance_ha_maintenance")["response"]["health"]
        out["health"] = {**copy.deepcopy(recorded), "status": "maintenance"}
    return out


class FleetFake(FakeInstance):
    """A FakeInstance that answers from a fleet entry and can be put in a mode (the control channel's)."""

    def __init__(self, entry, current, **options):
        super().__init__((entry["host"],), **options)
        self.entry, self.current, self.mode, self.unscheduled = entry, current, "up", False
        self.started = time.time()

    def _exchange(self, tls, record):
        if self.mode == "down":   # accepted, then silence: nothing readable comes back
            self._read_request(tls, record)
            return
        super()._exchange(tls, record)

    def _route(self, method, path):
        if method == "GET" and path == STATE_ROUTE:
            if self.mode == "no_route":
                return _problem(404, "Not found")
            if self.mode == "refused":
                return _problem(401, "Authentication required")
            return _ok(answer(self.entry, self.current, time.time(), self.mode, self.unscheduled, self.started))
        return super()._route(method, path)


def build(data, now=None):
    """The seam and the started fakes, by host name; every key lasts as long as the entry says."""
    now = now or time.time()
    seam, fakes = LoopbackSeam(), {}
    for entry in data["instances"]:
        days = entry["key_expiry_days"]
        fake = FleetFake(entry, data["current_version"], certificate=make_certificate((entry["host"],), days=entry["certificate_days"]))
        fake.expires_at = _iso(now + days * 86400) if days else None
        fake.started = now
        fake.start()
        seam.add(entry["host"], fake)
        fakes[entry["host"]] = fake
    return seam, fakes


def manifest_of(data, fakes):
    return {e["host"]: {"id": e["id"], "name": e["name"], "url": url_of(e), "port": fakes[e["host"]].port,
                        "api_key": fakes[e["host"]].api_key, "sha256": fakes[e["host"]].certificate.sha256,
                        "spki_sha256": fakes[e["host"]].certificate.spki_sha256} for e in data["instances"]}


def apply(fakes, line):
    """The control commands of serve_with_seam, and `mode HOST MODE`, `stop HOST`, `start HOST`, `mode-of HOST`,
    `backup HOST unscheduled|scheduled`."""
    words = line.split()
    if len(words) >= 2 and words[1] in fakes:
        fake, command, args = fakes[words[1]], words[0], words[2:]
        if command == "mode" and len(args) == 1 and args[0] in MODES:
            if args[0] == "certificate_changed":
                serve_with_seam.apply(fakes, f"new-cert {words[1]}")
                fake.mode = "up"
            else:
                fake.mode = args[0]
            return "ok"
        if command in ("stop", "kill", "start") and not args:
            fake.mode = "up" if command == "start" else "down"
            return "ok"
        if command == "backup" and len(args) == 1 and args[0] in ("unscheduled", "scheduled"):
            fake.unscheduled = args[0] == "unscheduled"
            return "ok"
        if command == "mode-of" and not args:
            return f"ok {fake.mode}"
    return serve_with_seam.apply(fakes, line)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="fleet-serve")
    parser.add_argument("--fleet", default=str(HERE / "fleet.json"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--control", required=True)
    args = parser.parse_args(argv)
    data = load(args.fleet)
    seam, fakes = build(data)
    threading.Thread(target=serve_with_seam._serve_control, args=(Path(args.control), fakes, apply), daemon=True).start()
    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest_of(data, fakes), f, indent=2)
    serve_with_seam.serve(seam, collector=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
