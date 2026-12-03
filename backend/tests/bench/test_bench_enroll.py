"""Enrolment through the console's routes against real instances: accepted keys, each refusal, the duplicate."""
import datetime
import socket

import pytest

from tests.bench import ucm


def _row(bench, name, role):
    """The key's row as the observer reads it: its own route on 3.5 and later, the account's list before."""
    url, observer, key_id = bench.url(name), bench.key(name, "observer"), bench.key_id(name, role)
    if bench.generation(name) == "recent":
        status, payload = ucm.key_row(url, observer, key_id)
        assert status == 200, (status, payload)
        return payload["data"]
    status, payload = ucm.call(url, "GET", "/api/v2/account/apikeys", observer)
    assert status == 200, (status, payload)
    rows = [r for r in payload["data"] if r["id"] == key_id]
    assert len(rows) == 1, rows
    return rows[0]


@pytest.mark.parametrize("name,role", [("old", "instance"), ("stable", "instance"), ("stable", "preset"),
                                       ("pg", "instance"), ("ha", "instance"), ("next", "instance"),
                                       ("next", "preset")])
def test_add_with_pinned_key_then_first_poll_is_up(bench, console, name, role):
    shown = console.added(name, bench.url(name), bench.key(name, role))
    assert shown["trust_mode"] == "pin" and shown["has_key"] is True
    assert shown["generation"] == bench.generation(name)
    assert shown["ha"] is bench.instance(name)["balancer"]
    assert bench.key(name, role).startswith(shown["key_prefix"])
    outcome = console.poll(shown["id"])
    assert outcome is not None and outcome.answered
    view = console.state(shown["id"])
    assert (view["state"], view["cause"], view["fresh"]) == ("up", "ok", True)
    assert view["data"]["instance_id"] == shown["instance_id"]


@pytest.mark.parametrize("name", ["stable", "next"])
def test_too_wide_key_is_refused_naming_the_scope(bench, console, name):
    resp = console.add(name, bench.url(name), bench.key(name, "wide"))
    assert resp.status_code == 400
    refusal = resp.get_json()["error"]
    assert refusal["code"] == "keyTooWide"
    assert refusal["scopes"] == ["write:certificates"]
    assert "write:certificates" in refusal["message"]
    assert console.instances()["total"] == 0


@pytest.mark.parametrize("name", ["stable", "next"])
def test_key_without_read_instance_is_refused_naming_the_scope(bench, console, name):
    # UCM answers 403 on the state route: the console reads the key and names the scope it lacks
    resp = console.add(name, bench.url(name), bench.key(name, "missing"))
    assert resp.status_code == 400, resp.get_json()
    refusal = resp.get_json()["error"]
    assert refusal["code"] == "keyMissingScope" and refusal["scopes"] == ["read:instance"]
    assert console.instances()["total"] == 0


@pytest.mark.parametrize("name", ["old", "stable", "next"])
def test_expired_key_gives_the_401_diagnostic(bench, console, name):
    # the observer sees the row active with its expiry passed: the 401 is the expiry, not another refusal
    row = _row(bench, name, "expired")
    assert row["is_active"] is True
    expires = datetime.datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
    assert (expires if expires.tzinfo else expires.replace(tzinfo=datetime.UTC)) < datetime.datetime.now(datetime.UTC)
    resp = console.add(name, bench.url(name), bench.key(name, "expired"))
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "401"
    assert console.instances()["total"] == 0


@pytest.mark.parametrize("name", ["stable", "next"])
def test_key_bound_to_another_network_gives_the_403_diagnostic(bench, console, name):
    resp = console.add(name, bench.url(name), bench.key(name, "network"))
    assert resp.status_code == 502
    assert resp.get_json()["error"]["code"] == "403network"
    assert console.instances()["total"] == 0


def test_duplicate_instance_is_refused(bench, console):
    url = bench.url("stable")
    first = console.added("stable", url, bench.key("stable", "instance"))
    again = console.add("stable again", url, bench.key("stable", "preset"))
    assert again.status_code == 409 and again.get_json()["error"]["code"] == "duplicate"
    # the same instance under another name: told apart by the instance_id it reports, read with the key
    other = console.add("stable by alias", bench.instance("stable")["alias_url"], bench.key("stable", "preset"))
    assert other.status_code == 409, other.get_json()
    refusal = other.get_json()["error"]
    assert refusal["code"] == "duplicate" and refusal["instance"]["id"] == first["id"]
    assert console.instances()["total"] == 1


@pytest.mark.parametrize("name", ["old", "stable", "next"])
def test_instance_reached_by_its_address_gives_the_redirect_diagnostic(bench, console, name):
    # without a base_url, UCM sends a request by IP address to its own name (UCM_FQDN)
    url = bench.url(name)
    host = url.split("//", 1)[1].rsplit(":", 1)[0]
    resp = console.add(f"{name} by address", url.replace(host, socket.gethostbyname(host)),
                       bench.key(name, "instance"))
    assert resp.status_code == 502, resp.get_json()
    refusal = resp.get_json()["error"]
    assert refusal["code"] == "redirect"
    assert refusal["params"]["location"].startswith(url + "/")
    assert console.instances()["total"] == 0


def test_ucm_3_0_is_refused_as_unsupported(bench, console):
    resp = console.add("legacy", bench.url("legacy"), bench.key("legacy", "read"))
    assert resp.status_code == 502, resp.get_json()
    assert resp.get_json()["error"]["code"] == "noRoute"
    assert console.instances()["total"] == 0
