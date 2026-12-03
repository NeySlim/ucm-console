"""HTTP layer: JSON envelope, security headers, network access list, client address, the built interface."""
import ipaddress
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.routing import PathConverter
from werkzeug.security import safe_join

from . import settings
from .policy import PUBLIC, policy

# outside the access list: a load balancer or an orchestrator probes it from anywhere
ACCESS_LIST_EXEMPT = frozenset({"core.health"})

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_CODES = {
    400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 413: "too_large", 415: "unsupported_media_type", 429: "too_many_requests",
}

bp = Blueprint("core", __name__)


class SpaPath(PathConverter):
    """Any path outside /api: those answer in JSON, never with the interface."""
    regex = r"(?!api(?:/|$))[^/].*?"


def ok(data, status=200):
    return jsonify({"data": data}), status


def error(code, message, status):
    return jsonify({"error": {"code": code, "message": message}}), status


@bp.get("/health")
@policy(action="health.read", role=PUBLIC)
def health():
    return jsonify({"status": "ok"})


@bp.get("/", defaults={"path": ""})
@bp.get("/<spa:path>")
@policy(action="interface.read", role=PUBLIC)
def spa(path):
    dist = current_app.extensions["ucm_console.config"].frontend_dist
    if not (dist / "index.html").is_file():
        return error("interface_not_built", "The interface is not built.", 404)
    target = safe_join(str(dist), path) if path else None
    if target and Path(target).is_file():
        return send_from_directory(dist, path)
    resp = send_from_directory(dist, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


def _as_address(value):
    addr = ipaddress.ip_address(value.strip())
    if addr.version == 6 and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def client_address(remote, forwarded, trusted):
    """The client: X-Forwarded-For is read from the right, only through declared proxies; None if malformed."""
    trusted = [ipaddress.ip_network(n, strict=False) if isinstance(n, str) else n for n in trusted]
    try:
        addr = _as_address(remote or "")
    except ValueError:
        return None
    hops = [h for h in (forwarded or "").split(",") if h.strip()]
    while hops and any(addr in net for net in trusted):
        try:
            addr = _as_address(hops.pop())
        except ValueError:
            return None
    return addr


def _resolve_client():
    trusted = current_app.extensions["ucm_console.config"].trusted_proxies
    g.client_address = client_address(request.remote_addr, request.headers.get("X-Forwarded-For"), trusted)


def _access_list():
    if request.endpoint in ACCESS_LIST_EXEMPT:
        return None
    networks = settings.get(settings.ALLOWED_NETWORKS)
    if not networks:
        return None
    addr = g.client_address
    if addr is None or not any(addr in ipaddress.ip_network(n) for n in networks):
        return error("network_not_allowed", "This address may not reach the console.", 403)
    return None


def _headers(resp):
    h = resp.headers
    h["Content-Security-Policy"] = CSP
    h["Referrer-Policy"] = "no-referrer"
    h["Strict-Transport-Security"] = "max-age=31536000"
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    if request.path.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    return resp


def _http_error(exc):
    status = exc.code or 500
    resp, _ = error(_CODES.get(status, "error"), exc.description or exc.name, status)
    if getattr(exc, "valid_methods", None):
        resp.headers["Allow"] = ", ".join(exc.valid_methods)
    return resp, status


def _unexpected(exc):
    current_app.logger.exception("unhandled error on %s %s", request.method, request.endpoint)
    return error("internal_error", "Internal error.", 500)


def install(app):
    """Request hooks in order: client address, access list; the policy comes after them."""
    app.before_request(_resolve_client)
    app.before_request(_access_list)
    app.after_request(_headers)
    app.register_error_handler(HTTPException, _http_error)
    app.register_error_handler(Exception, _unexpected)
