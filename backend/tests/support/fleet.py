"""A fleet for the scope tests, written straight into the inventory's tables."""
import pytest
from sqlalchemy import text

from ucm_console import db, policy
from ucm_console.http import ok
from ucm_console.rbac import INSTANCE_ARG, instance_or_404, visible_instances

# id, name, address, labels
FLEET = (
    (1, "alpha-prod", "https://alpha.example.test", ("env:production",)),
    (2, "bravo-prod", "https://bravo.example.test", ("env:production", "client:acme")),
    (3, "charlie-lab", "https://charlie.example.test", ("env:lab",)),
    (4, "delta-staging", "https://delta.example.test", ("env:staging", "client:acme")),
    (5, "echo-bare", "https://echo.example.test", ()),
)


def create_fleet(app, fleet=FLEET):
    """The fleet in the inventory's own tables (migration 005), with these ids."""
    with db.engine_of(app).begin() as conn:
        for ident, name, url, labels in fleet:
            conn.execute(text("INSERT INTO instances (id, name, url) VALUES (:i, :n, :u)"),
                         {"i": ident, "n": name, "u": url})
            for label in labels:
                add_label(conn, ident, label)
        if conn.dialect.name == "postgresql":
            # explicit ids leave the identity behind: the next enrolled instance takes the following one
            conn.execute(text("SELECT setval(pg_get_serial_sequence('instances', 'id'), "
                              "(SELECT MAX(id) FROM instances))"))


def add_label(conn, ident, label):
    if conn.execute(text("SELECT 1 FROM labels WHERE name = :l"), {"l": label}).first() is None:
        conn.execute(text("INSERT INTO labels (name) VALUES (:l)"), {"l": label})
    conn.execute(text("INSERT INTO instance_labels (instance_id, label) VALUES (:i, :l)"), {"i": ident, "l": label})


def _list():
    from flask import g
    return ok([{"id": i} for i in visible_instances(g.operator)])


def _read(instance_id):
    from flask import g
    instance = instance_or_404(g.operator, instance_id)
    return ok({"id": instance.id, "name": instance.name})


def add_routes(app):
    """Two routes as the inventory will have them: a fleet list and one instance."""
    app.add_url_rule("/api/v1/test-fleet", "test_fleet_list",
                     policy.policy(action="test.fleet.list", role="fleet_viewer", scope="fleet")(_list))
    app.add_url_rule(f"/api/v1/test-fleet/<int:{INSTANCE_ARG}>", "test_fleet_read",
                     policy.policy(action="test.fleet.read", role="fleet_viewer", scope="instance")(_read))


@pytest.fixture
def fleet(app):
    create_fleet(app)
    add_routes(app)
    return app
