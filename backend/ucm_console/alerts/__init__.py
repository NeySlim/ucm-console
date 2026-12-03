"""Alerts: one per cause of the queue "To handle" that lasted; acknowledged by an operator, closed by the cause going."""
from flask import Blueprint

bp = Blueprint("alerts", __name__, url_prefix="/api/v1")

from . import routes  # noqa: E402,F401
from .hook import step_alerts  # noqa: E402,F401
