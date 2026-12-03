from tests.support.auth import PASSWORD
from ucm_console.auth import lockout


def _try(b, username, password="wrong password!"):
    return b.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_account_delay_after_n_failures(auth):
    auth.operator("dana")
    auth.set(lockout.LOCKOUT_THRESHOLD, 3)
    auth.set(lockout.LOCKOUT_MINUTES, 15)
    b = auth.browser()
    for name in ("dana", "ghost"):
        for _ in range(3):
            assert _try(b, name).status_code == 401
        auth.clock.advance(60)
        # locked: even the right password waits, and an unknown name is locked the same way
        resp = _try(b, name, PASSWORD)
        assert resp.status_code == 429
        assert resp.get_json()["error"]["code"] == "locked"
        assert int(resp.headers["Retry-After"]) == 14 * 60
        # another address does not help an account
        assert _try(auth.browser("10.9.9.9"), name, PASSWORD).status_code == 429
    auth.clock.advance(14 * 60)
    resp = _try(b, "dana", PASSWORD)
    assert resp.status_code == 200 and resp.get_json()["data"]["state"] == "second_factor"


def test_address_delay_spares_other_addresses(auth):
    auth.operator("dana")
    auth.set(lockout.ADDRESS_LOCKOUT_THRESHOLD, 5)
    auth.set(lockout.LOCKOUT_THRESHOLD, 50)
    noisy = auth.browser("10.0.0.1")
    for i in range(5):
        assert _try(noisy, f"guess{i}").status_code == 401
    resp = _try(noisy, "dana", PASSWORD)
    assert resp.status_code == 429 and resp.get_json()["error"]["code"] == "locked"
    resp = _try(auth.browser("10.0.0.2"), "dana", PASSWORD)
    assert resp.status_code == 200


def test_rate_limit_per_address(auth):
    _, secret = auth.operator("dana")
    auth.set(lockout.ADDRESS_LOCKOUT_THRESHOLD, 1000)
    auth.set(lockout.LOCKOUT_THRESHOLD, 50)
    b = auth.browser("10.0.0.1")
    assert _try(b, "dana", PASSWORD).status_code == 200
    for i in range(lockout.RATE_LIMIT - 1):
        assert _try(auth.browser("10.0.0.1"), f"name{i}").status_code == 401
    # the second factor counts in the same limit
    resp = b.post("/api/v1/auth/second-factor", json={"code": auth.code(secret)})
    assert resp.status_code == 429
    resp = _try(b, "another")
    assert resp.status_code == 429
    assert resp.get_json()["error"]["code"] == "rate_limited"
    assert int(resp.headers["Retry-After"]) > 0
    assert _try(auth.browser("10.0.0.2"), "another").status_code == 401
    auth.clock.advance(lockout.RATE_WINDOW)
    assert _try(b, "another").status_code == 401


def test_code_failures_count_and_an_admin_unlocks(auth):
    _, admin_secret = auth.operator("dana")
    _, secret = auth.operator("sam", role="fleet_viewer")
    auth.set(lockout.LOCKOUT_THRESHOLD, 3)
    s = auth.browser("10.0.0.8")
    auth.sign_in(s, "sam", secret)
    wrong = lambda: "000000" if auth.code(secret) != "000000" else "111111"  # noqa: E731
    # a refused step-up code and a refused second-factor code are failures of the account
    assert s.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": wrong()}).status_code == 403
    assert s.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": wrong()}).status_code == 403
    other = auth.browser("10.0.0.9")
    assert _try(other, "sam", PASSWORD).status_code == 200
    assert other.post("/api/v1/auth/second-factor", json={"code": wrong()}).status_code == 401
    resp = _try(auth.browser("10.0.0.10"), "sam", PASSWORD)
    assert resp.status_code == 429 and resp.get_json()["error"]["code"] == "locked"

    a = auth.browser()
    auth.sign_in(a, "dana", admin_secret)
    sam = [o for o in a.get("/api/v1/operators").get_json()["data"] if o["username"] == "sam"][0]
    assert sam["locked"] is True
    resp = a.post(f"/api/v1/operators/{sam['id']}/unlock")
    assert resp.status_code == 200 and resp.get_json()["data"]["locked"] is False
    assert _try(auth.browser("10.0.0.10"), "sam", PASSWORD).status_code == 200


def test_ipv6_counts_per_64_prefix(auth):
    auth.operator("dana")
    auth.set(lockout.ADDRESS_LOCKOUT_THRESHOLD, 5)
    auth.set(lockout.LOCKOUT_THRESHOLD, 50)
    # five failures from five addresses of one /64: the whole prefix waits
    for i in range(5):
        assert _try(auth.browser(f"2001:db8:1:2::{i + 1:x}"), f"guess{i}").status_code == 401
    resp = _try(auth.browser("2001:db8:1:2:ffff::9"), "dana", PASSWORD)
    assert resp.status_code == 429 and resp.get_json()["error"]["code"] == "locked"
    assert _try(auth.browser("2001:db8:1:3::1"), "dana", PASSWORD).status_code == 200


def test_ipv6_rate_limit_per_64_prefix(auth):
    auth.set(lockout.ADDRESS_LOCKOUT_THRESHOLD, 1000)
    auth.set(lockout.LOCKOUT_THRESHOLD, 50)
    for i in range(lockout.RATE_LIMIT):
        assert _try(auth.browser(f"2001:db8::{i + 1:x}"), f"name{i}").status_code == 401
    resp = _try(auth.browser("2001:db8::abcd:1"), "another")
    assert resp.status_code == 429 and resp.get_json()["error"]["code"] == "rate_limited"
    assert _try(auth.browser("2001:db8:0:1::1"), "another").status_code == 401
