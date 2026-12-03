"""Which resolved addresses the console may connect to.

Judged on the address the resolver returned, never on the name. Private networks pass: the instances
live there. The IPv4 readings of IPv6 encodings are copied from UCM, backend/utils/ssrf_protection.py
at commit 5d02bc575 (`_ipv4_forms`, `_nat64_readings`, `_rfc6052_ipv4`).
"""
import ipaddress
import socket

from .errors import FORBIDDEN_ADDRESS, InstanceError

CLOUD_METADATA = frozenset(ipaddress.ip_address(a) for a in (
    "169.254.169.254",   # AWS, Azure, DigitalOcean, GCP
    "169.254.170.2",     # AWS ECS task credentials
    "100.100.100.200",   # Alibaba Cloud
    "192.0.0.192",       # Oracle Cloud
    "169.254.42.42",     # Scaleway
    "fd00:ec2::254",     # AWS IPv6
    "fd00:ec2::23",      # AWS EKS Pod Identity Agent, IPv6 (IPv4 169.254.170.23 is link-local)
    "fd20:ce::254",      # GCP IPv6 (IPv6-only instances)
    "fd00:42::42",       # Scaleway IPv6
))

_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_USE = ipaddress.ip_network("64:ff9b:1::/48")
_LOCAL_USE_CANDIDATES = (48, 56, 64, 96)
_RFC6052_LAYOUT = {
    32: ((32, 63), None),
    40: ((40, 63), (72, 79)),
    48: ((48, 63), (72, 87)),
    56: ((56, 63), (72, 95)),
    64: ((72, 103), None),
    96: ((96, 127), None),
}
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")
_ISATAP_IDENTIFIERS = (0x00005EFE, 0x02005EFE)
# never assigned to a host: if it binds, this host binds any address and the probe tells nothing
_BIND_SENTINEL = {4: "203.0.113.254", 6: "2001:db8::fe"}
# the addresses of the interfaces, read when the probe tells nothing (ip_nonlocal_bind)
_FIB_TRIE = "/proc/net/fib_trie"
_IF_INET6 = "/proc/net/if_inet6"


def _bits(value, first, last):
    return (value >> (127 - last)) & ((1 << (last - first + 1)) - 1)


def _rfc6052_ipv4(value, prefix_length):
    layout = _RFC6052_LAYOUT.get(prefix_length)
    if layout is None:
        return None
    high, low = layout
    carried = _bits(value, *high)
    if low is not None:
        carried = (carried << (low[1] - low[0] + 1)) | _bits(value, *low)
    return ipaddress.ip_address(carried)


def _nat64_readings(ip):
    if ip.version != 6:
        return (), ()
    if ip in _NAT64_WELL_KNOWN:
        carried = _rfc6052_ipv4(int(ip), 96)
        return ((carried,) if carried is not None else ()), ()
    if ip in _NAT64_LOCAL_USE:
        return (), tuple(r for r in (_rfc6052_ipv4(int(ip), n) for n in _LOCAL_USE_CANDIDATES) if r is not None)
    return (), ()


def _ipv4_forms(ip):
    """Every IPv4 address an IPv6 encoding certainly carries: mapped, compatible, 6to4, Teredo, NAT64, ISATAP."""
    if ip.version != 6:
        return ()
    certain, _ = _nat64_readings(ip)
    found = list(certain)
    for candidate in (ip.ipv4_mapped, ip.sixtofour):
        if candidate is not None:
            found.append(candidate)
    if ip.teredo is not None:
        found.extend(ip.teredo)
    if _bits(int(ip), 64, 95) in _ISATAP_IDENTIFIERS:
        found.append(ipaddress.ip_address(int(ip) & 0xFFFFFFFF))
    if ip in _IPV4_COMPATIBLE:
        found.append(ipaddress.ip_address(int(ip) & 0xFFFFFFFF))
    return tuple(found)


def _bindable(address):
    family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
    try:
        sock = socket.socket(family, socket.SOCK_STREAM)
    except OSError:
        return False
    try:
        sock.bind((str(address), 0))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _read(path):
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def interface_networks():
    """Every address this host serves as its own: the LOCAL entries of the IPv4 routing trie (with
    their prefix, a wider local route covering its range) and the IPv6 addresses of the interfaces
    (Linux); on another system, those of the host name. Single addresses come back as /32 or /128."""
    found, last, default_table = set(), None, False
    for line in _read(_FIB_TRIE).splitlines():
        text = line.strip()
        if line[:1] not in ("", " "):
            # Only the default tables: a policy table ("Id 100:", TPROXY) may hold local 0.0.0.0/0
            default_table, last = line.rstrip() in ("Main:", "Local:"), None
        elif text.startswith("|-- "):
            last = text[4:].strip()
        elif default_table and text.endswith("host LOCAL") and last and text.startswith("/"):
            found.add(f"{last}{text.split()[0]}")
    for line in _read(_IF_INET6).splitlines():
        fields = line.split()
        if fields and len(fields[0]) == 32:
            found.add(":".join(fields[0][i:i + 4] for i in range(0, 32, 4)))
    if not found:
        try:
            found = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None)}
        except OSError:
            pass
    networks = set()
    for value in found:
        try:
            networks.add(ipaddress.ip_network(value.split("%", 1)[0], strict=False))
        except ValueError:
            continue
    return networks


def is_own_address(address):
    """Whether `address` is assigned to this host: only a local address can be bound, unless this host
    binds any address, when the list of its interfaces decides."""
    if _bindable(ipaddress.ip_address(_BIND_SENTINEL[address.version])):
        return any(address in network for network in interface_networks())
    return _bindable(address)


def refusal(address, is_own=is_own_address):
    """Why the console refuses to connect to `address` (an ipaddress object), or None."""
    forms = (address, *_ipv4_forms(address))
    for ip in forms:
        if ip in CLOUD_METADATA:
            return "a cloud metadata address"
        if ip.is_unspecified:
            return "an unspecified address"
        if ip.is_loopback:
            return "a loopback address"
        if ip.is_link_local:
            return "a link-local address"
        if ip.is_multicast:
            return "a multicast address"
    _, speculative = _nat64_readings(address)
    if any(ip in CLOUD_METADATA for ip in speculative):
        return "a cloud metadata address"
    if is_own is not None and any(is_own(ip) for ip in forms):
        return "the console's own address"
    return None


def parse(value):
    text = str(value)
    # a zone index (fe80::1%eth0) names the interface, not the address
    return ipaddress.ip_address(text.split("%", 1)[0])


def check(addresses, is_own=is_own_address):
    """The addresses, in order, if every one passes; else InstanceError(forbiddenAddress)."""
    if not addresses:
        raise InstanceError(FORBIDDEN_ADDRESS, "the name resolved to no address")
    for value in addresses:
        try:
            ip = parse(value)
        except ValueError:
            raise InstanceError(FORBIDDEN_ADDRESS, "the resolver returned something that is not an address") from None
        reason = refusal(ip, is_own)
        if reason:
            raise InstanceError(FORBIDDEN_ADDRESS, f"{ip} is {reason}", address=str(ip))
    return list(addresses)
