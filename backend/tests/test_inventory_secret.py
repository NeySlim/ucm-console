"""The console's key of an instance: sealed in the base, in no answer of any route, only its prefix in the audit."""
import logging

from sqlalchemy import inspect, text
from werkzeug.routing import IntegerConverter

from tests.support import audit as journal
from tests.support.fake_instance import new_api_key
from ucm_console import crypto, db, policy
from ucm_console.policy import PUBLIC, declaration_of

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")


def _every_value(app):
    out = []
    with db.engine_of(app).connect() as conn:
        for table in inspect(conn).get_table_names():
            for row in conn.execute(text(f'SELECT * FROM "{table}"')):
                out += [(table, str(v)) for v in row]
    return out


def test_key_is_sealed_in_the_base(admin, fake_instance):
    data = admin.added(fake_instance)
    app = admin.env.app
    with db.engine_of(app).connect() as conn:
        sealed = conn.execute(text("SELECT api_key_sealed FROM instances WHERE id = :i"),
                              {"i": data["id"]}).scalar_one()
        registered = conn.execute(text("SELECT table_name, column_name FROM sealed_columns")).all()
    assert ("instances", "api_key_sealed") in [tuple(r) for r in registered]
    assert sealed != fake_instance.api_key
    with app.app_context():
        assert crypto.unseal(sealed) == fake_instance.api_key
    # the plain key is nowhere in the base, nor any piece of it past the prefix
    tail = fake_instance.api_key[12:]
    assert not [t for t, v in _every_value(app) if fake_instance.api_key in v or tail in v]


def _play_every_route(app, browser, ident):
    adapter = app.url_map.bind("console.test")
    answers = []
    rules = sorted(app.url_map.iter_rules(), key=lambda r: ("DELETE" in r.methods, r.rule))
    for rule in rules:
        if declaration_of(app.view_functions[rule.endpoint]).role == PUBLIC:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            values = {name: ident if name == "instance_id" else 999 if isinstance(conv, IntegerConverter)
                      else "env:production" for name, conv in rule._converters.items()}
            path = adapter.build(rule.endpoint, values, method=method)
            answers.append((method, path, browser.open(path, method=method, json={"name": "pki"})))
    return answers


def test_no_route_returns_the_key(admin, fake_instance, caplog):
    caplog.set_level(logging.DEBUG)
    created = admin.browser.post("/api/v1/instances", headers=admin.code(), json={
        "name": "pki", "url": "https://a.instance.test", "api_key": fake_instance.api_key,
        "fingerprint": fake_instance.certificate.sha256, "labels": ["env:production"]})
    app = admin.env.app
    with db.engine_of(app).connect() as conn:
        sealed = conn.execute(text("SELECT api_key_sealed FROM instances")).scalar_one()
    secrets = (fake_instance.api_key, fake_instance.api_key[12:], sealed)
    policy.set_fresh_code_checker(app, lambda operator, decl: True)
    answers = [("POST", "/api/v1/instances", created)] + _play_every_route(app, admin.browser, created.get_json()
                                                                            ["data"]["id"])
    assert len(answers) > 30
    played_inventory = {path for _, path, _ in answers if "/instances" in path}
    assert {"/api/v1/instances", "/api/v1/instances/1", "/api/v1/instances/export.csv",
            "/api/v1/instances/1/key"} <= played_inventory
    for method, path, resp in answers:
        shown = resp.get_data(as_text=True) + " ".join(f"{k}: {v}" for k, v in resp.headers.items())
        assert not any(s in shown for s in secrets), (method, path)
    assert not any(s in record.getMessage() for record in caplog.records for s in secrets)


def test_audit_holds_the_prefix_only(admin, fake_instance):
    data = admin.added(fake_instance)
    app = admin.env.app
    first = fake_instance.api_key
    # replaced, refused for its width, then removed: every entry names the prefix, none the key
    fake_instance.api_key = new_api_key()
    assert admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code()).status_code == 200
    fake_instance.permissions = ("read:instance", "write:apikeys")
    wide = new_api_key()
    fake_instance.api_key = wide
    assert admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": wide},
                             headers=admin.code()).status_code == 400
    assert admin.remove(data["id"], "pki").status_code == 200
    stored = journal.rows(app)
    actions = [r["action"] for r in stored if r["action"] in ("instance_added", "key_replaced", "instance_removed")]
    assert actions == ["instance_added", "key_replaced", "key_replaced", "instance_removed"]
    text_of_journal = " ".join(str(v) for r in stored for v in r.values())
    for key in (first, wide):
        assert key not in text_of_journal and key[12:] not in text_of_journal
        assert key[:12] in text_of_journal
