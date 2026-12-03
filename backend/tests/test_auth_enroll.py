import base64
import re
import tempfile
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import text

from tests.support.auth import PASSWORD
from ucm_console import create_app, db
from ucm_console.config import Config

# public by nature: they open nothing of an account
NEUTRAL = {"core.health", "core.spa", "auth.login", "auth.logout", "auth.session_state"}
ENROLLMENT = {"auth.enroll_password", "auth.enroll_totp", "auth.enroll_confirm"}


def _routes():
    with tempfile.TemporaryDirectory() as d:
        app = create_app(Config(data_dir=Path(d) / "data", database_url="sqlite://", frontend_dist=Path(d) / "dist"))
        try:
            return sorted(
                (rule.endpoint, method, re.sub(r"<int:[^>]+>", "1", re.sub(r"<(?!int:)[^>]+>", "x", rule.rule)))
                for rule in app.url_map.iter_rules() for method in sorted(rule.methods - {"HEAD", "OPTIONS"})
            )
        finally:
            db.engine_of(app).dispose()


ROUTES = _routes()


def _enrolling(auth, must_change=False):
    auth.operator("ari", role="console_admin", enrolled=False, must_change=must_change)
    b = auth.browser()
    resp = b.post("/api/v1/auth/login", json={"username": "ari", "password": PASSWORD})
    assert resp.get_json()["data"]["state"] == "enrollment"
    return b, resp.get_json()["data"]


def test_routes_cover_the_enrollment():
    assert ENROLLMENT <= {endpoint for endpoint, _, _ in ROUTES}


@pytest.mark.parametrize(("endpoint", "method", "path"), ROUTES, ids=[f"{m} {p}" for _, m, p in ROUTES])
def test_unenrolled_session_reaches_only_enrollment(auth, endpoint, method, path):
    b, _ = _enrolling(auth)
    resp = b.open(path, method=method, json={})
    if endpoint in ENROLLMENT:
        assert resp.status_code != 401, resp.get_json()
    elif endpoint not in NEUTRAL:
        assert resp.status_code == 401, (endpoint, resp.status_code, resp.get_json())


def test_temporary_password_must_change_first(auth):
    b, state = _enrolling(auth, must_change=True)
    assert state["must_change_password"] is True and state["second_factor_enrolled"] is False
    for path in ("/api/v1/auth/enroll/totp", "/api/v1/auth/enroll/totp/confirm"):
        resp = b.post(path, json={"code": "123456"})
        assert resp.status_code == 409
        assert resp.get_json()["error"]["code"] == "password_change_required"

    resp = b.post("/api/v1/auth/enroll/password", json={"new_password": PASSWORD})
    assert resp.get_json()["error"]["code"] == "same_password"
    resp = b.post("/api/v1/auth/enroll/password", json={"new_password": "short"})
    assert resp.get_json()["error"]["code"] == "weak_password"
    resp = b.post("/api/v1/auth/enroll/password", data='{"new_password": "a much \\ud800 passphrase"}',
                  content_type="application/json")
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "weak_password"
    resp = b.post("/api/v1/auth/enroll/password", json={"new_password": "a much better passphrase"})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["state"] == "enrollment"
    assert resp.get_json()["data"]["must_change_password"] is False
    assert b.get("/api/v1/account/sessions").status_code == 401

    resp = b.post("/api/v1/auth/enroll/totp")
    assert resp.status_code == 200
    secret = resp.get_json()["data"]["secret"]
    assert resp.get_json()["data"]["otpauth_uri"].startswith("otpauth://totp/")
    resp = b.post("/api/v1/auth/enroll/totp/confirm", json={"code": "000000" if auth.code(secret) != "000000" else "111111"})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "refused"
    resp = b.post("/api/v1/auth/enroll/totp/confirm", json={"code": auth.code(secret)})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["state"] == "active"
    assert b.get("/api/v1/account/sessions").status_code == 200
    # the new password is the one that signs in now
    other = auth.browser()
    assert other.post("/api/v1/auth/login", json={"username": "ari", "password": PASSWORD}).status_code == 401
    resp = other.post("/api/v1/auth/login", json={"username": "ari", "password": "a much better passphrase"})
    assert resp.get_json()["data"]["state"] == "second_factor"


def test_backup_codes_shown_once(auth):
    b, _ = _enrolling(auth)
    secret = b.post("/api/v1/auth/enroll/totp").get_json()["data"]["secret"]
    resp = b.post("/api/v1/auth/enroll/totp/confirm", json={"code": pyotp.TOTP(secret).at(auth.clock.t)})
    codes = resp.get_json()["data"]["backup_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10

    later = [b.get(p).get_data(as_text=True) for p in
             ("/api/v1/auth/session", "/api/v1/account/backup-codes", "/api/v1/account/sessions")]
    assert b.get("/api/v1/account/backup-codes").get_json()["data"] == {"remaining": 10}
    # a second confirmation shows nothing more
    again = b.post("/api/v1/auth/enroll/totp/confirm", json={"code": pyotp.TOTP(secret).at(auth.clock.t)})
    later.append(again.get_data(as_text=True))
    with db.engine_of(auth.app).connect() as conn:
        stored = conn.execute(text("SELECT code_hash FROM backup_codes")).scalars().all()
        stored += [str(v) for v in conn.execute(text("SELECT * FROM operators")).one()]
    for code in codes:
        assert not any(code in seen or code.replace("-", "") in seen for seen in later + stored)


def test_enrollment_draws_the_key_as_a_qr_code(auth):
    b, _ = _enrolling(auth)
    data = b.post("/api/v1/auth/enroll/totp").get_json()["data"]
    prefix = "data:image/svg+xml;base64,"
    assert data["qr_code"].startswith(prefix)
    svg = base64.b64decode(data["qr_code"][len(prefix):]).decode()
    assert svg.lstrip().startswith(("<?xml", "<svg")) and "<path" in svg
    # the picture is drawn here, never read again: the session and the account carry no secret
    assert data["secret"] not in b.get("/api/v1/auth/session").get_data(as_text=True)


def test_active_session_tells_when_the_second_factor_was_set_up(auth):
    since = auth.clock.t
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.clock.advance(3600)
    auth.sign_in(b, "dana", secret)
    operator = b.get("/api/v1/auth/session").get_json()["data"]["operator"]
    assert operator["second_factor_since"] == since
