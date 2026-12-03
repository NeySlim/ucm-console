"""Serve the console over HTTPS like `python -m ucm_console serve`, with the loopback seam installed.

For the E2E runs only (scripts/ci/e2e.sh). From backend/:
    python -m tests.support.serve_with_seam --fake a.instance.test --instance b.instance.test=8443 \
        --manifest /tmp/run/instances.json
`--fake NAME[:case[:generation[:version]]]` starts a fake instance in this process, each with an instance_id
of its own; `--instance NAME=PORT` maps a name to a server already listening on 127.0.0.1:PORT. The manifest
lists, per name, the port, the API key, the certificate fingerprint and the SHA-256 of the public key, which
the E2E needs to enrol the instance. `--control DIR` lets the E2E change a fake while the console runs: it
writes `<n>.req` (one command, see `apply`) and reads `<n>.done` (`ok …` or `refused: …`).
"""
import argparse
import json
import sys
import threading
import time
import uuid
from pathlib import Path

from ucm_console import create_app, db, migrate, tls_bootstrap
from ucm_console.config import load_config

from .fake_instance import FakeInstance, make_certificate
from .loopback import LoopbackSeam


def app_with_seam(cfg, seam):
    return seam.install(create_app(cfg))


def _fake(spec):
    name, *rest = spec.split(":")
    options = dict(zip(("case", "generation", "version"), rest))
    fake = FakeInstance((name,), **options)
    # two fakes are two instances: the console refuses a second one reporting the same instance_id
    fake.behaviour = {"set": {"instance_id": uuid.uuid4().hex}}
    return name, fake.start()


def _authenticated(fake):
    return sum(1 for _m, _p, headers in fake.requests() if "authorization" in headers or "x-api-key" in headers)


def apply(fakes, line):
    """One command of the control channel, its answer:
    `new-cert NAME` (a new key and certificate: `ok <fingerprint> <public key sha256>`), `scopes NAME a,b`
    (what the key holds), `identity NAME ID` (the instance_id it reports), `auth-count NAME` (requests that
    carried the key so far: `ok <n>`)."""
    words = line.split()
    if len(words) < 2 or words[1] not in fakes:
        return "refused: unknown command or instance"
    command, fake, args = words[0], fakes[words[1]], words[2:]
    if command == "new-cert" and not args:
        fake.set_certificate(make_certificate(fake.names))
        return f"ok {fake.certificate.sha256} {fake.certificate.spki_sha256}"
    if command == "scopes" and len(args) == 1:
        fake.permissions = tuple(s for s in args[0].split(",") if s)
        return "ok"
    if command == "identity" and len(args) == 1:
        fake.behaviour.setdefault("set", {})["instance_id"] = args[0]
        return "ok"
    if command == "auth-count" and not args:
        return f"ok {_authenticated(fake)}"
    return "refused: unknown command or arguments"


def _serve_control(directory, fakes, handler=None):
    """Each `<n>.req` is read once, removed, and answered in `<n>.done` (written aside, then renamed)."""
    handler = handler or apply
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        for req in sorted(directory.glob("*.req")):
            try:
                line = req.read_text(encoding="utf-8").strip()
                req.unlink()
            except OSError:
                continue
            try:
                answer = handler(fakes, line)
            except Exception as exc:   # an answer, never a dead channel
                answer = f"failed: {type(exc).__name__}"
            part = req.with_suffix(".part")
            part.write_text(answer + "\n", encoding="utf-8")
            part.rename(req.with_suffix(".done"))
        time.sleep(0.1)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="serve_with_seam")
    parser.add_argument("--fake", action="append", default=[], help="NAME[:case[:generation[:version]]]")
    parser.add_argument("--instance", action="append", default=[], help="NAME=PORT")
    parser.add_argument("--manifest", help="where to write the started fake instances, as JSON")
    parser.add_argument("--control", help="directory of the control channel of the fake instances")
    args = parser.parse_args(argv)

    seam, manifest, fakes = LoopbackSeam(), {}, {}
    for spec in args.fake:
        name, fake = _fake(spec)
        seam.add(name, fake)
        fakes[name] = fake
        manifest[name] = {"port": fake.port, "api_key": fake.api_key, "spki_sha256": fake.certificate.spki_sha256,
                          "sha256": fake.certificate.sha256, "url": f"https://{name}"}
    if args.control:
        threading.Thread(target=_serve_control, args=(Path(args.control), fakes), daemon=True).start()
    for spec in args.instance:
        name, _, port = spec.partition("=")
        seam.add(name, int(port))
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

    serve(seam)
    return 0


def serve(seam, collector=False):
    """The console over HTTPS on the configured bind, reaching the seam's fake instances; returns at exit.
    `collector`: poll the instances in a thread of each worker, as `serve` does (the E2E fleet needs it)."""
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
                # a TLS handshake holds a thread until the client speaks: the browser's idle preconnections
                # of parallel tests would take every one of four
                "bind": cfg.bind, "workers": cfg.workers, "worker_class": "gthread", "threads": 16,
                "certfile": str(cert), "keyfile": str(key), "accesslog": "-", "errorlog": "-",
            }.items():
                self.cfg.set(name, value)

        def load(self):
            app = app_with_seam(cfg, seam)
            if collector:
                from ucm_console.collector import scheduler
                scheduler.start_thread(app)
            return app

    # the fake instances run as threads of this (master) process, which the workers reach by the seam
    Server().run()




if __name__ == "__main__":
    sys.exit(main())
