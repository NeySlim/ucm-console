"""Tests against real UCM instances, started by scripts/ci/bench.sh; every assertion is about an answer of UCM.

Outside the bench each test is skipped with the reason. On the bench (BENCH_REQUIRED=1) a skipped test is a
failure: an instance missing from the plan or a key the seed did not make never passes as green.
"""
import json
import os
import time

import pytest

from tests.bench.ctl import Channel
from tests.support.collector import make_collector, poll as poll_once
from tests.support.inventory import sign_in_admin
from ucm_console.auth.guard import IDLE_MINUTES
from ucm_console.instance_client import PINNED, InstanceClient, Target, Trust

NOT_RUNNING = "the bench of real UCM instances is not running (scripts/ci/bench.sh sets BENCH_INSTANCES)"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.skipped and os.environ.get("BENCH_REQUIRED") == "1":
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        report.outcome = "failed"
        report.longrepr = f"skipped on the bench (BENCH_REQUIRED=1), which counts as a failure: {reason}"


class Bench:
    """The run's instances (BENCH_INSTANCES) and the keys the seed made (BENCH_SEED)."""

    def __init__(self):
        self.instances = json.loads(os.environ["BENCH_INSTANCES"])
        path = os.environ.get("BENCH_SEED")
        self.seed = {}
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.seed = json.load(f)
        self.client = InstanceClient()

    def instance(self, name):
        if name not in self.instances:
            pytest.skip(f"the bench plan has no instance {name!r}")
        return self.instances[name]

    def url(self, name):
        return self.instance(name)["url"]

    def generation(self, name):
        return self.instance(name)["generation"]

    def _key(self, name, role):
        self.instance(name)
        made = self.seed.get(name, {}).get("keys", {}).get(role)
        if not made:
            pytest.skip(f"the seed made no {role} key on {name!r}")
        return made

    def key(self, name, role):
        return self._key(name, role)["key"]

    def key_id(self, name, role):
        return self._key(name, role)["id"]

    def target(self, name, role, url=None):
        """A Target pinned on the public key the instance presents now."""
        url = url or self.url(name)
        return Target(url, Trust(PINNED, pin=self.client.probe(url).spki_sha256), self.key(name, role))

    def published_version(self, name):
        image = self.instance(name)["image"]
        return None if image == "dev" else image


@pytest.fixture(scope="session")
def bench():
    if not os.environ.get("BENCH_INSTANCES"):
        pytest.skip(NOT_RUNNING)
    return Bench()


@pytest.fixture
def channel(bench):
    path = os.environ.get("BENCH_CHANNEL")
    if not path or not os.path.isdir(path):
        pytest.skip("the bench gives no command channel (BENCH_CHANNEL)")
    return Channel(path)


@pytest.fixture
def sent(monkeypatch):
    """(method, path) of every request the instance client prepares, in order: what carries the key."""
    seen = []
    original = InstanceClient._exchange

    def spy(self, target, method, path, want_data):
        seen.append((method, path))
        return original(self, target, method, path, want_data)

    monkeypatch.setattr(InstanceClient, "_exchange", spy)
    return seen


class Console:
    """The console of the test, its real routes, signed in as a console_admin; polls by the collector's own poll."""

    def __init__(self, app, env, admin):
        self.app, self.env, self.admin = app, env, admin
        self._collector = None

    def code(self):
        return {"X-Fresh-Code": self.env.fresh(self.admin.secret)}

    def probe(self, url):
        resp = self.admin.browser.post("/api/v1/instances/probe", json={"url": url})
        assert resp.status_code == 200, resp.get_json()
        return resp.get_json()["data"]["certificate"]

    def add(self, name, url, api_key, trust=None):
        body = {"name": name, "url": url, "api_key": api_key, "fingerprint": self.probe(url)["fingerprint"]}
        if trust is not None:
            body["trust"] = trust
        return self.admin.browser.post("/api/v1/instances", json=body, headers=self.code())

    def added(self, name, url, api_key):
        resp = self.add(name, url, api_key)
        assert resp.status_code == 201, resp.get_json()
        return resp.get_json()["data"]

    def remove(self, ident, name):
        return self.admin.browser.delete(f"/api/v1/instances/{ident}", json={"name": name}, headers=self.code())

    def instances(self):
        return self.admin.browser.get("/api/v1/instances").get_json()["data"]

    def state(self, ident):
        resp = self.admin.browser.get(f"/api/v1/instances/{ident}/state")
        assert resp.status_code == 200, resp.get_json()
        return resp.get_json()["data"]

    def history(self, ident):
        return self.admin.browser.get(f"/api/v1/instances/{ident}/history").get_json()["data"]["transitions"]

    def poll(self, ident):
        """One poll by the collector's poll function, the code `python -m ucm_console collector` runs."""
        if self._collector is None:
            self._collector = make_collector(self.app, self.env.clock)
        self.env.clock.advance(60)
        return poll_once(self._collector, ident)

    def close(self):
        if self._collector is not None:
            self._collector.close()


@pytest.fixture
def console(auth, app, bench):
    # the console's clock reads real time: what the instances answer is dated by theirs
    auth.clock.t = int(time.time()) // 30 * 30
    auth.set(IDLE_MINUTES, 1440)
    c = Console(app, auth, sign_in_admin(auth))
    yield c
    c.close()

