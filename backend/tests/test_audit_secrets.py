import pytest

from tests.support.audit import rows, verify
from ucm_console import audit_sink
from ucm_console.audit import chain

DENIED = (
    {"password": "hunter2"},
    {"new_password": "x"},
    {"apiKey": "ucm_abcdef"},
    {"api_key": "ucm_abcdef"},
    {"key": "ucm_abcdef"},
    {"totp_secret": "JBSWY3DP"},
    {"code": "123456"},
    {"recovery_codes": ["a", "b"]},
    {"Authorization": "Bearer x"},
    {"private_key": "-----BEGIN"},
    {"session_token": "x"},
    {"instance": {"name": "paris", "secret": "x"}},
    {"changes": [{"field": "url"}, {"passphrase": "x"}]},
)


def test_denied_field_names_are_rejected(app):
    with app.app_context():
        audit_sink.record("instance_added", "ok", details={"key_prefix": "ucm_ab", "keys": ["a"], "name": "paris"})
        for details in DENIED:
            with pytest.raises(chain.DeniedField):
                audit_sink.record("instance_edited", "ok", details=details)
        # a password inside a URL never reaches the journal either
        audit_sink.record("instance_edited", "ok", details={
            "url": "https://admin:s3cr3t@ucm.example:8443/x", "hook": "https://h.example/cb?token=t0k3n&page=2"})
    stored = rows(app)
    assert [r["action"] for r in stored] == ["instance_added", "instance_edited"]
    assert "s3cr3t" not in stored[1]["details"] and "t0k3n" not in stored[1]["details"]
    assert "https://admin:***@ucm.example:8443/x" in stored[1]["details"]
    assert "cb?token=***&page=2" in stored[1]["details"]


def test_unknown_account_name_is_bounded_and_neutralised(app):
    typed = "\x1b[31mroot\x1b[0m\r\nfake entry\x00 " + "x" * 5000
    with app.test_request_context(headers={"User-Agent": "agent\x7f" + "y" * 2000}):
        audit_sink.record("unknown_account", "refused", details={"name": typed, "attempts": 3})
    stored = rows(app)[-1]
    with app.app_context():
        entry = chain.from_row(stored)
    name = entry["details"]["name"]
    assert len(name) <= chain.TEXT_LIMIT
    assert name.startswith("root\\r\\nfake entry\\x00\\u2028xx")
    assert not any(ord(c) < 0x20 or c in "\x7f " for c in name)
    assert entry["details"]["attempts"] == 3
    assert len(entry["user_agent"]) <= 256 and "\x7f" not in entry["user_agent"]
    assert verify(app).valid


@pytest.mark.parametrize("name", ["fresh_code", "mfa_code", "otp_code", "master_key", "signing_key", "pwd",
                                  "admin_pwd", "freshCode"])
def test_denied_suffixes_code_key_pwd(app, name):
    with app.app_context():
        with pytest.raises(chain.DeniedField):
            audit_sink.record("instance_edited", "ok", details={name: "x"})
        audit_sink.record("instance_edited", "ok", details={"hook": f"https://h.example/cb?{name}=v4lu3&page=2"})
    assert "v4lu3" not in rows(app)[-1]["details"]


def test_named_exceptions_are_kept(app):
    kept = {"reason": "last_admin", "error_code": "refused", "status_code": 409, "public_key": "MFkw",
            "key_prefix": "ucm_ab", "keys": ["a"]}
    with app.app_context():
        audit_sink.record("instance_edited", "ok", details=kept)
    assert rows(app)[-1]["details"] == chain.dumps(kept)
