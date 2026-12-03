"""TOTP (RFC 6238) with one-time use, and backup codes stored as SHA-256 of 80 random bits."""
import base64
import hashlib
import hmac
import io
import logging
import secrets
import unicodedata

import pyotp
import qrcode
import qrcode.image.svg
from sqlalchemy import text

from . import clock

log = logging.getLogger(__name__)

# one time step of clock drift either way, the most RFC 6238 §5.2 recommends
VALID_WINDOW = 1
ISSUER = "UCM Console"
BACKUP_CODE_COUNT = 10
_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def new_secret():
    return pyotp.random_base32()


def provisioning_uri(secret, username):
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=ISSUER)


def qr_code(uri):
    """The provisioning URI as an SVG data URI: dark modules on their own white ground, in every theme."""
    out = io.BytesIO()
    qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2).save(out)
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def matched_step(secret, code, now=None):
    """The time step whose code equals `code` within the window, or None."""
    if not secret or not code:
        return None
    code = unicodedata.normalize("NFKC", str(code)).strip()
    if not (code.isascii() and code.isdigit()):
        return None
    try:
        totp = pyotp.TOTP(secret)
        totp.byte_secret()
    except ValueError:
        log.warning("TOTP secret unusable: code refused")
        return None
    current = int((clock.now() if now is None else now) // totp.interval)
    for step in range(current - VALID_WINDOW, current + VALID_WINDOW + 1):
        if hmac.compare_digest(totp.generate_otp(step).encode(), code.encode()):
            return step
    return None


def claim_step(conn, operator_id, step):
    """Accept `step` once: it must be later than the last one accepted (conditional UPDATE, race-safe)."""
    claimed = conn.execute(
        text("UPDATE operators SET totp_last_step = :s WHERE id = :i AND totp_confirmed_at IS NOT NULL "
             "AND (totp_last_step IS NULL OR totp_last_step < :s)"),
        {"s": step, "i": operator_id},
    ).rowcount
    return claimed == 1


def _normalise_backup(code):
    if not isinstance(code, str):
        return None
    value = unicodedata.normalize("NFKC", code).upper().replace("-", "").replace(" ", "")
    if len(value) != 16 or any(c not in _B32 for c in value):
        return None
    return value


def _backup_hash(operator_id, value):
    return hashlib.sha256(f"{operator_id}:{value}".encode()).hexdigest()


def new_backup_codes(conn, operator_id):
    """Replace the operator's backup codes; the clear codes are returned once and only their hashes stay."""
    codes = []
    for _ in range(BACKUP_CODE_COUNT):
        value = "".join(secrets.choice(_B32) for _ in range(16))
        codes.append("-".join(value[i:i + 4] for i in range(0, 16, 4)))
    conn.execute(text("DELETE FROM backup_codes WHERE operator_id = :i"), {"i": operator_id})
    now = clock.now()
    for code in codes:
        conn.execute(
            text("INSERT INTO backup_codes (operator_id, code_hash, used_at, created_at) VALUES (:i, :h, NULL, :t)"),
            {"i": operator_id, "h": _backup_hash(operator_id, _normalise_backup(code)), "t": now},
        )
    return codes


def consume_backup_code(conn, operator_id, code):
    value = _normalise_backup(code)
    if value is None:
        return False
    spent = conn.execute(
        text("UPDATE backup_codes SET used_at = :t WHERE operator_id = :i AND code_hash = :h AND used_at IS NULL"),
        {"t": clock.now(), "i": operator_id, "h": _backup_hash(operator_id, value)},
    ).rowcount
    return spent == 1


def remaining_backup_codes(conn, operator_id):
    return conn.execute(
        text("SELECT COUNT(*) FROM backup_codes WHERE operator_id = :i AND used_at IS NULL"), {"i": operator_id}
    ).scalar()


def code_is_good(conn, operator, code):
    """What consume_code would accept, read without spending it."""
    from .. import crypto

    if not operator or operator["totp_confirmed_at"] is None or not operator["totp_secret"]:
        return False
    if isinstance(code, str) and len(code.strip()) <= 8:
        step = matched_step(crypto.unseal(operator["totp_secret"]), code)
        last = operator["totp_last_step"]
        return step is not None and (last is None or last < step)
    value = _normalise_backup(code)
    return value is not None and conn.execute(
        text("SELECT 1 FROM backup_codes WHERE operator_id = :i AND code_hash = :h AND used_at IS NULL"),
        {"i": operator["id"], "h": _backup_hash(operator["id"], value)},
    ).first() is not None


def consume_code(conn, operator, code):
    """A TOTP code of the confirmed secret, or a backup code; spent either way."""
    from .. import crypto

    if not operator or operator["totp_confirmed_at"] is None or not operator["totp_secret"]:
        return False
    if isinstance(code, str) and len(code.strip()) <= 8:
        step = matched_step(crypto.unseal(operator["totp_secret"]), code)
        return step is not None and claim_step(conn, operator["id"], step)
    return consume_backup_code(conn, operator["id"], code)
