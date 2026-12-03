"""One collector polls: a lease in the base, held by a token, on the database's clock on PostgreSQL.

A holder that lost its lease writes nothing, and its callbacks do not run."""
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.support.collector import make_collector, poll, state, state_requests, transitions
from tests.support.database import on_postgres
from ucm_console import db
from ucm_console.collector import hooks
from ucm_console.collector import lease as lease_mod
from ucm_console.collector.lease import Lease, LeaseLost
from ucm_console.config import ConfigError, load_config

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")

BACKEND = Path(__file__).resolve().parents[1]
PERIOD, RUN_FOR = 1.0, 8.0


def _until(check, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def _guarded(engine, lease):
    with engine.connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn)


def test_two_processes_one_poller(app, config, console_key, fake_instance, enrolled, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CONSOLE_")}
    env.update(CONSOLE_DATA_DIR=str(tmp_path / "data"), CONSOLE_DATABASE_URL=config.database_url,
               CONSOLE_KEY_ENCRYPTION_KEY=console_key.decode())
    command = [sys.executable, "-m", "tests.support.collector_process", "--instance",
               f"a.instance.test={fake_instance.port}", "--period", str(PERIOD), "--ttl", "3",
               "--run-for", str(RUN_FOR)]
    procs = [subprocess.Popen(command, cwd=BACKEND, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for _ in range(2)]
    try:
        for p in procs:
            assert p.stdout.readline().strip() == "READY", p.stderr.read()
        before = len(state_requests(fake_instance))
        for p in procs:
            p.stdin.write("go\n")
            p.stdin.flush()
        for p in procs:
            out, err = p.communicate(timeout=RUN_FOR + 30)
            assert p.returncode == 0 and "DONE" in out, err
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
    polled = len(state_requests(fake_instance)) - before
    # one poller: about one poll per period of the run; two would make it twice as many
    assert 3 <= polled <= RUN_FOR / PERIOD * 1.1 + 2, polled
    assert state(app, enrolled)["state"] == "up"


def test_expired_lease_is_taken_over(app):
    engine = db.engine_of(app)
    a, b = Lease(engine, ttl=1), Lease(engine, ttl=1)
    assert a.acquire() and not b.acquire()
    assert a.acquire(), "the holder renews"
    _guarded(engine, a)
    with pytest.raises(LeaseLost):
        _guarded(engine, b)
    assert _until(b.acquire), "an ended lease is taken over"
    assert not a.acquire()
    with pytest.raises(LeaseLost):
        _guarded(engine, a)
    _guarded(engine, b)
    b.release()
    assert a.acquire()


@pytest.mark.skipif(not on_postgres(), reason="PostgreSQL only")
def test_lease_on_postgresql(app):
    engine = db.engine_of(app)
    leases = [Lease(engine, ttl=30) for _ in range(6)]
    start, results = threading.Barrier(len(leases)), {}

    def race(lease):
        start.wait()
        results[lease.token] = lease.acquire()

    threads = [threading.Thread(target=race, args=(lease,)) for lease in leases]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    winners = [lease for lease in leases if results[lease.token]]
    assert len(winners) == 1
    holder = winners[0]
    assert holder.acquire() and not any(lease.acquire() for lease in leases if lease is not holder)
    holder.release()
    other = next(lease for lease in leases if lease is not holder)
    assert other.acquire()


@pytest.mark.skipif(not on_postgres(), reason="the database clock is PostgreSQL's")
def test_lease_follows_the_database_clock_on_postgresql(app, monkeypatch):
    engine = db.engine_of(app)
    real = time.time
    a, b = Lease(engine, ttl=2), Lease(engine, ttl=2)
    assert a.acquire()
    # this process's clock ten minutes ahead: the lease is not ended for the database
    monkeypatch.setattr(lease_mod.time, "time", lambda: real() + 600)
    assert not b.acquire()
    _guarded(engine, a)
    # ten minutes behind: once ended for the database, it is ended for everyone
    monkeypatch.setattr(lease_mod.time, "time", lambda: real() - 600)
    with engine.connect() as conn:
        ends = conn.execute(text("SELECT expires_at FROM collector_lease")).scalar_one()

    def ended():
        with engine.connect() as conn:
            return lease_mod.database_now_ms(conn) > ends + 100

    assert _until(ended, 10)
    with pytest.raises(LeaseLost):
        _guarded(engine, a)
    assert b.acquire()
    assert not a.acquire()


def test_holder_that_lost_the_lease_writes_nothing(admin, fake_instance, enrolled, app, auth):
    calls = []
    hook = hooks.after_poll(lambda instance, state, outcome: calls.append(state))
    holder = make_collector(app, auth.clock, lease_ttl=1)
    try:
        assert holder.step()
        fake_instance.respond(delay=2.5)
        holder.due[enrolled] = auth.clock()
        holder.step()
        assert enrolled in holder.inflight
        # the holder is stuck past its lease; another process takes over
        other = Lease(db.engine_of(app), ttl=30)
        assert _until(other.acquire)
        assert holder.drain(15)
        assert state(app, enrolled) is None and transitions(app, enrolled) == []
        assert calls == []
        # its pass stops and it waits as a candidate
        assert holder.step() is False and holder.holding is False
    finally:
        hooks.remove(hook)
        holder.close()


def test_takeover_between_read_and_write_is_refused(admin, fake_instance, enrolled, app, auth):
    calls = []
    hook = hooks.after_poll(lambda instance, state, outcome: calls.append(state))
    collector = make_collector(app, auth.clock)
    try:
        poll(collector, enrolled)
        assert state(app, enrolled)["state"] == "up" and calls == ["up"]
        asked = len(fake_instance.requests())
        fake_instance.respond(status=401, delay=1.5)
        outcome = {}

        def run():
            try:
                outcome["value"] = collector.poller(enrolled, collector.clock, None)
            except LeaseLost as exc:
                outcome["lost"] = exc

        worker = threading.Thread(target=run)
        worker.start()
        # the request is at the instance: another process takes the lease before the answer comes back
        assert _until(lambda: len([c for c in fake_instance.connections if c.request]) > asked)
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET holder = 'another-process'"))
        worker.join(15)
        assert "lost" in outcome
        assert state(app, enrolled)["state"] == "up"
        assert [t["to_state"] for t in transitions(app, enrolled)] == ["up"]
        assert calls == ["up"]
    finally:
        hooks.remove(hook)
        collector.close()


def test_collector_command_holds_then_releases_the_lease(app, config, console_key, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CONSOLE_")}
    env.update(CONSOLE_DATA_DIR=str(tmp_path / "data"), CONSOLE_DATABASE_URL=config.database_url,
               CONSOLE_KEY_ENCRYPTION_KEY=console_key.decode())
    proc = subprocess.Popen([sys.executable, "-m", "ucm_console", "collector"], cwd=BACKEND, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    engine = db.engine_of(app)

    def held():
        with engine.connect() as conn:
            row = lease_mod.status(conn)
        return row is not None and row["expires_at"] > row["now"]

    try:
        assert _until(held, 30)
        assert not Lease(engine).acquire()
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err
    finally:
        if proc.poll() is None:
            proc.kill()
    # a clean stop hands the lease over at once
    assert not held() and Lease(engine).acquire()


@pytest.mark.parametrize("raw,expected", [("", True), ("on", True), ("OFF", False), ("0", False), ("no", False)])
def test_collector_switch(raw, expected):
    assert load_config({"CONSOLE_COLLECTOR": raw, "CONSOLE_DATA_DIR": "/nonexistent"}).collector is expected


def test_collector_switch_refuses_anything_else():
    with pytest.raises(ConfigError):
        load_config({"CONSOLE_COLLECTOR": "sometimes", "CONSOLE_DATA_DIR": "/nonexistent"})


def test_new_token_at_each_take_not_at_renewal(app):
    engine = db.engine_of(app)
    a, b = Lease(engine, ttl=30), Lease(engine, ttl=30)
    assert a.acquire()
    first = a.token
    assert a.acquire() and a.token == first
    a.release()
    assert b.acquire()
    b.release()
    assert a.acquire() and a.token != first
    with pytest.raises(LeaseLost):
        _guarded_with(engine, a, first)


def _guarded_with(engine, lease, token):
    with engine.connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn, token)


def test_poll_started_before_the_loss_writes_nothing_after_a_retake(admin, fake_instance, enrolled, app, auth):
    calls = []
    hook = hooks.after_poll(lambda instance, state, outcome: calls.append(state))
    collector = make_collector(app, auth.clock)
    try:
        poll(collector, enrolled)
        asked = len(fake_instance.requests())
        fake_instance.respond(status=401, delay=1.5)
        outcome = {}

        def run():
            try:
                outcome["value"] = collector.poller(enrolled, collector.clock, None)
            except LeaseLost as exc:
                outcome["lost"] = exc

        worker = threading.Thread(target=run)
        worker.start()
        assert _until(lambda: len([c for c in fake_instance.connections if c.request]) > asked)
        # the lease ends, another process holds it a while, then this process takes it again
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET expires_at = 0"))
        other = Lease(db.engine_of(app), ttl=30)
        assert other.acquire()
        other.release()
        assert collector.lease.acquire()
        worker.join(15)
        assert "lost" in outcome
        assert state(app, enrolled)["state"] == "up" and calls == ["up"]
    finally:
        hooks.remove(hook)
        collector.close()


def test_serve_releases_the_lease_when_its_worker_exits(app, config, console_key, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("CONSOLE_")}
    env.update(CONSOLE_DATA_DIR=str(tmp_path / "data"), CONSOLE_DATABASE_URL=config.database_url,
               CONSOLE_KEY_ENCRYPTION_KEY=console_key.decode(), CONSOLE_BIND=f"127.0.0.1:{port}",
               CONSOLE_WORKERS="1")
    proc = subprocess.Popen([sys.executable, "-m", "ucm_console", "serve"], cwd=BACKEND, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    engine = db.engine_of(app)

    def held():
        with engine.connect() as conn:
            row = lease_mod.status(conn)
        return row is not None and row["expires_at"] > row["now"]

    try:
        assert _until(held, 60)
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=90)
        assert proc.returncode == 0, err
    finally:
        if proc.poll() is None:
            proc.kill()
    # the worker stopped its collector: the lease is free now, not at its end
    assert not held() and Lease(engine).acquire()


def _lease_held(engine):
    with engine.connect() as conn:
        row = lease_mod.status(conn)
    return row is not None and row["expires_at"] > row["now"]


def _thread_holding_the_lease(app, monkeypatch, registered):
    from ucm_console.collector import scheduler

    monkeypatch.setattr(scheduler, "_STARTED", [])
    monkeypatch.setattr(scheduler.atexit, "register", registered.append)
    thread, _ = scheduler.start_thread(app)
    assert _until(lambda: _lease_held(db.engine_of(app)), 30)
    return thread


def test_worker_exit_alone_stops_the_collector(app, monkeypatch):
    from ucm_console import cli

    thread = _thread_holding_the_lease(app, monkeypatch, [])
    cli._stop_collector(None, None)
    assert not thread.is_alive()
    assert not _lease_held(db.engine_of(app)) and Lease(db.engine_of(app)).acquire()


def test_atexit_alone_stops_the_collector(app, monkeypatch):
    registered = []
    thread = _thread_holding_the_lease(app, monkeypatch, registered)
    assert len(registered) == 1
    registered[0]()
    assert not thread.is_alive()
    assert not _lease_held(db.engine_of(app)) and Lease(db.engine_of(app)).acquire()
