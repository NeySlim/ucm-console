"""Serve the console over HTTPS like `python -m ucm_console serve`, with the loopback seam installed.

For the E2E runs only (scripts/ci/e2e.sh). From backend/:
    python -m tests.support.serve_with_seam --fake a.instance.test --instance b.instance.test=8443 \
        --manifest /tmp/run/instances.json
`--fake NAME[:case[:generation[:version]]]` starts a fake instance in this process; `--instance NAME=PORT`
maps a name to a server already listening on 127.0.0.1:PORT. The manifest lists, per name, the port, the
API key and the SHA-256 of the public key, which the E2E needs to enrol the instance.
"""
import argparse
import json
import sys

from ucm_console import create_app, db, migrate, tls_bootstrap
from ucm_console.config import load_config

from .fake_instance import FakeInstance
from .loopback import LoopbackSeam


def app_with_seam(cfg, seam):
    return seam.install(create_app(cfg))


def _fake(spec):
    name, *rest = spec.split(":")
    options = dict(zip(("case", "generation", "version"), rest))
    return name, FakeInstance((name,), **options).start()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="serve_with_seam")
    parser.add_argument("--fake", action="append", default=[], help="NAME[:case[:generation[:version]]]")
    parser.add_argument("--instance", action="append", default=[], help="NAME=PORT")
    parser.add_argument("--manifest", help="where to write the started fake instances, as JSON")
    args = parser.parse_args(argv)

    seam, manifest = LoopbackSeam(), {}
    for spec in args.fake:
        name, fake = _fake(spec)
        seam.add(name, fake)
        manifest[name] = {"port": fake.port, "api_key": fake.api_key, "spki_sha256": fake.certificate.spki_sha256,
                          "url": f"https://{name}"}
    for spec in args.instance:
        name, _, port = spec.partition("=")
        seam.add(name, int(port))
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

    cfg = load_config()
    app = create_app(cfg)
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
            }.items():
                self.cfg.set(name, value)

        def load(self):
            return app_with_seam(cfg, seam)

    # the fake instances run as threads of this (master) process, which the workers reach by the seam
    Server().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
