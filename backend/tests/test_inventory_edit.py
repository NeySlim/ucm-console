"""Editing an instance: the key follows the address and the trust mode; certificate and identity need a fresh code."""
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.fake_instance import make_ca, make_certificate
from ucm_console import db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")

B_URL = "https://b.instance.test"


def _row(app, ident):
    with db.engine_of(app).connect() as conn:
        return dict(conn.execute(text("SELECT * FROM instances WHERE id = :i"), {"i": ident}).mappings().one())


def _erased(row):
    return all(row[c] is None for c in ("api_key_sealed", "key_prefix", "key_id", "key_scopes", "key_expires_at"))


def test_url_change_erases_the_key(admin, fake_instance, second_instance):
    data = admin.added(fake_instance)
    app = admin.env.app
    # the same instance moved: it reports the same instance_id at its new address
    second_instance.respond()
    resp = admin.patch(data["id"], {"url": B_URL, "fingerprint": second_instance.certificate.sha256})
    assert resp.status_code == 200, resp.get_json()
    shown = resp.get_json()["data"]
    assert shown["key_erased"] is True and shown["has_key"] is False and shown["url"] == B_URL
    assert shown["public_key_sha256"] == second_instance.certificate.spki_sha256
    row = _row(app, data["id"])
    assert _erased(row) and row["revision"] == 1
    # nothing reached the new address but a handshake
    assert second_instance.bytes_received() == 0
    entry = journal.entries(app)[-1]
    assert entry["action"] == "instance_edited" and entry["details"]["key_erased"] is True
    assert entry["details"]["key_prefix"] == fake_instance.key_prefix
    assert entry["details"]["url"] == {"before": "https://a.instance.test", "after": B_URL}

    # the key is pasted again, and goes only to the new address
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": second_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["data"]["key_prefix"] == second_instance.key_prefix
    assert _row(app, data["id"])["revision"] == 2

    # an address change still needs the certificate confirmed
    resp = admin.patch(data["id"], {"url": "https://a.instance.test"})
    assert resp.get_json()["error"]["code"] == "fingerprint_required"


def test_trust_mode_change_erases_the_key(admin, fake_instance):
    ca = make_ca()
    fake_instance.set_certificate(make_certificate(issuer=ca))
    data = admin.added(fake_instance)
    app = admin.env.app
    resp = admin.patch(data["id"], {"trust": {"mode": "ca", "ca_pem": ca.cert_pem.decode()},
                                    "fingerprint": fake_instance.certificate.sha256})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["data"]["key_erased"] is True and resp.get_json()["data"]["trust_mode"] == "ca"
    assert _erased(_row(app, data["id"]))
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 200 and resp.get_json()["data"]["has_key"] is True
    # another CA in the same mode is a change of trust too
    resp = admin.patch(data["id"], {"trust": {"mode": "ca", "ca_pem": make_ca().cert_pem.decode()},
                                    "fingerprint": fake_instance.certificate.sha256})
    assert resp.get_json()["data"]["key_erased"] is True


def test_name_and_labels_keep_the_key(admin, fake_instance):
    data = admin.added(fake_instance, labels=["env:lab"])
    resp = admin.patch(data["id"], {"name": "Renamed", "labels": ["env:production", "partner"]})
    shown = resp.get_json()["data"]
    assert shown["name"] == "Renamed" and shown["labels"] == ["env:production", "partner"]
    assert shown["key_erased"] is False and shown["has_key"] is True
    details = journal.entries(admin.env.app)[-1]["details"]
    assert details["labels"] == {"before": ["env:lab"], "after": ["env:production", "partner"]}
    # an edit is a change of the inventory: it needs a fresh code like the others
    assert admin.patch(data["id"], {"name": "Again"}, code=False).status_code == 403


def test_duplicate_is_refused(admin, fake_instance, second_instance):
    first = admin.added(fake_instance)
    # same address: refused before the key leaves
    before = len(fake_instance.requests())
    resp = admin.add(fake_instance, url="https://A.instance.test:443/")
    assert resp.status_code == 409
    error = resp.get_json()["error"]
    assert error["code"] == "duplicate" and error["instance"] == {"id": first["id"], "name": "pki",
                                                                 "url": "https://a.instance.test"}
    assert len(fake_instance.requests()) == before
    # same instance_id at another address
    second_instance.respond()
    resp = admin.add(second_instance, url=B_URL)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "duplicate"
    # another instance, then moved onto the first one's address
    second_instance.respond(set={"instance_id": "b" * 32})
    other = admin.added(second_instance, url=B_URL, name="other")
    resp = admin.patch(other["id"], {"url": "https://a.instance.test", "fingerprint": fake_instance.certificate.sha256})
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "duplicate"
    # and its identity accepted as the first one's
    second_instance.respond(set={"instance_id": first["instance_id"]})
    resp = admin.browser.post(f"/api/v1/instances/{other['id']}/identity",
                              json={"instance_id": first["instance_id"]}, headers=admin.code())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "duplicate"


