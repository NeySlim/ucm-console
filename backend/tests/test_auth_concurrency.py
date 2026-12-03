"""Failures counted under parallel attempts: the threshold holds however many requests arrive together."""
import threading
import time

from sqlalchemy import text

from tests.support import audit as journal
from tests.support.auth import PASSWORD

from ucm_console import db
from ucm_console.auth import lockout, passwords, sessions, totp

THRESHOLD = 3
PARALLEL = 12
WRONG_CODE = "000000"


def _slow(monkeypatch, module, name, seconds=0.3):
    original = getattr(module, name)

    def slow(*args, **kwargs):
        time.sleep(seconds)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, slow)


def _together(calls):
    """Run the calls at once in threads; return their results."""
    start = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(i, call):
        start.wait()
        results[i] = call()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return results


def _failures(app, username):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM sign_in_failures WHERE username = :u"),
                            {"u": username}).scalar()


def _same_session(auth, browser):
    """Another client on the session of `browser`: the cookie and its CSRF token."""
    other = auth.browser()
    other.set_cookie(sessions.COOKIE, browser.cookie())
    other.environ_base["HTTP_X_CSRF_TOKEN"] = browser.environ_base["HTTP_X_CSRF_TOKEN"]
    return other


def _limits(auth):
    auth.set(lockout.LOCKOUT_THRESHOLD, THRESHOLD)
    auth.set(lockout.ADDRESS_LOCKOUT_THRESHOLD, 1000)


def test_parallel_wrong_passwords_stop_at_the_threshold(auth, monkeypatch):
    auth.operator("dana")
    _limits(auth)
    # a slow hash: every request is past the count before the first one is refused
    _slow(monkeypatch, passwords, "verify_password")
    browsers = [auth.browser() for _ in range(PARALLEL)]
    statuses = _together([
        (lambda b=b: b.post("/api/v1/auth/login", json={"username": "dana", "password": "wrong password!"})
         .status_code) for b in browsers])
    assert sorted(statuses) == [401] * THRESHOLD + [429] * (PARALLEL - THRESHOLD)
    assert _failures(auth.app, "dana") == THRESHOLD


def test_parallel_wrong_codes_stop_at_the_threshold(auth, monkeypatch):
    auth.operator("dana")
    _limits(auth)
    b = auth.browser()
    assert b.post("/api/v1/auth/login", json={"username": "dana", "password": PASSWORD}).status_code == 200
    _slow(monkeypatch, totp, "consume_code")
    clients = [_same_session(auth, b) for _ in range(PARALLEL)]
    statuses = _together([
        (lambda c=c: c.post("/api/v1/auth/second-factor", json={"code": WRONG_CODE}).status_code)
        for c in clients])
    assert sorted(statuses) == [401] * THRESHOLD + [429] * (PARALLEL - THRESHOLD)
    assert _failures(auth.app, "dana") == THRESHOLD


def test_parallel_wrong_fresh_codes_stop_at_the_threshold(auth, monkeypatch):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    _limits(auth)
    _slow(monkeypatch, totp, "code_is_good")
    clients = [_same_session(auth, b) for _ in range(PARALLEL)]
    statuses = _together([
        (lambda c=c: c.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": WRONG_CODE}).status_code)
        for c in clients])
    # the threshold-th failure locks: the requests after it are refused as locked
    assert sorted(statuses) == [403] * THRESHOLD + [429] * (PARALLEL - THRESHOLD)
    assert _failures(auth.app, "dana") == THRESHOLD


def test_a_success_during_the_hash_keeps_the_wrong_password_counted(auth, app, monkeypatch):
    # dana's second factor clears the failures while an attacker's wrong password is being hashed
    _, secret = auth.operator("dana")
    legit = auth.browser("10.0.0.7")
    resp = legit.post("/api/v1/auth/login", json={"username": "dana", "password": PASSWORD})
    assert resp.get_json()["data"]["state"] == "second_factor"
    real = passwords.verify_password
    done = []

    def during(hashed, password):
        if not done:
            done.append(legit.post("/api/v1/auth/second-factor", json={"code": auth.fresh(secret)}).status_code)
        return real(hashed, password)

    monkeypatch.setattr(passwords, "verify_password", during)
    attacker = auth.browser("10.0.0.9")
    assert attacker.post("/api/v1/auth/login", json={"username": "dana", "password": "wrong password!"}).status_code == 401
    assert done == [200]
    assert _failures(app, "dana") == 1


def test_parallel_wrong_current_passwords_stop_at_the_threshold(auth, monkeypatch):
    # each request has its own fresh code: the lock checked before the view cannot see the others yet
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    codes = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": auth.fresh(secret)}
                   ).get_json()["data"]["backup_codes"]
    _limits(auth)
    _slow(monkeypatch, passwords, "verify_password")
    clients = [_same_session(auth, b) for _ in codes]
    body = {"current_password": "wrong password!", "new_password": "a brand new passphrase"}
    statuses = _together([
        (lambda c=c, code=code: c.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": code})
         .status_code) for c, code in zip(clients, codes)])
    assert sorted(statuses) == [400] * THRESHOLD + [429] * (len(codes) - THRESHOLD)
    assert _failures(auth.app, "dana") == THRESHOLD


def test_a_password_changed_during_the_hash_is_not_overwritten(auth, monkeypatch):
    # dana changes her password from another session while this change is checking the old one
    _, secret = auth.operator("dana")
    here, there = auth.browser(), auth.browser("10.0.0.6")
    auth.sign_in(here, "dana", secret)
    auth.sign_in(there, "dana", secret)
    real = passwords.verify_password
    done = []

    def during(hashed, password):
        if not done:
            done.append(None)
            done[0] = there.put("/api/v1/account/password",
                                json={"current_password": PASSWORD, "new_password": "the one set elsewhere"},
                                headers={"X-Fresh-Code": auth.fresh(secret)}).status_code
        return real(hashed, password)

    code = auth.fresh(secret)
    monkeypatch.setattr(passwords, "verify_password", during)
    resp = here.put("/api/v1/account/password",
                    json={"current_password": PASSWORD, "new_password": "the one set here"},
                    headers={"X-Fresh-Code": code})
    assert done == [200]
    # not a wrong password: the one typed may well have been right (a rehash at sign-in changes the hash too)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "changed"
    assert "current password is not correct" not in resp.get_json()["error"]["message"]
    refused = [e for e in journal.entries(auth.app) if (e["action"], e["result"]) == ("password_changed", "refused")]
    assert refused[-1]["details"]["reason"] == "changed_meanwhile"
    assert _failures(auth.app, "dana") == 0
    monkeypatch.setattr(passwords, "verify_password", real)
    assert auth.browser().post("/api/v1/auth/login", json={"username": "dana", "password": "the one set here"}
                               ).status_code == 401
    auth.sign_in(auth.browser(), "dana", secret, password="the one set elsewhere")
