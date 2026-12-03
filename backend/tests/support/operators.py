"""Act as an operator of a given role without a session (sessions come with the authentication lot)."""
from dataclasses import dataclass

from flask import request

from ucm_console import policy

ENVIRON_KEY = "ucm_console.test_operator"


@dataclass(frozen=True)
class FakeOperator:
    id: int
    role: str
    scope: object = None
    name: str = "test operator"


def _environ_loader():
    # WSGI environ keys without the HTTP_ prefix cannot come from a request header
    return request.environ.get(ENVIRON_KEY)


def as_operator(client, role, scope=None, operator_id=1):
    """Make every request of this test client run as an operator of `role`."""
    policy.set_operator_loader(client.application, _environ_loader)
    client.environ_base[ENVIRON_KEY] = FakeOperator(id=operator_id, role=role, scope=scope)
    return client


def anonymous(client):
    policy.set_operator_loader(client.application, _environ_loader)
    client.environ_base.pop(ENVIRON_KEY, None)
    return client
