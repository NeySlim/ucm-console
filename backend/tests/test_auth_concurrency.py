"""Failures counted under parallel attempts: the threshold holds however many requests arrive together."""
import threading
import time

from sqlalchemy import text

from ucm_console import db
from ucm_console.auth import lockout, passwords

THRESHOLD = 3
PARALLEL = 12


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
