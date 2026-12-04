"""The simulated fleet of the E2E runs (frontend/e2e/fleet): the mockup's twelve instances and their answers."""
import calendar
import importlib.util
import ipaddress
import json
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.support.loopback import is_example_name
from ucm_console.collector import states
from ucm_console.instance_client import schema

FLEET_DIR = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "fleet"
_spec = importlib.util.spec_from_file_location("fleet_serve", FLEET_DIR / "serve.py")
serve = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(serve)

# the mockup's twelve, in its order: id, name, state
MOCKUP = (
    ("prod", "Production PKI", "up"), ("eu", "Issuing EU", "up"), ("root", "Root authority", "up"),
    ("branch", "Branch office", "up"), ("cla", "Client A", "tls_mismatch"),
    ("cladr", "Client A, recovery site", "up"), ("clb", "Client B", "up"), ("staging", "Staging", "maintenance"),
    ("lab", "Lab cluster", "degraded"), ("edge", "Edge container", "down"),
    ("partner", "Partner sandbox", "auth_failed"), ("legacy", "Legacy", "unsupported"),
)
ANSWERING_MODES = ("up", "maintenance", "degraded")


@pytest.fixture(scope="module")
def data():
    return serve.load()


def test_each_instance_answer_matches_the_contract(data):
    shape = schema.state_shape()
    now = time.time()
    for entry in data["instances"]:
        for mode in ("up", "maintenance", "degraded"):
            body = serve.answer(entry, data["current_version"], now, mode)
            assert shape.errors(body) == [], f"{entry['id']} ({mode})"
            json.dumps(body)


def test_a_file_entry_without_a_required_field_is_refused(tmp_path):
    broken = serve.load()
    del broken["instances"][3]["version"]
    path = tmp_path / "fleet.json"
    path.write_text(json.dumps(broken))
    with pytest.raises(ValueError, match="version"):
        serve.load(path)


def test_twelve_instances_with_the_states_of_the_mockup(data):
    assert [(e["id"], e["name"], e["expected_state"]) for e in data["instances"]] == list(MOCKUP)
    assert data["current_version"] == "3.5"
    by_id = {e["id"]: e for e in data["instances"]}
    assert "env:staging" in by_id["staging"]["labels"] and {"client:a"} <= set(by_id["cla"]["labels"])
    assert [e["id"] for e in data["instances"] if "client:a" in e["labels"]] == ["cla", "cladr"]
    # what the collector judges of each answer is the state the mockup shows
    now = time.time()
    for entry in data["instances"]:
        if entry["answers"] in ANSWERING_MODES or entry["answers"] == "certificate_changed":
            mode = "maintenance" if entry["answers"] == "maintenance" else "up"
            judged, _ = states.of_answer(serve.answer(entry, data["current_version"], now, mode), None)
            expected = "up" if entry["id"] == "cla" else entry["expected_state"]
            assert judged.state == expected, entry["id"]
    # the three ways of not answering
    assert {e["id"]: e["answers"] for e in data["instances"] if e["id"] in ("edge", "partner", "legacy", "cla")} == {
        "edge": "down", "partner": "refused", "legacy": "no_route", "cla": "certificate_changed"}


def test_a_late_node_is_stale_for_three_to_fifteen_minutes(data):
    lab = next(e for e in data["instances"] if e["id"] == "lab")
    now = time.time()
    nodes = serve.answer(lab, data["current_version"], now)["mode"]["nodes"]
    late = [n for n in nodes if n["stale"]]
    assert len(nodes) == 3 and len(late) == 1
    age = now - calendar.timegm(time.strptime(late[0]["heartbeat_at"], "%Y-%m-%dT%H:%M:%SZ"))
    assert 3 * 60 <= age <= 15 * 60
    judged, _ = states.of_answer(serve.answer(lab, data["current_version"], now), None)
    assert judged.state == states.DEGRADED


def test_only_example_domains(data):
    for entry in data["instances"]:
        host = entry["host"]
        assert is_example_name(host), host
        # RFC 2606 reserves example.com, .net, .org and the TLD `.example`; nothing else is named
        assert host.rsplit(".", 1)[-1] in ("example", "com", "net", "org"), host
        if not host.endswith(".example"):
            assert host.endswith((".example.com", ".example.net", ".example.org")), host


