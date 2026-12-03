"""One vocabulary of audit actions: the registry, the documentation and what the routes write agree."""
import pathlib
import re

import pytest

from tests.support import audit as journal
from tests.support.auth import PASSWORD
from ucm_console import audit_sink

API_DOC = pathlib.Path(__file__).resolve().parents[2] / "docs" / "API.md"


def test_unknown_action_is_refused(app):
    with app.app_context():
        with pytest.raises(ValueError):
            audit_sink.record("auth.sign_in", "ok")
    assert journal.rows(app) == []


def test_documented_actions_are_the_registry():
    after = API_DOC.read_text(encoding="utf-8").split("### Audit actions", 1)[1].splitlines()
    start = next(i for i, line in enumerate(after) if line.startswith("|"))
    rows = []
    for line in after[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append(line)
    documented = set()
    for line in rows:
        documented.update(re.findall(r"`([a-z_]+)`", line.split("|")[1]))
    assert documented == set(audit_sink.ACTIONS)


def test_sign_in_and_account_routes_write_the_vocabulary(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    b.post("/api/v1/auth/login", json={"username": "dana", "password": "wrong password!"})
    b.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong password!"})
    auth.sign_in(b, "dana", secret)
    b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": "000000"})
    b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": auth.fresh(secret)})
    b.put("/api/v1/account/password", json={"current_password": PASSWORD, "new_password": "a brand new passphrase"},
          headers={"X-Fresh-Code": auth.fresh(secret)})
    b.delete("/api/v1/account/sessions", headers={"X-Fresh-Code": auth.fresh(secret)})
    created = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer"},
                     headers={"X-Fresh-Code": auth.fresh(secret)}).get_json()["data"]["operator"]["id"]
    for path in ("reset-password", "reset-second-factor", "unlock"):
        b.post(f"/api/v1/operators/{created}/{path}", headers={"X-Fresh-Code": auth.fresh(secret)})
    b.patch(f"/api/v1/operators/{created}", json={"state": "disabled"}, headers={"X-Fresh-Code": auth.fresh(secret)})
    b.post("/api/v1/auth/logout")
    written = [(e["action"], e["result"]) for e in journal.entries(auth.app)]
    assert written == [
        ("sign_in_failed", "failed"), ("unknown_account", "failed"), ("password_accepted", "ok"), ("sign_in", "ok"),
        ("step_up_failed", "refused"), ("backup_codes_renewed", "ok"), ("password_changed", "ok"),
        ("sessions_closed", "ok"), ("operator_created", "ok"), ("operator_password_reset", "ok"),
        ("operator_second_factor_reset", "ok"), ("operator_unlocked", "ok"), ("operator_updated", "ok"),
        ("sign_out", "ok"),
    ]
