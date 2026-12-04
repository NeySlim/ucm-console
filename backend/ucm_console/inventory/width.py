"""How wide the console's key may be: an allow-list, so any scope or wildcard not named here is refused."""
import datetime
from dataclasses import dataclass

from ..instance_client.client import LEGACY

REQUIRED = "read:instance"
# not used by this version, admitted as they are (UCM's Instance management (fleet console) preset holds them)
ADMITTED = frozenset({REQUIRED, "write:backups", "write:updates", "read:settings"})
# admitted with a warning until UCM's preset drops it
WARNED = frozenset({"read:settings"})
EXPIRY_WARNING_DAYS = 14


@dataclass(frozen=True)
class Verdict:
    refused: tuple     # scopes in excess, in the order the instance gave them
    missing: tuple     # required scopes the key lacks
    warnings: tuple    # dicts with a stable `code`
    held: tuple = ()   # every scope judged: the one list stored and audited for the key

    @property
    def accepted(self):
        return not self.refused and not self.missing


def _parse(when):
    if not isinstance(when, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.UTC)


def judge(reading, ha, now):
    """`reading`: the KeyReading of the client; `ha`: the instance runs as a cluster; `now`: epoch seconds."""
    scopes = tuple(s for s in reading.scopes if isinstance(s, str))
    # what verify says the key holds (on all CAs or some) and what its row stores: the union is judged
    held = tuple(dict.fromkeys(s for s in scopes + tuple(reading.ca_scoped) + tuple(reading.row_scopes)
                               if isinstance(s, str)))
    refused = tuple(s for s in held if s not in ADMITTED)
    missing = () if REQUIRED in scopes else (REQUIRED,)
    warnings = [{"code": "read_settings"} for s in sorted(WARNED) if s in held]
    if not reading.allowed_networks:
        warnings.append({"code": "key_no_network"})
    expires = _parse(reading.expires_at)
    if reading.expires_at is None:
        warnings.append({"code": "key_no_expiry"})
    elif expires is not None:
        left = (expires - datetime.datetime.fromtimestamp(now, datetime.UTC)).total_seconds()
        if left < EXPIRY_WARNING_DAYS * 86400:
            warnings.append({"code": "key_expires_soon", "expires_at": reading.expires_at,
                             "days": max(0, int(left // 86400))})
    if reading.generation == LEGACY:
        warnings.append({"code": "legacy_instance"})
    if ha:
        warnings.append({"code": "ha_trusted_proxies"})
    return Verdict(refused, missing, tuple(warnings), held)
