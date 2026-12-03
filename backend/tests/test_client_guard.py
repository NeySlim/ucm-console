"""Address guard of the instance client, and the loopback seam that tests use instead of opening it."""
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.fake_instance import FakeInstance
from tests.support.loopback import LoopbackSeam, SeamRefused
from ucm_console import create_app, crypto, db, migrate, settings
from ucm_console.config import load_config
from ucm_console.instance_client import CONNECTOR_KEY, RESOLVER_KEY, InstanceClient, InstanceError, Target, Trust, \
    client_for

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
URL = "https://a.instance.test"


def _host_address():
    """An address of this host other than loopback: the source of the route to a documentation address
    (no packet sent), else what the host name resolves to."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    usable = [a for a in found if not a.startswith("127.") and a != "0.0.0.0"]
    return usable[0] if usable else None


REFUSED = {
    "loopback": "127.0.0.1",
    "loopback-v6": "::1",
    "loopback-other": "127.8.9.10",
    "link-local": "169.254.10.20",
    "link-local-v6": "fe80::1",
    "metadata": "169.254.169.254",
    "metadata-alibaba": "100.100.100.200",
    "metadata-oracle": "192.0.0.192",
    "metadata-v6": "fd00:ec2::254",
    "metadata-gcp-v6": "fd20:ce::254",
    "metadata-eks-pod-identity-v6": "fd00:ec2::23",
    "unspecified": "0.0.0.0",
    "unspecified-v6": "::",
    "multicast": "224.0.0.251",
    "multicast-v6": "ff02::1",
    "ipv4-mapped-loopback": "::ffff:127.0.0.1",
    "ipv4-mapped-metadata": "::ffff:169.254.169.254",
    "nat64-metadata": "64:ff9b::a9fe:a9fe",
    "6to4-loopback": "2002:7f00:1::",
    "compatible-loopback": "::7f00:1",
    "isatap-loopback": "2001:db8::5efe:7f00:1",
    "teredo-loopback": "2001:0:4136:e378:8000:63bf:80ff:fffe",
    "own-address": "own",
}



class Recorder:
    def __init__(self, answers):
        self.answers = list(answers)
        self.names, self.connections = [], []

    def resolver(self, host, port):
        self.names.append(host)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def connector(self, address, timeout=None):
        self.connections.append(address)
        raise ConnectionRefusedError(111, "recorder")


def _target(fake, url=URL):
    return Target(url, Trust("pin", pin=fake.certificate.spki_sha256), fake.api_key)


@pytest.mark.parametrize("address", list(REFUSED.values()), ids=list(REFUSED))
def test_refused_addresses(address):
    if address == "own":
        address = _host_address()
        if address is None:
            pytest.skip("this host has no address besides loopback")
    rec = Recorder([[address]])
    client = InstanceClient(rec.resolver, rec.connector)
    with pytest.raises(InstanceError) as err:
        client.read_state(Target(URL, Trust("system"), "ucm_ak_x"))
    assert err.value.code == "forbiddenAddress"
    with pytest.raises(InstanceError) as err:
        client.probe(URL)
    assert err.value.code == "forbiddenAddress"
    assert rec.connections == []


def test_console_own_address_is_refused(tmp_path, db_url):
    from tests.support.fixtures import make_config

    app = create_app(make_config(tmp_path, db_url, bind="10.9.8.7:9443"))
    try:
        rec = Recorder([["10.9.8.7"]])
        app.extensions[RESOLVER_KEY], app.extensions[CONNECTOR_KEY] = rec.resolver, rec.connector
        with pytest.raises(InstanceError) as err:
            client_for(app).probe(URL)
        assert err.value.code == "forbiddenAddress" and "own address" in err.value.detail
        assert rec.connections == []
    finally:
        db.engine_of(app).dispose()


def test_own_address_is_what_this_host_can_bind():
    from ucm_console.instance_client import guard

    assert guard.is_own_address(guard.parse("127.0.0.1"))
    assert not guard.is_own_address(guard.parse("192.0.2.77"))
    assert not guard.is_own_address(guard.parse("2001:db8::77"))


FIB_TRIE = """Main:
  +-- 0.0.0.0/0 3 0 5
     |-- 0.0.0.0
        /0 universe UNICAST
     +-- 10.1.2.0/24 2 0 2
        |-- 10.1.2.0
           /24 link UNICAST
        |-- 10.1.2.3
           /32 host LOCAL
        |-- 10.1.2.255
           /32 link BROADCAST
