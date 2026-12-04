"""Adding an instance: the key leaves only once the certificate seen now is the one the operator confirmed."""
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.fake_instance import make_ca, make_certificate, new_api_key
from ucm_console import crypto, db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")

URL = "https://a.instance.test"


def _instances(app):
    with db.engine_of(app).connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text("SELECT * FROM instances"))]


def _authorized(fake):
    return [r for r in fake.requests() if "authorization" in r[2]]


def test_add_with_confirmed_fingerprint(admin, fake_instance):
    fake_instance.key_id = 42
    data = admin.added(fake_instance, name="Branch office", labels=["Env:Production", "fips"])
    assert data["name"] == "Branch office" and data["url"] == URL
    assert data["labels"] == ["env:production", "fips"]
    assert data["trust_mode"] == "pin"
    assert data["public_key_sha256"] == fake_instance.certificate.spki_sha256
    assert data["fingerprint"] == fake_instance.certificate.sha256
    assert data["instance_id"] == "5f0c2b9e8d7a4c1e9b3a6d2f1e0c9b8a"
    assert data["has_key"] is True and data["key_prefix"] == fake_instance.key_prefix
    assert data["key_scopes"] == ["read:instance"] and data["generation"] == "recent"
    assert {w["code"] for w in data["warnings"]} == {"key_no_network"}
    # the state, verify, the key's own row: each through the pinned key
    assert [(m, p) for m, p, _ in fake_instance.requests()] == [
        ("GET", "/api/v2/system/instance"), ("GET", "/api/v2/auth/verify"), ("GET", "/api/v2/account/apikeys/42")]
    stored = _instances(admin.env.app)
    assert len(stored) == 1 and stored[0]["key_id"] == 42 and stored[0]["revision"] == 0
    assert [(e["action"], e["result"]) for e in journal.entries(admin.env.app)][-1] == ("instance_added", "ok")
    assert admin.browser.get(f"/api/v1/instances/{data['id']}").get_json()["data"]["name"] == "Branch office"


def test_fingerprint_that_differs_from_the_live_one_is_refused(admin, fake_instance):
    other = make_certificate()
    resp = admin.add(fake_instance, fingerprint=other.sha256)
    assert resp.status_code == 409
    error = resp.get_json()["error"]
    assert error["code"] == "fingerprintMismatch"
    assert error["certificate"]["fingerprint"] == fake_instance.certificate.sha256

    # the certificate changes between the probe and the add: the one confirmed earlier no longer opens the way
    seen = admin.browser.post("/api/v1/instances/probe", json={"url": URL}).get_json()["data"]["certificate"]
    fake_instance.set_certificate(make_certificate())
    resp = admin.add(fake_instance, fingerprint=seen["fingerprint"])
    assert resp.get_json()["error"]["code"] == "fingerprintMismatch"
    assert _instances(admin.env.app) == []
    assert _authorized(fake_instance) == []
    refused = [e for e in journal.entries(admin.env.app) if e["action"] == "instance_added"]
    assert [e["result"] for e in refused] == ["refused", "refused"]
    assert refused[0]["details"]["reason"] == "fingerprintMismatch"


def test_key_is_not_sent_before_confirmation(admin, fake_instance):
    resp = admin.browser.post("/api/v1/instances/probe", json={"url": URL + "/", "api_key": fake_instance.api_key})
    assert resp.status_code == 200
    cert = resp.get_json()["data"]["certificate"]
    assert cert["fingerprint"] == fake_instance.certificate.sha256
    assert cert["trusted_by_system"] is False
    # a handshake, then nothing: not one byte of request
    assert fake_instance.bytes_received() == 0 and fake_instance.connections

    code = admin.code()
    resp = admin.browser.post("/api/v1/instances", headers=code, json={
        "name": "pki", "url": URL, "api_key": fake_instance.api_key})
    assert resp.get_json()["error"]["code"] == "fingerprint_required"
    assert fake_instance.bytes_received() == 0
    # refused for its form: the code is still good
    resp = admin.browser.post("/api/v1/instances", headers=code, json={
        "name": "pki", "url": URL, "api_key": fake_instance.api_key, "fingerprint": "ab" * 32})
    assert resp.status_code == 409
    assert fake_instance.bytes_received() == 0

    admin.added(fake_instance)
    assert _authorized(fake_instance) and all(
        r[2]["authorization"] == f"Bearer {fake_instance.api_key}" for r in fake_instance.requests())


