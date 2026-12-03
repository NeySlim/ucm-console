import contextlib

from tests.support.auth import PASSWORD


def test_password_that_is_not_utf8_is_refused_not_a_500(auth, caplog):
    _, secret = auth.operator("dana", role="fleet_viewer")
    here = auth.browser()
    auth.sign_in(here, "dana", secret)
    for body, code in (
        ('{"current_password": "%s", "new_password": "a brand \\ud800 passphrase"}' % PASSWORD, "weak_password"),
        ('{"current_password": "not \\udfff the password", "new_password": "a brand new passphrase"}', "refused"),
    ):
        resp = here.put("/api/v1/account/password", data=body, content_type="application/json",
                        headers={"X-Fresh-Code": auth.fresh(secret)})
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == code
    # a password that cannot be text is not a hash that cannot be verified
    assert "cannot be verified" not in caplog.text


def test_password_change_closes_other_sessions(auth):
    _, secret = auth.operator("dana", role="fleet_viewer")
    here, there = auth.browser(), auth.browser("10.0.0.6")
    auth.sign_in(here, "dana", secret)
    auth.sign_in(there, "dana", secret)
    before = here.cookie()
    body = {"current_password": "not the password", "new_password": "a brand new passphrase"}
    resp = here.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "refused"
    assert there.get("/api/v1/account/sessions").status_code == 200

    body["current_password"] = PASSWORD
    resp = here.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["other_sessions_closed"] == 1
    assert there.get("/api/v1/account/sessions").status_code == 401
    assert here.cookie() != before
    assert len(here.get("/api/v1/account/sessions").get_json()["data"]) == 1
    auth.sign_in(auth.browser(), "dana", secret, password="a brand new passphrase")


def test_new_backup_codes_need_a_fresh_code(auth):
    _, secret = auth.operator("dana", role="fleet_viewer")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    resp = b.post("/api/v1/account/backup-codes")
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    assert b.get("/api/v1/account/backup-codes").get_json()["data"]["remaining"] == 0

    first = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": auth.fresh(secret)})
    old = first.get_json()["data"]["backup_codes"]
    second = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": old[0]})
    assert second.status_code == 200
    new = second.get_json()["data"]["backup_codes"]
    assert not set(old) & set(new)
    # the old codes are gone with the renewal
    resp = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": old[1]})
    assert resp.status_code == 403
    assert b.get("/api/v1/account/backup-codes").get_json()["data"]["remaining"] == 10


def test_close_own_sessions(auth):
    _, secret = auth.operator("dana", role="fleet_viewer")
    here, phone, laptop = auth.browser(), auth.browser("10.0.0.6"), auth.browser("10.0.0.7")
    for b in (here, phone, laptop):
        auth.sign_in(b, "dana", secret)
    listed = here.get("/api/v1/account/sessions").get_json()["data"]
    assert len(listed) == 3 and sum(s["current"] for s in listed) == 1
    target = [s for s in listed if s["address"] == "10.0.0.6"][0]["id"]
    assert here.delete(f"/api/v1/account/sessions/{target}").status_code == 403
    resp = here.delete(f"/api/v1/account/sessions/{target}", headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 200
    assert phone.get("/api/v1/account/sessions").status_code == 401
    assert laptop.get("/api/v1/account/sessions").status_code == 200
    resp = here.delete("/api/v1/account/sessions", headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.get_json()["data"]["closed"] == 1
    assert laptop.get("/api/v1/account/sessions").status_code == 401
    assert here.get("/api/v1/account/sessions").status_code == 200


def test_password_change_hashes_outside_any_transaction(auth, monkeypatch):
    # a PBKDF2 run inside store.transaction() would hold the SQLite write lock for its whole length
    from ucm_console.auth import passwords, store

    _, secret = auth.operator("dana", role="fleet_viewer")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    real_transaction, open_at_hash, depth = store.transaction, [], [0]

    @contextlib.contextmanager
    def counted(*args, **kwargs):
        with real_transaction(*args, **kwargs) as conn:
            depth[0] += 1
            try:
                yield conn
            finally:
                depth[0] -= 1

    def watched(name):
        real = getattr(passwords, name)
        return lambda *args, **kwargs: (open_at_hash.append((name, depth[0])), real(*args, **kwargs))[1]

    monkeypatch.setattr(store, "transaction", counted)
    for name in ("verify_password", "hash_password"):
        monkeypatch.setattr(passwords, name, watched(name))
    body = {"current_password": "not the password", "new_password": "a brand new passphrase"}
    assert b.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": auth.fresh(secret)}
                 ).status_code == 400
    body["current_password"] = PASSWORD
    assert b.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": auth.fresh(secret)}
                 ).status_code == 200
    assert open_at_hash == [("verify_password", 0), ("verify_password", 0), ("hash_password", 0)]


def test_password_change_of_an_account_gone_during_the_hash(auth, monkeypatch):
    # no route removes an operator today: the account is made to vanish between the two transactions
    from ucm_console.auth import passwords, store

    _, secret = auth.operator("dana", role="fleet_viewer")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    real_verify, real_by_id, hashed = passwords.verify_password, store.by_id, []
    monkeypatch.setattr(passwords, "verify_password", lambda *a, **k: (hashed.append(1), real_verify(*a, **k))[1])
    monkeypatch.setattr(store, "by_id", lambda conn, ident: None if hashed else real_by_id(conn, ident))
    body = {"current_password": PASSWORD, "new_password": "a brand new passphrase"}
    resp = b.put("/api/v1/account/password", json=body, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert hashed and resp.status_code == 401 and resp.get_json()["error"]["code"] == "unauthenticated"