"""
IF_INET6 = ("fe80000000000000be2411fffe492c67 02 40 20 80    eth0\n"
            "fd123456000000000000000000000007 02 40 00 80    eth0\n")


def test_any_address_binds_then_the_interfaces_decide(monkeypatch, tmp_path):
    from ucm_console.instance_client import guard

    (tmp_path / "fib_trie").write_text(FIB_TRIE)
    (tmp_path / "if_inet6").write_text(IF_INET6)
    monkeypatch.setattr(guard, "_FIB_TRIE", str(tmp_path / "fib_trie"))
    monkeypatch.setattr(guard, "_IF_INET6", str(tmp_path / "if_inet6"))
    # ip_nonlocal_bind: this host binds any address, the sentinel included
    monkeypatch.setattr(guard, "_bindable", lambda address: True)
    assert guard.is_own_address(guard.parse("10.1.2.3"))
    assert guard.is_own_address(guard.parse("fd12:3456::7"))
    assert not guard.is_own_address(guard.parse("10.1.2.4"))
    assert not guard.is_own_address(guard.parse("10.1.2.255"))
    assert not guard.is_own_address(guard.parse("fd12:3456::8"))


def test_a_wider_local_route_covers_its_whole_range(monkeypatch, tmp_path):
    from ucm_console.instance_client import guard

    # `ip route add local 192.0.2.0/24 dev lo` (AnyIP): the host serves every address of the range
    anyip = FIB_TRIE.replace("Main:\n", "Local:\n  +-- 192.0.2.0/24 2 0 2\n     |-- 192.0.2.0\n        /24 host LOCAL\n"
                                         "Main:\n")
    (tmp_path / "fib_trie").write_text(anyip)
    (tmp_path / "if_inet6").write_text(IF_INET6)
    monkeypatch.setattr(guard, "_FIB_TRIE", str(tmp_path / "fib_trie"))
    monkeypatch.setattr(guard, "_IF_INET6", str(tmp_path / "if_inet6"))
    monkeypatch.setattr(guard, "_bindable", lambda address: True)
    assert guard.is_own_address(guard.parse("192.0.2.0"))
    assert guard.is_own_address(guard.parse("192.0.2.77"))
    assert guard.is_own_address(guard.parse("10.1.2.3"))
    assert not guard.is_own_address(guard.parse("192.0.3.1"))
    assert not guard.is_own_address(guard.parse("10.1.2.4"))


def test_a_policy_table_local_route_is_not_the_console_s(monkeypatch, tmp_path):
    from ucm_console.instance_client import guard

    # TPROXY or Cilium: `ip route add local 0.0.0.0/0 dev lo table 100` lives in a policy table
    tproxy = FIB_TRIE + "Id 100:\n  +-- 0.0.0.0/0 2 0 2\n     |-- 0.0.0.0\n        /0 host LOCAL\n"
    (tmp_path / "fib_trie").write_text(tproxy)
    (tmp_path / "if_inet6").write_text(IF_INET6)
    monkeypatch.setattr(guard, "_FIB_TRIE", str(tmp_path / "fib_trie"))
    monkeypatch.setattr(guard, "_IF_INET6", str(tmp_path / "if_inet6"))
    monkeypatch.setattr(guard, "_bindable", lambda address: True)
    assert guard.is_own_address(guard.parse("10.1.2.3"))
    assert not guard.is_own_address(guard.parse("198.51.100.7"))


def test_one_refused_address_refuses_the_name():
    rec = Recorder([["10.1.2.3", "127.0.0.1"]])
    with pytest.raises(InstanceError) as err:
        InstanceClient(rec.resolver, rec.connector).probe(URL)
    assert err.value.code == "forbiddenAddress" and rec.connections == []


@pytest.mark.parametrize("address", ["10.20.30.40", "172.16.5.6", "192.168.1.10", "100.64.1.1", "fd12:3456::7",
                                     "198.51.100.7"])
def test_private_network_is_allowed(address, fake_instance):
    opened = []

    def connector(addr, timeout=None):
        opened.append(addr)
        return socket.create_connection(("127.0.0.1", fake_instance.port), timeout)

    client = InstanceClient(lambda host, port: [address], connector)
    reply = client.read_state(_target(fake_instance))
    assert reply.data["schema_version"] == 1
    assert opened == [(address, 443)]


def test_name_is_resolved_once(fake_instance):
    seam = LoopbackSeam()
    first = seam.add("a.instance.test", fake_instance)
    answers = iter([[first], ["127.0.0.1"], ["127.0.0.1"], ["127.0.0.1"]])
    asked = []

    def resolver(host, port):
        asked.append(host)
        return next(answers)

    opened = []

    def connector(address, timeout=None):
        opened.append(address[0])
        if address[0] != first:
            return socket.create_connection(("127.0.0.1", 1), timeout)
        return seam.connector(address, timeout)

    client = InstanceClient(resolver, connector)
    assert client.read_state(_target(fake_instance)).data["schema_version"] == 1
    assert asked == ["a.instance.test"]
    assert opened == [first]


def test_probe_resolves_once_for_its_two_handshakes(fake_instance):
    seam = LoopbackSeam()
    first = seam.add("a.instance.test", fake_instance)
    answers = iter([[first], ["127.0.0.1"]])
    asked = []

    def resolver(host, port):
        asked.append(host)
        return next(answers)

    cert = InstanceClient(resolver, seam.connector).probe(URL)
    assert cert.trusted_by_system is False
    assert asked == ["a.instance.test"]


def test_proxy_environment_is_ignored(fake_instance, seam_client, monkeypatch, tmp_path):
    proxy = socket.create_server(("127.0.0.1", 0))
    proxy.settimeout(0.5)
    address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
    bogus = tmp_path / "bogus.pem"
    bogus.write_text("not a certificate")
    (tmp_path / ".netrc").write_text("machine a.instance.test login stolen password stolen\n")
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, address)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(bogus))
    monkeypatch.setenv("CURL_CA_BUNDLE", str(bogus))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NETRC", str(tmp_path / ".netrc"))
    try:
        assert seam_client.read_state(_target(fake_instance)).data["schema_version"] == 1
        with pytest.raises(TimeoutError):
            proxy.accept()
    finally:
        proxy.close()
    (_method, _path, headers), = fake_instance.requests()
    assert headers["authorization"] == f"Bearer {fake_instance.api_key}"
    assert "stolen" not in repr(headers)


@pytest.mark.parametrize("url", ["http://a.instance.test", "HTTP://a.instance.test:443/", "ftp://a.instance.test",
                                 "//a.instance.test", "a.instance.test"])
def test_http_scheme_is_refused(url):
    rec = Recorder([["10.0.0.1"]])
    client = InstanceClient(rec.resolver, rec.connector)
    for call in (lambda: client.probe(url), lambda: client.read_state(Target(url, Trust("system"), "ucm_ak_x"))):
        with pytest.raises(InstanceError) as err:
            call()
        assert err.value.code == "invalid"
    assert rec.names == [] and rec.connections == []


@pytest.mark.parametrize("url", ["https://user:pw@a.instance.test", "https://a.instance.test/?x=1",
                                 "https://a.instance.test/#f", "https://a.instance.test:99999",
                                 "https://a.instance.test/a b", "https://", "https://é.instance.test"])
def test_malformed_address_is_refused(url):
    rec = Recorder([["10.0.0.1"]])
    with pytest.raises(InstanceError) as err:
        InstanceClient(rec.resolver, rec.connector).probe(url)
    assert err.value.code == "invalid" and rec.names == []


def test_seam_reaches_the_local_fake_server(config, fake_instance, loopback_seam):
    from tests.support.serve_with_seam import app_with_seam

    app = app_with_seam(config, loopback_seam)
    try:
        with app.app_context():
            reply = client_for(app).read_state(_target(fake_instance))
        assert reply.data["instance_id"] == "5f0c2b9e8d7a4c1e9b3a6d2f1e0c9b8a"
        assert loopback_seam.resolved == ["a.instance.test"]
    finally:
        db.engine_of(app).dispose()


def test_seam_refuses_a_real_name(fake_instance, loopback_seam, seam_client, monkeypatch):
    asked = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: asked.append(a) or [])
    for name in ("ucm.corp.internal", "example.com.evil.net", "localhost", "a.instance.test.attacker.io"):
        with pytest.raises(SeamRefused):
            loopback_seam.resolver(name, 443)
        with pytest.raises(InstanceError) as err:
            seam_client.read_state(_target(fake_instance, f"https://{name}"))
        assert err.value.code == "connect"
    with pytest.raises(ValueError):
        loopback_seam.add("ucm.corp.internal", fake_instance)
    assert asked == []
    assert fake_instance.settled_connections() == []


@pytest.mark.parametrize("address", ["127.0.0.1", "::1"])
def test_seam_keeps_the_address_guard(address, loopback_seam, seam_client):
    with FakeInstance() as fake:
        loopback_seam.add("a.instance.test", fake, address=address)
        with pytest.raises(InstanceError) as err:
            seam_client.read_state(_target(fake))
        assert err.value.code == "forbiddenAddress"
        with pytest.raises(InstanceError) as err:
            seam_client.probe(URL)
        assert err.value.code == "forbiddenAddress"
        assert fake.settled_connections() == [] and fake.bytes_received() == 0


def _loopback_resolution(port):
    def getaddrinfo(host, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
    return getaddrinfo


def test_production_app_refuses_loopback(app, monkeypatch):
    with FakeInstance(("ucm.corp.internal",)) as fake:
        monkeypatch.setattr(socket, "getaddrinfo", _loopback_resolution(fake.port))
        assert RESOLVER_KEY not in app.extensions and CONNECTOR_KEY not in app.extensions
        with app.app_context():
            with pytest.raises(InstanceError) as err:
                client_for(app).read_state(_target(fake, f"https://ucm.corp.internal:{fake.port}"))
        assert err.value.code == "forbiddenAddress"
        assert fake.settled_connections() == []


def _documented_variables():
    names = set()
    for path in [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))]:
        names.update(re.findall(r"\bCONSOLE_[A-Z_]+\b", path.read_text(encoding="utf-8")))
    names.discard("CONSOLE_TEST_PG_URL")
    return sorted(names)


def _permissive(defn):
    if defn.type == "networks":
        return ["127.0.0.0/8", "::1/128", "0.0.0.0/0", "::/0"][: (defn.bounds or (0, 4))[1]]
    if defn.type == "bool":
        return True
    if defn.type == "int":
        return (defn.bounds or (0, 1))[1]
    return "127.0.0.1"[: (defn.bounds or (0, 9))[1]]


def test_no_setting_or_environment_installs_the_seam(tmp_path, db_url, monkeypatch):
    values = {
        "CONSOLE_DATA_DIR": str(tmp_path / "data"),
        "CONSOLE_DATABASE_URL": db_url,
        "CONSOLE_KEY_ENCRYPTION_KEY": crypto.generate_key().decode(),
        "CONSOLE_TLS_CERT": str(tmp_path / "cert.pem"),
        "CONSOLE_TLS_KEY": str(tmp_path / "key.pem"),
        "CONSOLE_WORKERS": "3",
        "CONSOLE_FRONTEND_DIST": str(tmp_path / "dist"),
        "CONSOLE_BIND": "127.0.0.1:9443",
        "CONSOLE_TRUSTED_PROXIES": "127.0.0.0/8",
        "CONSOLE_ALLOWED_NETWORKS": "127.0.0.0/8",
        "CONSOLE_COLLECTOR": "off",
    }
    documented = _documented_variables()
    assert documented, "the docs name no CONSOLE_ variable"
    for name in documented:
        monkeypatch.setenv(name, values.get(name, "127.0.0.1"))
    app = create_app(load_config())
    try:
        migrate.upgrade(db.engine_of(app))
        with app.app_context():
            for key, defn in settings.REGISTRY.items():
                settings.set(key, _permissive(defn))
            assert RESOLVER_KEY not in app.extensions and CONNECTOR_KEY not in app.extensions
            with FakeInstance(("ucm.corp.internal",)) as fake:
                monkeypatch.setattr(socket, "getaddrinfo", _loopback_resolution(fake.port))
                with pytest.raises(InstanceError) as err:
                    client_for(app).read_state(_target(fake, f"https://ucm.corp.internal:{fake.port}"))
                assert err.value.code == "forbiddenAddress"
                assert fake.settled_connections() == []
    finally:
        db.engine_of(app).dispose()


def test_package_never_imports_the_test_support():
    code = (
        "import pkgutil, importlib, sys, ucm_console\n"
        "for m in pkgutil.walk_packages(ucm_console.__path__, 'ucm_console.'):\n"
        "    if not m.name.endswith('__main__'):\n"
        "        importlib.import_module(m.name)\n"
        "bad = sorted(n for n in sys.modules if n == 'tests' or n.startswith('tests.'))\n"
        "print(len([n for n in sys.modules if n.startswith('ucm_console.')]))\n"
        "sys.exit(1 if bad else 0)\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("CONSOLE_")}
    result = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True,
                            timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert int(result.stdout.split()[-1]) > 10
