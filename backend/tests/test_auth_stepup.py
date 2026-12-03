from sqlalchemy import text

from tests.support.auth import PASSWORD
from ucm_console import db

NETWORKS = "access.allowed_networks"


def _count(auth):
    with db.engine_of(auth.app).connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM operators")).scalar()


def test_refused_code_changes_nothing(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    auth.clock.advance(30)
    wrong = "000000" if auth.code(secret) != "000000" else "111111"
    for headers in ({}, {"X-Fresh-Code": wrong}, {"X-Fresh-Code": "not a code"}):
        resp = b.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}, headers=headers)
        assert resp.status_code == 403
        assert resp.get_json()["error"]["code"] == "fresh_code_required"
        resp = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer"}, headers=headers)
        assert resp.status_code == 403
    assert b.get("/api/v1/settings").get_json()["data"][NETWORKS] == []
    assert _count(auth) == 1


def test_code_is_spent_by_the_step_up(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    code = auth.fresh(secret)
    resp = b.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}, headers={"X-Fresh-Code": code})
    assert resp.status_code == 200
    resp = b.put("/api/v1/settings", json={NETWORKS: []}, headers={"X-Fresh-Code": code})
    assert resp.status_code == 403
    assert b.get("/api/v1/settings").get_json()["data"][NETWORKS] == ["10.0.0.0/8"]
    # nor does it open a sign-in
    other = auth.browser()
    other.post("/api/v1/auth/login", json={"username": "dana", "password": "correct horse battery staple"})
    assert other.post("/api/v1/auth/second-factor", json={"code": code}).status_code == 401


def test_step_up_during_a_lock_says_locked(auth):
    from ucm_console.auth import lockout

    _, secret = auth.operator("dana", role="fleet_viewer")
    auth.set(lockout.LOCKOUT_THRESHOLD, 3)
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    wrong = lambda: "000000" if auth.code(secret) != "000000" else "111111"  # noqa: E731
    for _ in range(3):
        resp = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": wrong()})
        assert resp.get_json()["error"]["code"] == "fresh_code_required"
    # even a good code: the refusal names the lock and its delay, and the code stays unspent
    code = auth.fresh(secret)
    resp = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": code})
    body = resp.get_json()["error"]
    assert resp.status_code == 429 and body["code"] == "locked"
    assert body["retry_after"] > 0 and resp.headers["Retry-After"] == str(body["retry_after"])
    assert b.get("/api/v1/account/backup-codes").get_json()["data"]["remaining"] == 0


def test_fresh_code_is_kept_only_for_a_refused_new_password(auth):
    _, secret = auth.operator("dana", role="fleet_viewer")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    backup = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": auth.fresh(secret)}).get_json()["data"]
    wrong_code = "000000" if auth.code(secret) != "000000" else "111111"
    change = {"current_password": PASSWORD, "new_password": "a brand new passphrase"}
    for code in (auth.fresh(secret), backup["backup_codes"][0]):
        # a weak new password leaves the code unspent
        resp = b.put("/api/v1/account/password", json={**change, "new_password": "short"},
                     headers={"X-Fresh-Code": code})
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "weak_password"
        resp = b.put("/api/v1/account/password", json=change, headers={"X-Fresh-Code": code})
        assert resp.status_code == 200, resp.get_json()
        change = {"current_password": change["new_password"], "new_password": PASSWORD}
        auth.clock.advance(30)
    # the password is never checked without a valid code: no guess without the second factor
    resp = b.put("/api/v1/account/password", json={**change, "current_password": "not the password"},
                 headers={"X-Fresh-Code": wrong_code})
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"


def test_wrong_current_password_spends_the_code_and_counts_to_the_lock(auth):
    from ucm_console.auth import lockout

    _, secret = auth.operator("dana", role="fleet_viewer")
    auth.set(lockout.LOCKOUT_THRESHOLD, 3)
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    backup = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": auth.fresh(secret)}).get_json()["data"]
    code = backup["backup_codes"][0]
    wrong = {"current_password": "not the password", "new_password": "a brand new passphrase"}
    resp = b.put("/api/v1/account/password", json=wrong, headers={"X-Fresh-Code": code})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "refused"
    assert b.get("/api/v1/account/backup-codes").get_json()["data"]["remaining"] == 9
    resp = b.put("/api/v1/account/password", json=wrong, headers={"X-Fresh-Code": code})
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    resp = b.put("/api/v1/account/password", json=wrong, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "refused"
    # three failures: even the right password with a good code now meets the lock
    resp = b.put("/api/v1/account/password", json={**wrong, "current_password": PASSWORD},
                 headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 429 and resp.get_json()["error"]["code"] == "locked"


def test_password_change_never_trusts_a_skipped_validate_hook(auth):
    # a fresh-code checker that skips the hook must still meet a refusal, never a 500 or a stored weak password
    from ucm_console import policy
    policy.set_fresh_code_checker(auth.app, lambda operator, decl: True)
    _, secret = auth.operator("hook-skip", role="fleet_viewer")
    b = auth.browser()
    auth.sign_in(b, "hook-skip", secret)
    assert b.put("/api/v1/account/password", json={}).status_code == 400
    weak = b.put("/api/v1/account/password", json={"current_password": secret, "new_password": "short"})
    assert weak.status_code == 400 and weak.get_json()["error"]["code"] == "weak_password"