def test_trust_and_identity_need_a_fresh_code(admin, fake_instance):
    data = admin.added(fake_instance)
    app = admin.env.app
    renewed = make_certificate()
    fake_instance.set_certificate(renewed)
    trust = f"/api/v1/instances/{data['id']}/trust"
    wrong = "000000" if admin.env.code(admin.secret) != "000000" else "111111"
    for headers in ({}, {"X-Fresh-Code": wrong}):
        resp = admin.browser.post(trust, json={"fingerprint": renewed.sha256}, headers=headers)
        assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    assert _row(app, data["id"])["pin"] == data["public_key_sha256"]
    # a fingerprint that is not the one presented now
    resp = admin.browser.post(trust, json={"fingerprint": data["fingerprint"]}, headers=admin.code())
    assert resp.status_code == 409
    resp = admin.browser.post(trust, json={"fingerprint": renewed.sha256}, headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    row = _row(app, data["id"])
    assert row["pin"] == renewed.spki_sha256 and row["cert_sha256"] == renewed.sha256
    # the same address: the key is kept
    assert row["api_key_sealed"] is not None
    entry = journal.entries(app)[-1]
    assert entry["action"] == "tls_trusted"
    assert entry["details"]["public_key_before"] == data["public_key_sha256"]

    identity = f"/api/v1/instances/{data['id']}/identity"
    fake_instance.respond(set={"instance_id": "c" * 32})
    for headers in ({}, {"X-Fresh-Code": wrong}):
        resp = admin.browser.post(identity, json={"instance_id": "c" * 32}, headers=headers)
        assert resp.status_code == 403
    resp = admin.browser.post(identity, json={"instance_id": "d" * 32}, headers=admin.code())
    assert resp.status_code == 409 and resp.get_json()["error"]["reported"] == "c" * 32
    resp = admin.browser.post(identity, json={"instance_id": "c" * 32}, headers=admin.code())
    assert resp.status_code == 200 and resp.get_json()["data"]["instance_id"] == "c" * 32
    entry = journal.entries(app)[-1]
    assert entry["action"] == "identity_accepted"
    assert entry["details"] == {"before": data["instance_id"], "after": "c" * 32}


def test_key_of_another_instance_is_refused(admin, fake_instance):
    data = admin.added(fake_instance)
    fake_instance.respond(set={"instance_id": "e" * 32})
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 409
    assert resp.get_json()["error"] == {"code": "identity_changed", "message": resp.get_json()["error"]["message"],
                                        "known": data["instance_id"], "reported": "e" * 32}


def test_key_without_a_usable_id_keeps_the_known_one(admin, fake_instance):
    data = admin.added(fake_instance)
    known = data["instance_id"]
    assert known
    # no id, or one that cannot be learnt: the identity is unconfirmed, not another instance's
    for reported in (None, "", "a" * 65):
        fake_instance.respond(set={"instance_id": reported})
        resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                                 headers=admin.code())
        assert resp.status_code == 200, resp.get_json()
        assert _row(admin.env.app, data["id"])["instance_id"] == known
    fake_instance.respond()
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 200 and resp.get_json()["data"]["instance_id"] == known


def test_a_missing_fingerprint_leaves_the_code_unspent(admin, fake_instance, second_instance):
    data = admin.added(fake_instance)
    second_instance.respond()
    code = admin.code()
    path = f"/api/v1/instances/{data['id']}"
    for body in ({"url": B_URL}, {"trust": {"mode": "system"}}, {"url": B_URL, "fingerprint": "nope"}):
        resp = admin.browser.patch(path, json=body, headers=code)
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "fingerprint_required"
    resp = admin.browser.patch(path, json={"url": B_URL, "fingerprint": second_instance.certificate.sha256},
                               headers=code)
    assert resp.status_code == 200, resp.get_json()


def test_an_unusable_instance_id_is_never_stored(admin, fake_instance, second_instance):
    # '' and an id an operator cannot read or type: the identity stays unconfirmed, for the collector to learn
    fake_instance.respond(set={"instance_id": ""})
    first = admin.added(fake_instance)
    second_instance.respond(set={"instance_id": ""})
    other = admin.added(second_instance, url=B_URL, name="other")
    assert first["instance_id"] is None and other["instance_id"] is None
    for reported in ("a​b", "a" * 65):
        fake_instance.respond(set={"instance_id": reported})
        resp = admin.browser.put(f"/api/v1/instances/{first['id']}/key", json={"api_key": fake_instance.api_key},
                                 headers=admin.code())
        assert resp.status_code == 200, resp.get_json()
        assert _row(admin.env.app, first["id"])["instance_id"] is None
