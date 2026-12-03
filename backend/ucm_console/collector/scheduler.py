"""The cadence: each instance on its own schedule, jittered, at most `workers` polls at once, backing off on failure.

Only the lease holder dispatches; a slow instance holds one slot and never the others. The clock of the cadence is
injectable (`clock`, epoch seconds); the lease keeps its own clock (lease.py).
"""
import atexit
import functools
import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from .. import db, settings
from . import lease as lease_mod
from . import poll as poll_mod
from .states import SUSPENDED

log = logging.getLogger(__name__)

PERIOD = "collector.period_seconds"
RETENTION = "collector.retention_days"
settings.define(PERIOD, "int", 60, (10, 3600))
settings.define(RETENTION, "int", 30, (1, 3650))

WORKERS = 8
JITTER = 0.1            # each interval is drawn within ±10 % of its length
BACKOFF_CAP = 900       # seconds: a failing instance is still polled every 15 minutes at least
PURGE_EVERY = 3600


def interval(period, failures, rng):
    """Seconds until the next poll: the period, doubled per consecutive failure up to the cap, jittered."""
    cap = max(period, BACKOFF_CAP)
    base = min(period * (2 ** min(failures, 20)), cap)
    return base * rng.uniform(1 - JITTER, 1 + JITTER)


class Collector:
    def __init__(self, app, *, clock=time.time, lease=None, poller=None, workers=WORKERS, period=None,
                 lease_ttl=lease_mod.DEFAULT_TTL, rng=None, retention_days=None):
        self.app = app
        self.clock = clock
        self.lease = lease or lease_mod.Lease(db.engine_of(app), ttl=lease_ttl)
        self.renew_every = self.lease.ttl_ms / 3000
        self.poller = poller or functools.partial(poll_mod.poll, app, self.lease)
        self.workers = workers
        self.rng = rng or random.Random()
        self._period = period
        self._retention = retention_days
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="collector")
        self._lock = threading.Lock()
        self.due = {}           # instance id -> time of the cadence clock
        self.inflight = {}      # instance id -> future
        self.requests = {}      # instance id -> token of the pending "poll now" its next poll serves
        self.holding = False
        self._lost = False
        self._renewed = None    # time.monotonic() of the last renewal
        self._purged = None
        self._kept_up = True

    # -- settings

    def period(self):
        if self._period is not None:
            return self._period
        with self.app.app_context():
            return settings.get(PERIOD)

    def retention_days(self):
        if self._retention is not None:
            return self._retention
        with self.app.app_context():
            return settings.get(RETENTION)

    # -- the lease

    def _hold(self):
        if self._lost:
            self._drop("the lease was lost during a write")
        if self.holding and self._renewed is not None and time.monotonic() - self._renewed < self.renew_every:
            return True
        try:
            held = self.lease.acquire(round_kept_up=self._kept_up)
        except Exception as exc:
            log.error("collector lease: %s", type(exc).__name__)
            held = False
        if held:
            if not self.holding:
                log.info("collector: lease taken, polling")
            self.holding, self._renewed, self._kept_up = True, time.monotonic(), True
        elif self.holding:
            self._drop("the lease is held by another process")
        return held

    def _drop(self, why):
        with self._lock:
            if self.holding:
                log.warning("collector: %s, waiting as a candidate", why)
            self.holding, self._lost, self._renewed = False, False, None
            self.due.clear()
            self.requests.clear()

    # -- one step

    def _instances(self):
        with db.engine_of(self.app).connect() as conn:
            return conn.execute(text(
                "SELECT i.id, i.revision, i.api_key_sealed IS NOT NULL AS has_key, s.state, s.revision AS state_revision, "
                "s.next_poll_at, s.last_poll_at, s.failures, r.token AS request "
                "FROM instances i LEFT JOIN instance_state s ON s.instance_id = i.id "
                "LEFT JOIN poll_requests r ON r.instance_id = i.id ORDER BY i.id")).mappings().all()

    def _schedule(self, rows, now, period):
        seen = set()
        for r in rows:
            ident = r["id"]
            if not r["has_key"] or (r["state"] in SUSPENDED and r["state_revision"] == r["revision"]):
                self.due.pop(ident, None)
                self.requests.pop(ident, None)
                continue
            seen.add(ident)
            if r["request"] is not None and ident not in self.inflight:
                self.requests[ident] = r["request"]
                self.due[ident] = min(self.due.get(ident, now), now)
            elif ident not in self.due and ident not in self.inflight:
                stored = r["next_poll_at"]
                # a new holder resumes the stored schedule; an instance never seen starts somewhere in the period
                self.due[ident] = stored if stored and stored > now else now + self.rng.uniform(0, period)
        for ident in list(self.due):
            if ident not in seen:
                del self.due[ident]
        for ident in list(self.requests):
            if ident not in seen:
                del self.requests[ident]

    def step(self):
        """One turn: hold the lease, follow the inventory, dispatch what is due to the free slots."""
        if not self._hold():
            return False
        now = self.clock()
        period = self.period()
        with self._lock:
            self._schedule(self._instances(), now, period)
            ready = sorted((t, i) for i, t in self.due.items() if t <= now and i not in self.inflight)
            for _, ident in ready:
                if self._lost or len(self.inflight) >= self.workers:
                    break
                del self.due[ident]
                future = self._pool.submit(self._run, ident, period, self.requests.pop(ident, None))
                self.inflight[ident] = future
            late = any(t < now - period and i not in self.inflight for i, t in self.due.items())
        self._kept_up = self._kept_up and not late
        self._purge(now)
        return True

    def _guarded(self, ident, call, *args):
        try:
            return call(*args)
        except lease_mod.LeaseLost:
            self._lost = True
        except Exception as exc:
            log.error("collector: poll of instance %s failed: %s", ident, type(exc).__name__)
        return None

    def _next_due(self, period, failures):
        return self.clock() + interval(period, failures, self.rng)

    def _run(self, ident, period, request=None):
        outcome, token = None, self.lease.token
        try:
            outcome = self._guarded(ident, self.poller, ident, self.clock, functools.partial(self._next_due, period))
            # served whatever the poll gave, or a request the instance cannot answer would be asked at every step
            if request is not None and not self._lost:
                self._guarded(ident, served, self.app, self.lease, token, ident, request)
        finally:
            with self._lock:
                self.inflight.pop(ident, None)
                if self.holding and not self._lost:
                    if outcome is not None and outcome.next_due is not None:
                        self.due[ident] = outcome.next_due
                    elif outcome is not None:
                        self.due[ident] = self._next_due(period, outcome.failures)
                    else:
                        self.due[ident] = self._next_due(period, 0)
        return outcome

    # -- retention

    def _purge(self, now):
        if self._purged is not None and now - self._purged < PURGE_EVERY:
            return
        self._purged = now
        for name, run in (("transitions", lambda: purge(self.app, self.lease, now, self.retention_days())),
                          ("alerts", lambda: alerts_purge(self.app, self.lease, now)),
                          ("aggregates", lambda: aggregates_purge(self.app, self.lease, now))):
            try:
                run()
            except lease_mod.LeaseLost:
                self._lost = True
            except Exception as exc:
                log.error("collector: %s purge failed: %s", name, type(exc).__name__)

    # -- running

    def drain(self, timeout=30):
        """Wait for the polls in flight (tests, and a clean stop)."""
        end = time.monotonic() + timeout
        while True:
            with self._lock:
                pending = list(self.inflight.values())
            if not pending:
                return True
            left = end - time.monotonic()
            if left <= 0:
                return False
            try:
                pending[0].result(timeout=left)
            except Exception:
                pass

    def run(self, stop, tick=1.0):
        while not stop.is_set():
            try:
                self.step()
            except Exception as exc:
                log.error("collector: step failed: %s", type(exc).__name__)
            stop.wait(tick)
        self.close()

    def close(self):
        self.drain(timeout=30)
        self._pool.shutdown(wait=False, cancel_futures=True)
        if self.holding:
            self.lease.release()
        self.holding = False


