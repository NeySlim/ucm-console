"""The collector's states against real instances: stopped, new certificate, revoked key, a real backup."""
import datetime
import ssl
import time

import pytest
from sqlalchemy import text

from tests.bench import ucm
from ucm_console import crypto, db


def test_stopped_instance_turns_unreachable_then_up_again(bench, console, channel):
    shown = console.added("old", bench.url("old"), bench.key("old", "instance"))
    console.poll(shown["id"])
    assert console.state(shown["id"])["state"] == "up"
    channel.stop("old")
    try:
        states = [console.poll(shown["id"]).state for _ in range(3)]
        # two failures keep the last state, the third makes it down: never a verdict on one lost answer
        assert states == ["up", "up", "down"]
        view = console.state(shown["id"])
        assert view["state"] == "down" and view["cause"] in ("connect", "timeout", "down"), view
        assert view["fresh"] is False
    finally:
        channel.start("old")
    assert console.poll(shown["id"]).state == "up"
    assert [t["to"] for t in console.history(shown["id"])][:2] == ["up", "down"]


def test_instance_with_a_new_certificate_turns_tls_mismatch_and_gets_no_key(bench, console, channel, monkeypatch):
    key = bench.key("stable", "instance")
    shown = console.added("stable", bench.url("stable"), key)
    assert console.poll(shown["id"]).state == "up"
    channel.new_cert("stable")
    assert console.probe(bench.url("stable"))["public_key_sha256"] != shown["public_key_sha256"]
    sent = []
    original = ssl.SSLSocket.sendall

    def recording(sock, data, *args):
        sent.append(bytes(data))
        return original(sock, data, *args)

    monkeypatch.setattr(ssl.SSLSocket, "sendall", recording)
    outcome = console.poll(shown["id"])
    assert (outcome.state, outcome.cause) == ("tls_mismatch", "tlsMismatch")
    # suspended: the next poll asks nothing until a console_admin confirms
    assert console.poll(shown["id"]) is None
    assert not any(key.encode() in d or b"Authorization" in d for d in sent), "a request left for the new key"
    view = console.state(shown["id"])
    assert view["state"] == "tls_mismatch" and view["suspended"] is True


def test_revoked_key_turns_auth_failed(bench, console):
    shown = console.added("stable", bench.url("stable"), bench.key("stable", "spare1"))
    assert console.poll(shown["id"]).state == "up"
    ucm.revoke(bench.url("stable"), bench.key("stable", "observer"), bench.key_id("stable", "spare1"))
    outcome = console.poll(shown["id"])
    assert (outcome.state, outcome.cause) == ("auth_failed", "401")


@pytest.mark.parametrize("name", ["stable", "next"])
def test_key_that_lost_read_instance_turns_auth_failed_with_its_flag(bench, console, name):
    # the stored key swapped for one without read:instance: UCM refuses the state route with a 403
    shown = console.added(name, bench.url(name), bench.key(name, "instance"))
    assert console.poll(shown["id"]).state == "up"
    with console.app.app_context():
        sealed = crypto.seal(bench.key(name, "missing"))
        with db.engine_of(console.app).begin() as conn:
            conn.execute(text("UPDATE instances SET api_key_sealed = :k WHERE id = :i"), {"k": sealed, "i": shown["id"]})
    for _ in range(4):
        outcome = console.poll(shown["id"])
        assert (outcome.state, outcome.cause) == ("auth_failed", "keyMissingScope")
    view = console.state(shown["id"])
    assert {"code": "key_missing_scope", "scopes": ["read:instance"]} in view["key"]["flags"]


def _when(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_backup_block_follows_a_real_backup(bench, console):
    url = bench.url("stable")
    shown = console.added("stable", url, bench.key("stable", "instance"))
    console.poll(shown["id"])
    before = console.state(shown["id"])["data"]["backup"]
    assert before["scheduled"] is True
    started = time.time()
    ucm.backup(url, bench.key("stable", "observer"), "Bench-backup-" + str(int(started)) + "-x9!")
    console.poll(shown["id"])
    after = console.state(shown["id"])["data"]["backup"]
    assert after["last_archive_at"] is not None, after
    written = _when(after["last_archive_at"]).timestamp()
    assert started - 120 <= written <= time.time() + 120
    if before["last_archive_at"] is not None:
        assert written > _when(before["last_archive_at"]).timestamp()
