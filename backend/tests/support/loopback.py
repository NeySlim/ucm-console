"""The loopback seam: how tests and E2E reach local fake instances without opening the address guard.

The resolver answers only names reserved for examples (RFC 2606, RFC 6761) with an address of
192.0.2.0/24 (RFC 5737), which the guard judges like any private network; the connector then opens
the socket to the fake server on 127.0.0.1 that address stands for. Nothing in ucm_console admits
loopback: an address the resolver returns is still guarded before the connector runs.
"""
import ipaddress
import socket

import pytest

from ucm_console.instance_client import CONNECTOR_KEY, RESOLVER_KEY, InstanceClient

from .fake_instance import DEFAULT_NAME, FakeInstance

SEAM_NETWORK = ipaddress.ip_network("192.0.2.0/24")
EXAMPLE_DOMAINS = ("test", "example", "example.com", "example.net", "example.org")


class SeamRefused(socket.gaierror):
    """A name the seam never resolves: it is not reserved for examples."""


def is_example_name(name):
    name = name.rstrip(".").lower()
    return any(name == d or name.endswith("." + d) for d in EXAMPLE_DOMAINS)


class LoopbackSeam:
    def __init__(self):
        self._names = {}      # name -> address the resolver answers
        self._targets = {}    # address -> (host, port) the connector really opens
        self._next = 1
        self.resolved = []    # every name asked, in order

    def add(self, name, server, address=None):
        """Map `name` to the fake `server` (anything with a `port` on 127.0.0.1, or a port number).
        `address` overrides the one the seam allots; tests use it to make the resolver lie."""
        if not is_example_name(name):
            raise ValueError(f"{name!r} is not a name reserved for examples")
        if address is None:
            if self._next > 254:
                raise ValueError("the seam has no address left")
            address = str(SEAM_NETWORK[self._next])
            self._next += 1
        port = server if isinstance(server, int) else server.port
        self._names[name.rstrip(".").lower()] = address
        self._targets[address] = ("127.0.0.1", port)
        return address

    def resolver(self, host, port):
        self.resolved.append(host)
        try:
            # an address is its own resolution, as getaddrinfo gives it: the guard judges it, the seam never
            return [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            pass
        if not is_example_name(host):
            raise SeamRefused(socket.EAI_NONAME, f"the loopback seam does not resolve {host!r}")
        address = self._names.get(host.rstrip(".").lower())
        if address is None:
            raise socket.gaierror(socket.EAI_NONAME, "unknown name")
        return [address]

    def connector(self, address, timeout=None):
        target = self._targets.get(address[0])
        if target is None:
            raise ConnectionRefusedError(111, "no fake server behind this address")
        return socket.create_connection(target, timeout)

    def install(self, app):
        app.extensions[RESOLVER_KEY] = self.resolver
        app.extensions[CONNECTOR_KEY] = self.connector
        return app


@pytest.fixture
def loopback_seam():
    return LoopbackSeam()


@pytest.fixture
def fake_instance(loopback_seam):
    """A fake instance at https://a.instance.test, reached through the seam."""
    with FakeInstance() as fake:
        loopback_seam.add(DEFAULT_NAME, fake)
        yield fake


@pytest.fixture
def seam_client(loopback_seam):
    """A client that reaches the seam's fake instances, with short time limits."""
    return InstanceClient(loopback_seam.resolver, loopback_seam.connector,
                          connect_timeout=2, read_timeout=2, total_timeout=4)
