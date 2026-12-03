"""Posture: a verdict per dimension for each instance, the queue "To handle", expiries, versions, objectives."""
from flask import Blueprint

from .. import settings
from ..inventory import register_reference
from .rules import LEGACY_WARNING

bp = Blueprint("posture", __name__, url_prefix="/api/v1")

# flags UCM 3.1 to 3.4 in "Console link" once set (off until UCM 3.5 is published)
settings.define(LEGACY_WARNING, "bool", False)
# a label rename carries the objectives along; a label an objective names is not deleted
register_reference("objectives", "label", kind="label")

from . import routes  # noqa: E402,F401
from .hook import record_causes  # noqa: E402,F401
