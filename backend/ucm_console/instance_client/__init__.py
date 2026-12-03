"""The client that reaches instances; routes of the package declare their policy (ucm_console.policy)."""
import ipaddress

from flask import Blueprint, current_app

from . import guard
from .client import KeyInfo, KeyList, KeyReading, InstanceClient, Reply, Target  # noqa: F401
from .errors import CODES, InstanceError  # noqa: F401
from .tls import PINNED, PROVIDED_CA, SYSTEM, PeerCertificate, Trust  # noqa: F401

bp = Blueprint("instance_client", __name__, url_prefix="/api/v1")

# Read by client_for; only the test seam (tests/support/loopback.py) ever sets them.
RESOLVER_KEY = "ucm_console.instance_client.resolver"
CONNECTOR_KEY = "ucm_console.instance_client.connector"


def _bound_address(bind):
    host = bind.rsplit(":", 1)[0].strip("[]") if ":" in bind else bind
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    return None if address.is_unspecified else address


def client_for(app=None, **options):
    """The client of the application: the system resolver and connector unless the seam replaced them."""
    app = app or current_app
    bound = _bound_address(app.extensions["ucm_console.config"].bind)

    def is_own(address):
        return address == bound or guard.is_own_address(address)

    return InstanceClient(app.extensions.get(RESOLVER_KEY), app.extensions.get(CONNECTOR_KEY), is_own, **options)
