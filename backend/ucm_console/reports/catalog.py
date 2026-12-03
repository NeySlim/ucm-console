"""The five reports of the console: who may produce each, and the data module that builds it."""
from . import backup_evidence, console_activity, expiry_forecast, fleet_posture, release_currency

FORMATS = ("pdf", "csv")
ADMIN = "console_admin"
# nature: (module, role needed or None)
REPORTS = {
    "fleet_posture": (fleet_posture, None),
    "expiry_forecast": (expiry_forecast, None),
    "backup_evidence": (backup_evidence, None),
    "release_currency": (release_currency, None),
    "console_activity": (console_activity, ADMIN),
}


def allowed(nature, role):
    needed = REPORTS[nature][1]
    return needed is None or role == needed


def available(role):
    return [nature for nature in REPORTS if allowed(nature, role)]


def build(nature, ctx):
    return REPORTS[nature][0].build(ctx)
