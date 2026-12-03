"""The posture of one instance: a verdict per dimension, each with a phrase code and its parameters.

`evaluate` is pure: the same inputs give the same output, and the clock is a parameter. Nothing it has not read
is ever called in order: a dimension without fresh data is `unread`.
"""
import datetime

from ..collector import states
from . import release
from .rules import (
    ACTION, AVAILABILITY, AVAILABILITY_BY_STATE, BACKUP, BACKUP_FAILED, CA_CRITICAL_COUNT, CA_WARNING_COUNT,
    COMPLIANCE, DIMENSIONS, EXPIRY, FLEET_DIMENSIONS, KEY_WATCH_DAYS, LINK, LINK_ACTION_STATES, OK, REVOCATION,
    SEVERITY, TLS_WATCH_DAYS, UNREAD, VERSION, VERSION_ACTION_BEHIND, VERSION_WATCH_BEHIND, WATCH,
)

DAY = 86400


# what a datetime holds from the epoch: 1970-01-01 to 9999-12-31T23:59:59Z
FIRST_SECOND, LAST_SECOND = 0, 253402300799


def _in_range(seconds):
    return seconds if FIRST_SECOND <= seconds <= LAST_SECOND else None


def epoch(value):
    """Epoch seconds of an ISO 8601 instant (a naive one is UTC) or of a number; None when unreadable or out of
    [FIRST_SECOND, LAST_SECOND]."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return _in_range(int(value))
        except (OverflowError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.UTC)
        return _in_range(int(parsed.timestamp()))
    except (OverflowError, ValueError):
        return None


def iso(seconds):
    """ISO 8601 of epoch seconds; None out of [FIRST_SECOND, LAST_SECOND]."""
    if seconds is None or _in_range(seconds) is None:
        return None
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).isoformat(timespec="seconds")


def _finding(verdict, code, **params):
    return {"verdict": verdict, "code": code, "params": params}


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _block(data, name):
    value = data.get(name) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else None


# --- availability ------------------------------------------------------------------------------------------

def _nodes(data):
    """(answering, counted) of a cluster, a stopped node out of both; None when they were not read."""
    mode = _block(data, "mode")
    if mode is None or not isinstance(mode.get("ha"), bool):
        return None
    if not mode["ha"]:
        return False
    nodes = mode.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return None
    counted = [n for n in nodes if isinstance(n, dict) and n.get("stopped") is not True]
    # no node counted is no node read: never a cluster in order
    if not counted or any(not isinstance(n.get("stale"), bool) for n in counted):
        return None
    return sum(1 for n in counted if not n["stale"]), len(counted)


def _availability(state, data, fresh):
    name = state.get("state")
    if name in (states.DOWN, states.SAFE_MODE):
        return [_finding(ACTION, name, since=state.get("since"))]
    if name not in AVAILABILITY_BY_STATE:
        return [_finding(UNREAD, "availability_not_read", state=name)]
    if not fresh:
        return [_finding(UNREAD, "availability_stale", state=name, age_seconds=state.get("age_seconds"))]
    verdict = AVAILABILITY_BY_STATE[name]
    nodes = _nodes(data)
    if nodes is None:
        return [_finding(UNREAD, "nodes_not_read", state=name)]
    if nodes is False:
        return [_finding(verdict, name)]
    answering, counted = nodes
    if answering < counted:
        # a node silent without having stopped; the instance itself is at most degraded here
        return [_finding(WATCH, "nodes_not_answering", answering_nodes=answering, nodes=counted)]
    return [_finding(verdict, name, answering_nodes=answering, nodes=counted)]


# --- link --------------------------------------------------------------------------------------------------

def _days(left):
    return int(left // DAY)


def _link(state, key, certificate, now, fresh, legacy_warning):
    name = state.get("state")
    if name in LINK_ACTION_STATES:
        return [_finding(ACTION, f"link_{name}")]
    if not fresh:
        return [_finding(UNREAD, "link_not_read", state=name)]
    found = []
    flags = {f.get("code") for f in key.get("flags") or () if isinstance(f, dict)}
    expires = epoch(key.get("expires_at"))
    if "key_check_failed" in flags:
        # the key was not read again: its last columns say nothing of it now
        found.append(_finding(UNREAD, "key_not_read"))
    elif "key_no_expiry" in flags:
        found.append(_finding(WATCH, "key_no_expiry"))
    elif expires is not None:
        if expires - now < KEY_WATCH_DAYS * DAY:
            found.append(_finding(WATCH, "key_expires_soon", days=_days(expires - now), expires_at=iso(expires)))
    else:
        found.append(_finding(UNREAD, "key_not_read"))
    if "key_no_network" in flags:
        found.append(_finding(WATCH, "key_no_network"))
    certificate = epoch(certificate) if certificate is not None else None
    if certificate is None:
        found.append(_finding(UNREAD, "tls_not_read"))
    elif certificate - now < TLS_WATCH_DAYS * DAY:
        found.append(_finding(WATCH, "tls_expires_soon", days=_days(certificate - now),
                              expires_at=iso(certificate)))
    if legacy_warning and key.get("generation") == "legacy":
        found.append(_finding(WATCH, "legacy_instance"))
    return found or [_finding(OK, "link_ok")]


# --- data of the answer ------------------------------------------------------------------------------------

def _expiry(data, now):
    cas = _block(data, "cas")
    if cas is None:
        return [_finding(UNREAD, "cas_not_read")]
    total, active = _count(cas.get("total")), _count(cas.get("active"))
    critical, warning = _count(cas.get(CA_CRITICAL_COUNT)), _count(cas.get(CA_WARNING_COUNT))
    if None in (total, active, critical, warning):
        return [_finding(UNREAD, "cas_not_read")]
    # cas.expired keeps every expired CA forever: shown, never judged
    expired = _count(cas.get("expired"))
    if total == 0:
        return [_finding(OK, "no_ca", expired=expired)]
    if active == 0:
        return [_finding(WATCH, "no_valid_ca", cas_total=total, expired=expired)]
    nearest = epoch(cas.get("next_expiry"))
    # an unreadable date never hides a count the instance gave: only an ok rests on it
    if nearest is None and cas.get("next_expiry") is not None and critical == 0 and warning == 0:
        return [_finding(UNREAD, "cas_not_read")]
    params = {"next_expiry": iso(nearest) if nearest is not None else None,
              "days": _days(nearest - now) if nearest is not None else None, "expired": expired}
    if critical > 0:
        return [_finding(ACTION, "ca_expiring_critical", cas_expiring=critical, **params)]
    if warning > 0:
        return [_finding(WATCH, "ca_expiring_warning", cas_expiring=warning, **params)]
    return [_finding(OK, "ca_ok", **params)]


def _backup(data, objective, now):
    backup = _block(data, "backup")
    hours = objective["hours"]
    if backup is None or not isinstance(backup.get("scheduled"), bool):
        return [_finding(UNREAD, "backup_not_read")]
    outcome = backup.get("last_outcome")
    if not backup["scheduled"]:
        return [_finding(ACTION, "backup_not_scheduled")]
    if outcome == BACKUP_FAILED:
        return [_finding(ACTION, "backup_failed", last_outcome_at=backup.get("last_outcome_at"))]
    if backup.get("last_archive_at") is None:
        return [_finding(WATCH, "backup_no_archive_yet", objective_hours=hours)]
    written = epoch(backup.get("last_archive_at"))
    if written is None:
        return [_finding(UNREAD, "backup_not_read")]
    age = max(0, now - written)
    params = {"age_hours": age // 3600, "objective_hours": hours, "last_archive_at": iso(written)}
    if age > hours * 3600:
        return [_finding(WATCH, "backup_too_old", **params)]
    return [_finding(OK, "backup_ok", **params)]


def _version(state, data, current):
    if state.get("state") == states.UNSUPPORTED:
        return [_finding(ACTION, "version_unsupported")]
    running = data.get("version") if isinstance(data, dict) else None
    mine = release.parse(running)
    if mine is None:
        return [_finding(UNREAD, "version_unreadable")]
    channel = data.get("update_channel")
    reference = (current or {}).get(channel) if isinstance(channel, str) else None
    theirs = release.parse(reference) if reference else None
    if theirs is None:
        return [_finding(UNREAD, "version_no_reference", version=running.strip())]
    params = {"version": running.strip(), "current": reference}
    if mine.major < theirs.major:
        return [_finding(ACTION, "version_older_major", **params)]
    if mine.major > theirs.major:
        return [_finding(OK, "version_ahead", behind=0, **params)]
    behind = theirs.effective_build - mine.effective_build
    if behind >= VERSION_ACTION_BEHIND:
        return [_finding(ACTION, "version_behind", behind=behind, **params)]
    if behind >= VERSION_WATCH_BEHIND:
        return [_finding(WATCH, "version_behind", behind=behind, **params)]
    if behind <= 0 and mine < theirs:
        # the same build count but an earlier pre-release: never "up to date"
        return [_finding(WATCH, "version_older_pre_release", behind=0, **params)]
    return [_finding(OK, "version_ahead" if mine > theirs else "version_current", behind=0, **params)]


def _compliance(data):
    fips = _block(data, "fips")
    if fips is None or not isinstance(fips.get("requested"), bool) or not isinstance(fips.get("active"), bool):
        return [_finding(UNREAD, "fips_not_read")]
    if not fips["requested"]:
        # neutral: nothing asked, nothing to judge
        return [_finding(OK, "fips_not_requested")]
    return [_finding(OK, "fips_active")] if fips["active"] else [_finding(ACTION, "fips_inactive")]


def _worst(findings):
    return max(findings, key=lambda f: SEVERITY[f["verdict"]])


def worst_of(dimensions):
    """The worst verdict of the dimensions that count: revocation never does."""
    verdicts = [dimensions[d]["verdict"] for d in FLEET_DIMENSIONS if d in dimensions]
    return max(verdicts, key=SEVERITY.get) if verdicts else UNREAD


def evaluate(state, key, certificate, objective, current, now, legacy_warning=False):
    """The posture of one instance.

    `state`: the state view of the collector (`state`, `fresh`, `age_seconds`, `since`, `data`); `key`:
    `expires_at`, `flags`, `generation` of the console's key; `certificate`: epoch seconds of the end of the
    instance's TLS certificate, or None; `objective`: `hours` (and `label`) of the backup objective; `current`:
    {channel: current version}; `now`: epoch seconds; `legacy_warning`: the setting that flags UCM 3.1 to 3.4.
    """
    fresh = state.get("fresh") is True and state.get("state") in states.ANSWERING
    data = state.get("data") if fresh and isinstance(state.get("data"), dict) else None
    found = {
        AVAILABILITY: _availability(state, data, fresh),
        LINK: _link(state, key or {}, certificate, now, fresh, legacy_warning),
        REVOCATION: [_finding(UNREAD, "revocation_not_read")],
    }
    if state.get("state") == states.UNSUPPORTED:
        found[VERSION] = _version(state, None, current)
    for dimension, judge in ((EXPIRY, lambda: _expiry(data, now)), (BACKUP, lambda: _backup(data, objective, now)),
                             (VERSION, lambda: _version(state, data, current)),
                             (COMPLIANCE, lambda: _compliance(data))):
        if dimension in found:
            continue
        found[dimension] = judge() if data is not None else [_finding(UNREAD, "not_read", state=state.get("state"))]
    dimensions = {}
    for dimension in DIMENSIONS:
        findings = sorted(found[dimension], key=lambda f: -SEVERITY[f["verdict"]])
        dimensions[dimension] = {**_worst(findings), "findings": findings}
    return {"worst": worst_of(dimensions), "dimensions": dimensions, "causes": causes(dimensions)}


def causes(dimensions):
    """What the queue "To handle" lists: each action or watch finding, version on action only, never revocation."""
    out = []
    for dimension in FLEET_DIMENSIONS:
        for f in dimensions[dimension]["findings"]:
            if f["verdict"] == ACTION or (f["verdict"] == WATCH and dimension != VERSION):
                out.append({"dimension": dimension, "nature": f["code"], "verdict": f["verdict"],
                            "params": f["params"]})
    return out
