"""`python -m ucm_console collector`: the collector as a process of its own."""
import signal
import threading

from ..cli import command, data_dir_lock
from ..config import load_config


@command("collector", "poll the instances in a process of its own (serve does it too unless CONSOLE_COLLECTOR=off)")
def _collector(args):
    from .. import create_app, db, migrate
    from .scheduler import Collector

    cfg = load_config()
    # shared like serve: rotate-key refuses while a collector holds keys in memory
    with data_dir_lock(cfg.data_dir, exclusive=False):
        app = create_app(cfg)
        engine = db.engine_of(app)
        try:
            migrate.upgrade(engine)
            stop = threading.Event()
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: stop.set())
            Collector(app).run(stop)
        finally:
            engine.dispose()
    return 0
