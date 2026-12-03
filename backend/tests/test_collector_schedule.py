"""The cadence on an injected clock: jitter, backoff, at most eight polls at once, a slow instance alone held."""
import random
import threading
from types import SimpleNamespace

from sqlalchemy import text

from ucm_console import db
from ucm_console.collector.scheduler import BACKOFF_CAP, Collector

PERIOD = 60


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def _instances(app, count):
    with db.engine_of(app).begin() as conn:
        for i in range(1, count + 1):
            conn.execute(text("INSERT INTO instances (id, name, url, api_key_sealed) VALUES (:i, :n, :u, 'sealed')"),
                         {"i": i, "n": f"i{i}", "u": f"https://i{i}.example.test"})
    return list(range(1, count + 1))


class Poller:
    """Records each poll; `hold` names instances whose poll waits until released."""

    def __init__(self, hold=(), failing=False):
        self.calls = []
        self.hold = set(hold)
        self.release = threading.Event()
        self.failing = failing
        self.failures = {}
        self.active = 0
        self.most = 0
        self.all_held = threading.Event()
        self._lock = threading.Lock()

    def __call__(self, ident, clock, next_due):
        with self._lock:
            self.calls.append((ident, clock()))
            self.active += 1
            self.most = max(self.most, self.active)
            if self.active >= 8:
                self.all_held.set()
        try:
            if ident in self.hold:
                assert self.release.wait(10)
            failures = self.failures.get(ident, 0) + 1 if self.failing else 0
            self.failures[ident] = failures
            return SimpleNamespace(failures=failures, next_due=next_due(failures))
        finally:
            with self._lock:
                self.active -= 1


def _collector(app, poller, clock, **options):
    return Collector(app, clock=clock, poller=poller, period=PERIOD, rng=random.Random(3), **options)


def test_jitter_spreads_instances(app):
    ids = _instances(app, 40)
    clock, poller = Clock(), Poller()
    collector = _collector(app, poller, clock)
    try:
        collector.step()
        first = sorted(collector.due[i] - clock.t for i in ids)
        assert all(0 <= d < PERIOD for d in first)
        assert first[-1] - first[0] > PERIOD / 2 and len(set(first)) == len(first)
        # each instance polled once in its period, then about one period later, never in lockstep
        clock.t += PERIOD
        for _ in range(6):
            collector.step()
            assert collector.drain(10)
        assert sorted(i for i, _ in poller.calls) == ids
        nexts = [collector.due[i] - clock.t for i in ids]
        assert all(PERIOD * 0.9 <= d <= PERIOD * 1.1 for d in nexts) and len(set(nexts)) > 30
    finally:
        collector.close()


def test_backoff_grows_then_caps(app):
    _instances(app, 1)
    clock, poller = Clock(), Poller(failing=True)
    collector = _collector(app, poller, clock)
    intervals = []
    try:
        collector.step()
        for _ in range(7):
            clock.t = collector.due[1]
            collector.step()
            assert collector.drain(10)
            intervals.append(collector.due[1] - clock.t)
    finally:
        collector.close()
    expected = [120, 240, 480, 900, 900, 900, 900]
    assert all(e * 0.9 <= got <= e * 1.1 for got, e in zip(intervals, expected)), intervals
    assert intervals[0] < intervals[1] < intervals[2] < intervals[3]
    assert max(intervals) <= BACKOFF_CAP * 1.1


def test_parallel_limit(app):
    ids = _instances(app, 20)
    clock, poller = Clock(), Poller(hold=range(1, 21))
    collector = _collector(app, poller, clock)
    try:
        collector.step()
        clock.t += PERIOD
        collector.step()
        assert poller.all_held.wait(10)
        assert len(collector.inflight) == 8
        collector.step()
        assert len(collector.inflight) == 8 and len(poller.calls) == 8
        poller.release.set()
        for _ in range(5):
            assert collector.drain(10)
            collector.step()
        assert collector.drain(10)
        assert sorted(i for i, _ in poller.calls) == ids
        assert poller.most == 8
    finally:
        poller.release.set()
        collector.close()


def test_slow_instance_does_not_delay_others(app):
    ids = _instances(app, 5)
    clock, poller = Clock(), Poller(hold={1})
    collector = _collector(app, poller, clock)
    try:
        collector.step()
        for _ in range(3):
            clock.t += PERIOD * 1.2
            collector.step()
            # the fast ones finish; the slow one stays in flight, alone
            for ident, future in list(collector.inflight.items()):
                if ident != 1:
                    future.result(10)
            assert set(collector.inflight) == {1}
        polled = [i for i, _ in poller.calls]
        assert polled.count(1) == 1
        assert all(polled.count(i) == 3 for i in ids[1:])
        poller.release.set()
        assert collector.drain(10)
        clock.t += PERIOD * 1.2
        collector.step()
        assert collector.drain(10)
        assert [i for i, _ in poller.calls].count(1) == 2
    finally:
        poller.release.set()
        collector.close()
