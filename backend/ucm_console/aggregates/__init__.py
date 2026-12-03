"""Daily aggregates kept 13 months: what the reports need to say "since when"; routes declare their policy."""
from flask import Blueprint

bp = Blueprint("aggregates", __name__, url_prefix="/api/v1")

from . import daily, routes  # noqa: E402,F401  (the callback registers on import)