def test_fleet_is_enrolled_by_example_names_only(data):
    seam, fakes = serve.build(data)
    try:
        urls = [m["url"] for m in serve.manifest_of(data, fakes).values()]
    finally:
        for fake in fakes.values():
            fake.stop()
    assert len(urls) == 12
    for url in urls:
        host = urlparse(url).hostname
        assert is_example_name(host), url
        with pytest.raises(ValueError):
            ipaddress.ip_address(host)
        assert "localhost" not in url and "127." not in url


def test_the_days_left_to_a_ca_do_not_depend_on_the_second_the_console_reads(data, monkeypatch):
    from ucm_console.posture import engine
    lab = next(e for e in data["instances"] if e["id"] == "lab")
    start = calendar.timegm(time.gmtime()) - 3600
    _, fakes = serve.build(data, now=start)
    try:
        polled = start + 1800
        with monkeypatch.context() as m:
            m.setattr(serve.time, "time", lambda: polled + 0.4)
            _, _, body = fakes[lab["host"]]._route("GET", serve.STATE_ROUTE)
        cas = json.loads(body)["data"]["cas"]
        # read in the second of the round, then half a minute later: the same count of days
        days = [engine._expiry({"cas": cas}, at)[0]["params"]["days"] for at in (polled, polled + 30)]
        assert days[0] == days[1] == lab["cas"]["next_expiry_days"] - 1
    finally:
        for f in fakes.values():
            f.stop()


def test_control_commands_put_an_instance_in_a_mode(data):
    seam, fakes = serve.build(data)
    try:
        assert serve.apply(fakes, "mode edge.example.net down") == "ok"
        assert serve.apply(fakes, "mode-of edge.example.net") == "ok down"
        assert serve.apply(fakes, "start edge.example.net") == "ok"
        assert serve.apply(fakes, "mode-of edge.example.net") == "ok up"
        fake = fakes["ucm.client-a.example"]
        before = fake.certificate.sha256
        assert serve.apply(fakes, "mode ucm.client-a.example certificate_changed") == "ok"
        assert fake.certificate.sha256 != before
        assert serve.apply(fakes, "mode edge.example.net nonsense").startswith("refused")
        assert serve.apply(fakes, "mode unknown.example.com down").startswith("refused")
    finally:
        for f in fakes.values():
            f.stop()


def test_a_control_command_takes_the_schedule_off_and_back(data):
    root = next(e for e in data["instances"] if e["id"] == "root")
    now = calendar.timegm(time.gmtime())
    off = serve.answer(root, data["current_version"], now, unscheduled=True)["backup"]
    assert (off["scheduled"], off["last_archive_at"], off["last_outcome"]) == (False, None, None)
    assert schema.state_shape().errors(serve.answer(root, data["current_version"], now, unscheduled=True)) == []
    seam, fakes = serve.build(data)
    try:
        fake = fakes[root["host"]]
        assert serve.apply(fakes, f"backup {root['host']} unscheduled") == "ok"
        assert fake.unscheduled is True
        assert serve.apply(fakes, f"backup {root['host']} scheduled") == "ok"
        assert fake.unscheduled is False
        assert serve.apply(fakes, f"backup {root['host']} sometimes").startswith("refused")
    finally:
        for f in fakes.values():
            f.stop()


def test_ca_counts_follow_the_nearest_ca_end(data):
    from ucm_console.posture import engine
    now = time.time()
    verdicts = {}
    for entry in data["instances"]:
        cas = serve.answer(entry, data["current_version"], now).get("cas")
        if entry.get("cas") is None:
            continue
        days = entry["cas"]["next_expiry_days"]
        assert (cas["expiring_90_days"], cas["expiring_365_days"]) == (int(days <= 90), int(days <= 365)), entry["id"]
        verdicts[entry["id"]] = engine._expiry({"cas": cas}, now)[0]["code"]
    # the mockup's two CAs within 90 days are an action; the others within a year are watched
    assert {k for k, v in verdicts.items() if v == "ca_expiring_critical"} == {"branch", "prod"}
    assert verdicts["eu"] == "ca_ok" and verdicts["lab"] == "ca_expiring_warning"