def alerts_purge(app, lease, now):
    """Closed alerts past their retention, under the lease; the count removed."""
    from ..alerts import lifecycle

    with db.engine_of(app).connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn)
        return lifecycle.purge(conn, now)


def aggregates_purge(app, lease, now):
    # imported here: the aggregates register on this package's hooks
    from ..aggregates.purge import purge as run

    return run(app, lease, now)


def served(app, lease, held, ident, request):
    """The "poll now" this poll served is done, under the lease token `held`; a later request stays."""
    with db.engine_of(app).connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn, held)
        conn.execute(text("UPDATE poll_requests SET token = NULL WHERE instance_id = :i AND token = :t"),
                     {"i": ident, "t": request})


def purge(app, lease, now, retention_days):
    """Transitions older than the retention go, under the lease like every other write; the count removed."""
    with db.engine_of(app).connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn)
        return conn.execute(text("DELETE FROM state_transitions WHERE at < :limit"),
                            {"limit": int(now - retention_days * 86400)}).rowcount


_STARTED = []


def start_thread(app, **options):
    """The collector as a daemon thread of this process (the web process by default); returns (thread, stop)."""
    stop = threading.Event()
    collector = Collector(app, **options)
    thread = threading.Thread(target=collector.run, args=(stop,), name="collector", daemon=True)
    if not _STARTED:
        atexit.register(stop_threads)
    _STARTED.append((thread, stop))
    thread.start()
    return thread, stop


def stop_threads(timeout=30):
    """Stop the collector threads of this process: polls in flight end and the lease is handed over at once."""
    while _STARTED:
        thread, stop = _STARTED.pop()
        stop.set()
        thread.join(timeout)
