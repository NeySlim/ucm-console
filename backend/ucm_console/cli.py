"""Commands of `python -m ucm_console`; a lot adds its own with @command in its package."""
import argparse
import contextlib
import fcntl
import importlib
import logging
import os
import sys
from dataclasses import dataclass

from flask import g
from sqlalchemy.exc import SQLAlchemyError

from .config import ConfigError, load_config

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Command:
    name: str
    help: str
    run: object
    configure: object = None


COMMANDS = {}


def command(name, help, configure=None):
    """Register `run(args) -> exit code`; `configure(parser)` adds its arguments."""
    def register(run):
        if name in COMMANDS:
            raise ValueError(f"command {name!r} is already registered")
        COMMANDS[name] = Command(name, help, run, configure)
        return run
    return register


LOCK_FILE_NAME = "console.lock"


class DataDirBusy(RuntimeError):
    pass


@contextlib.contextmanager
def data_dir_lock(data_dir, exclusive):
    """`serve` holds the data directory shared for its whole life, `rotate-key` holds it alone."""
    # any OSError (a lock file another user created, a read-only directory) is a plain error, not a traceback
    try:
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(data_dir / LOCK_FILE_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        raise DataDirBusy(f"cannot open {data_dir / LOCK_FILE_NAME}: {exc.strerror or exc}") from None
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DataDirBusy(
                "the console or another rotate-key holds this data directory: stop it first" if exclusive
                else "a key rotation is under way on this data directory"
            ) from None
        except OSError as exc:
            raise DataDirBusy(f"cannot lock {data_dir / LOCK_FILE_NAME}: {exc.strerror or exc}") from None
        yield
    finally:
        os.close(fd)


def _app(cfg):
    from . import create_app

    return create_app(cfg)


@command("migrate", "apply the database migrations")
def _migrate(args):
    from . import db, migrate

    app = _app(load_config())
    try:
        applied = migrate.upgrade(db.engine_of(app))
    finally:
        db.engine_of(app).dispose()
    print("applied: " + (", ".join(f"{v:03d}" for v in applied) if applied else "nothing, the base is up to date"))
    return 0


def _rotate_configure(parser):
    parser.add_argument(
        "--new-key-file",
        help="where to write the new key when the current one comes from CONSOLE_KEY_ENCRYPTION_KEY",
    )


@command("rotate-key", "reseal every stored secret under a new encryption key", _rotate_configure)
def _rotate_key(args):
    cfg = load_config()
    with data_dir_lock(cfg.data_dir, exclusive=True):
        return _rotate_locked(args, cfg)


def _rotate_locked(args, cfg):
    from pathlib import Path

    from . import audit_sink, crypto, db

    app = _app(cfg)
    engine = db.engine_of(app)
    try:
        if not cfg.key:
            print("error: no encryption key is configured, there is nothing to rotate from", file=sys.stderr)
            return 2
        if cfg.key_source == "file":
            target = cfg.data_dir / crypto.PENDING_KEY_FILE_NAME
        elif args.new_key_file:
            target = Path(args.new_key_file)
        else:
            print("error: the key comes from CONSOLE_KEY_ENCRYPTION_KEY: give --new-key-file", file=sys.stderr)
            return 2
        if target.exists():
            print(f"error: {target} already exists; remove it if no rotation is under way", file=sys.stderr)
            return 2
        new_key = crypto.generate_key()
        # the new key is on disk before the base changes, the old one is replaced after the commit
        crypto.write_key_file(target, new_key)
        try:
            # the entry commits with the reseal, or neither does
            with app.app_context():
                g.actor = "cli"
                count = crypto.rotate(engine, cfg.key, new_key, on_write=lambda conn, n: audit_sink.record(
                    "key_rotated", "ok", details={"values": n, "source": cfg.key_source}, conn=conn))
        except Exception as exc:
            target.unlink(missing_ok=True)
            print(f"error: rotation failed, nothing changed ({type(exc).__name__})", file=sys.stderr)
            return 1
        if cfg.key_source == "file":
            os.replace(target, cfg.key_file)
            dir_fd = os.open(cfg.data_dir, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
            print(f"rotated: {count} sealed values, master.key replaced")
        else:
            print(f"rotated: {count} sealed values; the new key is in {target}: "
                  "set CONSOLE_KEY_ENCRYPTION_KEY to it before the next start")
        return 0
    finally:
        engine.dispose()


@command("reset-access-list", "forget the network access list stored in the database (back to CONSOLE_ALLOWED_NETWORKS)")
def _reset_access_list(args):
    from . import audit_sink, db, migrate, settings

    app = _app(load_config())
    engine = db.engine_of(app)
    try:
        migrate.upgrade(engine)
        # the rescue when the stored list shuts every administrator out; the entry commits with the change
        with app.app_context():
            g.actor = "cli"
            _, after = settings.reset(settings.ALLOWED_NETWORKS, on_write=lambda conn, before, after: (
                audit_sink.record("settings_changed", "ok", details={"before": before, "after": after}, conn=conn)))
        networks = after[settings.ALLOWED_NETWORKS]
        print("access list reset: " + (", ".join(networks) if networks else "every address may reach the console"))
        return 0
    finally:
        engine.dispose()


@command("serve", "serve the console over HTTPS")
def _serve(args):
    cfg = load_config()
    # held until the server stops: rotate-key refuses while it is held
    with data_dir_lock(cfg.data_dir, exclusive=False):
        return _serve_locked(cfg)


def _serve_locked(cfg):
    from . import create_app, db, migrate, tls_bootstrap

    app = _app(cfg)
    try:
        migrate.upgrade(db.engine_of(app))
    finally:
        db.engine_of(app).dispose()
    cert, key = tls_bootstrap.ensure_certificate(cfg)
    from gunicorn.app.base import BaseApplication

    class Server(BaseApplication):
        def load_config(self):
            for name, value in {
                "bind": cfg.bind, "workers": cfg.workers, "worker_class": "gthread", "threads": 4,
                "certfile": str(cert), "keyfile": str(key), "accesslog": "-", "errorlog": "-",
                "worker_exit": _stop_collector,
            }.items():
                self.cfg.set(name, value)

        def load(self):
            app = create_app(cfg)
            if cfg.collector:
                # one thread per worker; the lease lets only one of them poll
                from .collector import scheduler
                scheduler.start_thread(app)
            return app

    Server().run()
    return 0


def _stop_collector(arbiter, worker):
    """A worker that exits stops its collector thread first: the lease is released, not left to expire."""
    from .collector import scheduler
    scheduler.stop_threads()


def main(argv=None):
    from . import SUBPACKAGES

    # a lot's package registers its commands when it is imported
    for name in SUBPACKAGES:
        importlib.import_module(f"{__package__}.{name}")
    parser = argparse.ArgumentParser(prog="python -m ucm_console")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in COMMANDS.values():
        p = sub.add_parser(cmd.name, help=cmd.help)
        if cmd.configure:
            cmd.configure(p)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from .crypto import StartupRefused
    from .tls_bootstrap import TlsError

    try:
        return COMMANDS[args.command].run(args) or 0
    except (ConfigError, DataDirBusy, StartupRefused, TlsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except SQLAlchemyError as exc:
        reason = getattr(exc, "orig", None) or exc
        print(f"error: database: {type(reason).__name__}: {str(reason).splitlines()[0] if str(reason) else ''}",
              file=sys.stderr)
        return 1
