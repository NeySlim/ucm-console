"""The time every auth module reads, in epoch seconds; tests move it."""
import time


def now():
    return int(time.time())
