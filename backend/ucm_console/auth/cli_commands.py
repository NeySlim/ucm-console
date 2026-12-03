"""`python -m ucm_console create-admin`: the first console_admin, or a new one when none can sign in."""
import sys

from flask import g

from ..cli import command


def _configure(parser):
    parser.add_argument("--username", required=True)
    parser.add_argument("--display-name")
    parser.add_argument("--email", default="")


@command("create-admin", "create a console_admin who signs in with a temporary password", _configure)
def create_admin(args):
    from .. import audit_sink, db, migrate
    from ..cli import _app
    from ..config import load_config
    from . import store

    app = _app(load_config())
    engine = db.engine_of(app)
    try:
        migrate.upgrade(engine)
        temporary = store.temporary_password()
        with app.app_context():
            g.actor = "cli"
            try:
                with store.transaction(engine) as conn:
                    new_id = store.create(conn, args.username, args.display_name, args.email,
                                          "console_admin", temporary)
                    username = store.by_id(conn, new_id)["username"]
                    audit_sink.record("operator_created", "ok", conn=conn,
                                      details={"operator_id": new_id, "username": username, "role": "console_admin"})
            except store.OperatorError as exc:
                audit_sink.record("operator_created", "refused", details={"reason": exc.code})
                print(f"error: {exc.message}", file=sys.stderr)
                return 2
        # stdout only, never a log line: the temporary password is shown here once
        print(f"created console_admin {username}; temporary password (shown once): {temporary}")
        print("At the first sign-in the password must be changed and a second factor set up.")
        return 0
    finally:
        engine.dispose()
