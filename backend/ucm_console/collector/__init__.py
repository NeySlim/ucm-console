"""The collector: polls every instance under a lease and keeps its state; routes declare their policy."""
from flask import Blueprint

bp = Blueprint("collector", __name__, url_prefix="/api/v1")

from . import command, routes  # noqa: E402,F401
from .hooks import after_poll  # noqa: E402,F401
