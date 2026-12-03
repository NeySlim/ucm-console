"""Reports for people who do not sign in to the console: five natures, always for a scope, as PDF or CSV."""
from flask import Blueprint

bp = Blueprint("reports", __name__, url_prefix="/api/v1")

from . import routes  # noqa: E402,F401