def test_trust_modes(admin, fake_instance):
    # system: refused for a certificate the system CAs do not trust, before the key leaves
    resp = admin.add(fake_instance, trust={"mode": "system"})
    assert resp.get_json()["error"]["code"] == "tlsUntrusted"
    assert _authorized(fake_instance) == []
    # provided CA: the certificate must be the CA's, and the CA a CA
    ca = make_ca()
    leaf = make_certificate(issuer=ca)
    resp = admin.add(fake_instance, trust={"mode": "ca", "ca_pem": leaf.cert_pem.decode()})
    assert resp.get_json()["error"]["code"] == "invalid_trust"
    resp = admin.add(fake_instance, trust={"mode": "ca", "ca_pem": ca.cert_pem.decode()})
    assert resp.get_json()["error"]["code"] == "tlsUntrusted"
    assert _authorized(fake_instance) == []
    fake_instance.set_certificate(leaf)
    data = admin.added(fake_instance, trust={"mode": "ca", "ca_pem": ca.cert_pem.decode()})
    assert data["trust_mode"] == "ca" and data["public_key_sha256"] is None
    assert data["ca_pem"].startswith("-----BEGIN CERTIFICATE-----")
    with admin.env.app.app_context():
        assert crypto.unseal(_instances(admin.env.app)[0]["api_key_sealed"]) == fake_instance.api_key


def test_bad_input_is_refused_before_the_code_is_spent(admin, fake_instance):
    code = admin.code()
    for body, refusal in (
        ({"name": "", "url": URL}, "invalid_instance"),
        ({"name": "pki", "url": "http://a.instance.test"}, "invalid_url"),
        ({"name": "pki", "url": URL, "api_key": "not a key"}, "invalid_key"),
        ({"name": "pki", "url": URL, "api_key": fake_instance.api_key, "trust": {"mode": "any"}}, "invalid_trust"),
        ({"name": "pki", "url": URL, "api_key": fake_instance.api_key, "fingerprint": "ab" * 32,
          "labels": ["a b"]}, "invalid_label"),
        ({"name": "pki", "url": URL, "surprise": 1}, "invalid_instance"),
    ):
        resp = admin.browser.post("/api/v1/instances", json=body, headers=code)
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == refusal, body
    assert fake_instance.settled_connections() == []
    assert admin.browser.post("/api/v1/instances", headers=code, json={
        "name": "pki", "url": URL, "api_key": fake_instance.api_key,
        "fingerprint": fake_instance.certificate.sha256}).status_code == 201


def test_key_refused_from_its_network_says_so(admin, fake_instance):
    # UCM's verify answers 200 `authenticated: false` for such a key; only a protected route names the network
    fake_instance.respond(status="403network")
    resp = admin.add(fake_instance)
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "403network"
    assert _instances(admin.env.app) == []


def test_ucm_without_the_state_route_is_refused_with_no_route(admin, fake_instance):
    # a 3.0: the state is read before the key, so its absence is the diagnostic, after one request
    fake_instance.respond(status=404)
    resp = admin.add(fake_instance)
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "noRoute"
    assert [(m, p) for m, p, _ in _authorized(fake_instance)] == [("GET", "/api/v2/system/instance")]


def test_a_declared_id_set_aside_is_said_in_the_audit(admin, fake_instance, second_instance):
    # an id the instance declares but the console cannot learn is not stored, and the entry says so
    fake_instance.respond(set={"instance_id": "a" * 65})
    data = admin.added(fake_instance)
    assert data["instance_id"] is None
    entry = journal.entries(admin.env.app)[-1]
    assert (entry["action"], entry["result"]) == ("instance_added", "ok")
    assert entry["details"]["instance_id_ignored"] is True
    # no id declared, or a usable one: nothing set aside
    second_instance.respond(set={"instance_id": None})
    admin.added(second_instance, url="https://b.instance.test", name="other")
    assert "instance_id_ignored" not in journal.entries(admin.env.app)[-1]["details"]


def test_a_usable_declared_id_is_not_said_ignored(admin, fake_instance):
    data = admin.added(fake_instance)
    assert data["instance_id"]
    entry = journal.entries(admin.env.app)[-1]
    assert entry["action"] == "instance_added" and "instance_id_ignored" not in entry["details"]


def test_a_declared_id_set_aside_at_key_replacement_is_said(admin, fake_instance):
    data = admin.added(fake_instance)
    fake_instance.respond(set={"instance_id": "a" * 65})
    fake_instance.api_key = new_api_key()
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    entry = journal.entries(admin.env.app)[-1]
    assert (entry["action"], entry["result"]) == ("key_replaced", "ok")
    assert entry["details"]["instance_id_ignored"] is True
    # a usable id declared: nothing set aside
    fake_instance.respond()
    fake_instance.api_key = new_api_key()
    assert admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code()).status_code == 200
    entry = journal.entries(admin.env.app)[-1]
    assert entry["action"] == "key_replaced" and "instance_id_ignored" not in entry["details"]
