"""Expiries of the MVP: each instance's nearest CA end, the console's key, the instance's TLS certificate."""
from .engine import DAY, epoch, iso
from .rules import RENEWAL


def _line(r, kind, at, now, **extra):
    return {"instance_id": r.id, "name": r.name, "kind": kind, "expires_at": iso(at), "days": int((at - now) // DAY),
            "renewal": RENEWAL[kind], **extra}


def within(line, now, horizon):
    """The one filter of a horizon in days: the list and its tile count the same lines."""
    return epoch(line["expires_at"]) <= now + horizon * DAY


def lines(reads, now, horizon=None):
    """Every expiry of these instances (posture.reading.Read) within `horizon` days (past ones included),
    soonest first; no CA is named, the contract gives counts and a date."""
    out = []
    for r in reads:
        data = r.state.get("data") if isinstance(r.state.get("data"), dict) else {}
        cas = data.get("cas") if isinstance(data.get("cas"), dict) else None
        nearest = epoch(cas.get("next_expiry")) if cas else None
        if nearest is not None:
            out.append(_line(r, "ca", nearest, now, expiring_90_days=cas.get("expiring_90_days"),
                             expiring_365_days=cas.get("expiring_365_days"), fresh=r.state.get("fresh") is True))
        key = epoch(r.key.get("expires_at"))
        if key is not None:
            out.append(_line(r, "console_key", key, now))
        certificate = epoch(r.certificate) if r.certificate is not None else None
        if certificate is not None:
            out.append(_line(r, "tls_certificate", certificate, now))
    if horizon is not None:
        out = [line for line in out if within(line, now, horizon)]
    out.sort(key=lambda line: (epoch(line["expires_at"]), line["name"], line["instance_id"], line["kind"]))
    return out
