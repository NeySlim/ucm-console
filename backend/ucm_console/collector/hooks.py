"""Callbacks run after each poll whose result was written: other packages register here, this one never names them."""
import logging

from ..safe_text import clean
from .lease import LeaseLost

log = logging.getLogger(__name__)
_CALLBACKS = []


def after_poll(callback):
    """Register `callback(instance, state, outcome)`; usable as a decorator. `instance` is {"id", "name"}."""
    if callback not in _CALLBACKS:
        _CALLBACKS.append(callback)
    return callback


def remove(callback):
    if callback in _CALLBACKS:
        _CALLBACKS.remove(callback)


def run(instance, state, outcome):
    """Each callback in turn; one that fails is logged and spares the others."""
    for callback in list(_CALLBACKS):
        try:
            callback(instance, state, outcome)
        except LeaseLost:
            # another worker holds the lease: the callbacks left would only fail their guard
            log.info("after_poll stopped on instance %s: the lease was taken over", instance.get("id"))
            return
        except Exception as exc:
            log.error("after_poll %s failed on instance %s: %s", clean(getattr(callback, "__qualname__", callback), 120),
                      instance.get("id"), clean(f"{type(exc).__name__}: {exc}", 200))
