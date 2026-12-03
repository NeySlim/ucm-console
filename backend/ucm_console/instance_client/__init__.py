"""Filled by its own lot; routes declare their policy (ucm_console.policy)."""
from flask import Blueprint

bp = Blueprint("instance_client", __name__, url_prefix="/api/v1")
