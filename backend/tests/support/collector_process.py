"""A collector process for the lease tests: the console's configuration from the environment, the loopback seam.

    python -m tests.support.collector_process --instance a.instance.test=PORT --period 1 --ttl 3 --run-for 8
Prints READY once built, waits for a line on its standard input, runs the collector for `--run-for` seconds,
then prints DONE and exits.
"""
import argparse
import sys
import threading

from ucm_console import create_app
from ucm_console.collector.scheduler import Collector
from ucm_console.config import load_config

from .loopback import LoopbackSeam


def main(argv=None):
    parser = argparse.ArgumentParser(prog="collector_process")
    parser.add_argument("--instance", action="append", default=[], help="NAME=PORT")
    parser.add_argument("--period", type=float, default=1.0)
    parser.add_argument("--ttl", type=float, default=3.0)
    parser.add_argument("--run-for", type=float, default=8.0)
    args = parser.parse_args(argv)

    seam = LoopbackSeam()
    for spec in args.instance:
        name, _, port = spec.partition("=")
        seam.add(name, int(port))
    app = seam.install(create_app(load_config()))
    collector = Collector(app, period=args.period, lease_ttl=args.ttl)
    print("READY", flush=True)
    sys.stdin.readline()
    stop = threading.Event()
    threading.Timer(args.run_for, stop.set).start()
    collector.run(stop, tick=0.1)
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
