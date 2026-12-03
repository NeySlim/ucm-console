import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from ucm_console import db
from ucm_console.audit import chain

BACKEND = Path(__file__).resolve().parents[1]
PER_WRITER = 200
WRITER = """
import pathlib, sys, time
from ucm_console.audit import chain
from ucm_console.db import make_engine
url, count, tag, go = sys.argv[1], int(sys.argv[2]), sys.argv[3], pathlib.Path(sys.argv[4])
engine = make_engine(url)
deadline = time.monotonic() + 60
while not go.exists() and time.monotonic() < deadline:
    time.sleep(0.005)
for i in range(count):
    chain.write(engine, {"actor": tag, "action": "probe_written", "result": "ok", "details": {"i": i}})
    # a pause between entries lets the other writer take the head lock in turn
    time.sleep(0.005)
engine.dispose()
"""


def test_two_processes_write_a_valid_chain(app, config, tmp_path):
    go = tmp_path / "go"
    writers = [
        subprocess.Popen(
            [sys.executable, "-c", WRITER, config.database_url, str(PER_WRITER), tag, str(go)],
            cwd=BACKEND, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for tag in ("w1", "w2")
    ]
    go.touch()
    # both are waited for before any assertion: no writer outlives the test database
    outcomes = [(w.communicate(timeout=300)[1], w.returncode) for w in writers]
    for err, code in outcomes:
        assert code == 0, err[-2000:]

    engine = db.engine_of(app)
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT rank, actor, details FROM audit_log ORDER BY rank")).all()
    assert [r.rank for r in stored] == list(range(1, 2 * PER_WRITER + 1))
    for tag in ("w1", "w2"):
        assert [r.details for r in stored if r.actor == tag] == [f'{{"i":{i}}}' for i in range(PER_WRITER)]
    # both writers really ran side by side
    actors = [r.actor for r in stored]
    assert sum(1 for a, b in zip(actors, actors[1:]) if a != b) > 1

    verdict = chain.verify_database(engine)
    assert verdict.valid, verdict
    assert verdict.count == 2 * PER_WRITER
