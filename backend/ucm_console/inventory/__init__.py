"""Inventory: instances, their sealed key and labels; enrolment, edits, removal and the CSV export."""
from flask import Blueprint

from .. import crypto

bp = Blueprint("inventory", __name__, url_prefix="/api/v1")

crypto.register("instances", "api_key_sealed")

from . import routes  # noqa: E402,F401
from .labels import register_reference  # noqa: E402,F401
