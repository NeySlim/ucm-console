import dataclasses

import pytest

from tests.support.operators import anonymous, as_operator
from ucm_console import create_app, db, settings
from ucm_console.http import client_address

NETWORKS = "access.allowed_networks"


def _allow(app, networks):
    with app.app_context():
        settings.set(NETWORKS, networks)


def _from(app, address, role="console_admin"):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = address
    return as_operator(client, role)


def test_security_headers(app, client, config):
    (config.frontend_dist).mkdir(parents=True)
    (config.frontend_dist / "index.html").write_text("<!doctype html><title>x</title>")
    for path in ("/health", "/api/v1/settings", "/api/v1/nothing", "/", "/instances/3"):
        resp = client.get(path)
        csp = resp.headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in csp, path
        assert "default-src 'self'" in csp
        assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp
        assert resp.headers["Referrer-Policy"] == "no-referrer"
        assert resp.headers["Strict-Transport-Security"].startswith("max-age=")
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
    assert client.get("/instances/3").status_code == 200
    assert b"<title>x</title>" in client.get("/instances/3").data


def test_access_list_refuses_other_networks(app):
    _allow(app, ["10.0.0.0/8"])
    inside = _from(app, "10.20.30.40")
    assert inside.get("/api/v1/settings").status_code == 200
    outside = _from(app, "192.0.2.10")
    for path in ("/api/v1/settings", "/", "/api/v1/unknown"):
        resp = outside.get(path)
        assert resp.status_code == 403, path
        assert resp.get_json()["error"]["code"] == "network_not_allowed"
    # an IPv4 address seen as IPv6-mapped is the same address
    assert _from(app, "::ffff:10.1.1.1").get("/api/v1/settings").status_code == 200


def test_health_is_outside_the_access_list(app):
    _allow(app, ["10.0.0.0/8"])
    client = anonymous(app.test_client())
    client.environ_base["REMOTE_ADDR"] = "192.0.2.10"
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_client_address_behind_declared_proxy(app, config):
    proxy = "10.9.9.9"
    behind = create_app(dataclasses.replace(config, trusted_proxies=("10.9.9.9/32",)))
    try:
        def get(remote, forwarded):
            client = _from(behind, remote)
            return client.get("/api/v1/settings", headers={"X-Forwarded-For": forwarded})

        _allow(behind, ["198.51.100.0/24"])
        assert get(proxy, "198.51.100.7").status_code == 200
        # a header from an undeclared sender is ignored
        assert get("203.0.113.5", "198.51.100.7").status_code == 403
        # the client can prepend anything: the address the proxy saw is the last one
        assert get(proxy, "198.51.100.7, 203.0.113.9").status_code == 403
        assert get(proxy, "garbage").status_code == 403
        # same base, no declared proxy: the header is ignored and the proxy itself is the client
        resp = _from(app, proxy).get("/api/v1/settings", headers={"X-Forwarded-For": "198.51.100.7"})
        assert resp.status_code == 403
    finally:
        db.engine_of(behind).dispose()

    trusted = ("10.9.9.0/24",)
    assert str(client_address("10.9.9.9", "198.51.100.7, 10.9.9.1", trusted)) == "198.51.100.7"
    assert str(client_address("10.9.9.9", "10.9.9.2, 10.9.9.1", trusted)) == "10.9.9.2"
    assert str(client_address("203.0.113.5", "198.51.100.7", trusted)) == "203.0.113.5"
    assert client_address("10.9.9.9", "198.51.100.7, nonsense", trusted) is None


@pytest.mark.parametrize("path", ["/api/v1/nothing", "/api"])
def test_envelope(app, client, path):
    as_operator(client, "console_admin")
    ok = client.get("/api/v1/settings")
    assert ok.status_code == 200 and set(ok.get_json()) == {"data"}
    assert ok.headers["Cache-Control"] == "no-store"

    for resp, status, code in (
        (client.get(path), 404, "not_found"),
        (client.post("/api/v1/settings"), 405, "method_not_allowed"),
        (as_operator(app.test_client(), "fleet_viewer").get("/api/v1/settings"), 403, "forbidden"),
        (anonymous(app.test_client()).get("/api/v1/settings"), 401, "unauthenticated"),
        (client.put("/api/v1/settings", data="{", content_type="application/json"), 403, "fresh_code_unavailable"),
    ):
        assert resp.status_code == status
        body = resp.get_json()
        assert set(body) == {"error"}
        assert body["error"]["code"] == code
        assert isinstance(body["error"]["message"], str) and body["error"]["message"]
