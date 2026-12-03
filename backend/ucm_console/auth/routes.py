"""Routes: sign-in, second factor, enrollment, the operator's own account, and operators (console_admin)."""
from types import SimpleNamespace

from flask import g, jsonify, request
from sqlalchemy import text

from .. import audit_sink, crypto, settings
from ..http import error, ok
from ..policy import PUBLIC, policy
from ..safe_text import clean
from . import bp, clock, lockout, passwords, sessions, store, totp
from .guard import IDLE_MINUTES

_DUMMY = {}


def _dummy_hash():
    # an unknown name costs the same hash as a known one
    if passwords.PASSWORD_METHOD not in _DUMMY:
        _DUMMY[passwords.PASSWORD_METHOD] = passwords.hash_password(store.temporary_password())
    return _DUMMY[passwords.PASSWORD_METHOD]


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _wait(code, seconds):
    message = {"locked": "Too many failed attempts. Try again later.",
               "rate_limited": "Too many attempts from this address. Try again later."}[code]
    resp = jsonify({"error": {"code": code, "message": message, "retry_after": seconds}})
    resp.headers["Retry-After"] = str(seconds)
    return resp, 429


_utf8 = store.utf8_text


def _refused():
    return error("refused", "Incorrect username or password.", 401)


def _csrf():
    token = g.get("auth_new_token") or g.get("auth_token")
    return sessions.csrf_token(token) if token else None


def _view(state, row=None):
    """What a client learns of its session: never a hash, a secret or a step."""
    out = {"state": state, "csrf_token": _csrf()}
    if row is not None and state != "anonymous":
        out["username"] = row["username"]
    if state == "enrollment":
        out["must_change_password"] = bool(row["must_change_password"])
        out["second_factor_enrolled"] = row["totp_confirmed_at"] is not None
    if state == "active":
        out["operator"] = {"id": row["id"], "username": row["username"],
                           "display_name": row["display_name"], "role": row["role"],
                           "second_factor_since": row["totp_confirmed_at"]}
    return out


_STATE_NAMES = {"second_factor": "second_factor", "enrolling": "enrollment", "active": "active"}


def _start_state(row):
    # a confirmed second factor is proven first, even before a temporary password is replaced
    if row["totp_confirmed_at"] is None:
        return "enrolling"
    return "second_factor"


# --- sign-in ---------------------------------------------------------------------------------------------

@bp.post("/auth/login")
@policy(action="auth.sign_in", role=PUBLIC)
def login():
    body = _body()
    username, password = body.get("username"), body.get("password")
    if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
        return error("bad_request", "Give a username and a password.", 400)
    address = g.get("client_address")
    name = lockout.name_key(username)
    # a name with NUL cannot be an account name and cannot reach PostgreSQL text: refused like non-UTF-8
    readable = _utf8(username) and "\x00" not in username and _utf8(password)
    details = {"username": clean(name, 64)}
    outcome, wait, row, state, pending = None, 0, None, None, None
    # every entry joins the transaction of what it records: no entry, no change
    with store.transaction() as conn:
        lockout.serialise(conn, name, address)
        wait = lockout.rate_limited_seconds(conn, address)
        if wait:
            outcome = "rate_limited"
        else:
            wait = lockout.locked_seconds(conn, name, address)
            if wait:
                outcome = "locked"
        if outcome is None and not readable:
            # text that is not UTF-8 never reaches the base or the hash, and still counts as a failure
            lockout.record_failure(conn, name, address)
            outcome = "not_utf8"
        if outcome is None:
            row = store.by_username(conn, name)
            # counted as failed before the hash, taken back on success: parallel attempts all see it
            pending = lockout.record_failure(conn, name, address)
        else:
            audit_sink.record("sign_in_failed", "refused", details={**details, "reason": outcome}, conn=conn)
    if outcome is None:
        # the hash runs outside the write transaction: a slow check never holds the base
        good = passwords.verify_password(row["password_hash"] if row else _dummy_hash(), password)
        with store.transaction() as conn:
            if row is None or not good:
                outcome = "refused"
                # a success (or an unlock) that cleared the count during the hash must not erase this failure
                lockout.serialise(conn, name, address)
                if not lockout.has_failure(conn, pending):
                    lockout.record_failure(conn, name, address)
                audit_sink.record("sign_in_failed" if row else "unknown_account", "failed", details=details,
                                  conn=conn)
            elif row["state"] != "active":
                lockout.withdraw_failure(conn, pending)
                outcome = "disabled"
                audit_sink.record("sign_in_failed", "refused", details={**details, "reason": outcome}, conn=conn)
            else:
                lockout.withdraw_failure(conn, pending)
                # failures are cleared by the second factor only: a known password never resets the count
                if passwords.needs_rehash(row["password_hash"]):
                    store.update(conn, row["id"], password_hash=passwords.hash_password(password))
                # never carry a session over a sign-in: a planted cookie opens nothing
                if g.get("auth_session"):
                    sessions.close(conn, g.auth_session["id_hash"])
                sessions.purge(conn, settings.get(IDLE_MINUTES) * 60)
                state = _start_state(row)
                sessions.create(conn, row["id"], state, address, request.user_agent.string)
                outcome = "ok"
                audit_sink.record("password_accepted", "ok",
                                  details={**details, "operator_id": row["id"], "next": _STATE_NAMES[state]},
                                  conn=conn)
    if outcome in ("rate_limited", "locked"):
        return _wait(outcome, wait)
    if outcome == "refused":
        return _refused()
    if outcome == "not_utf8":
        return error("bad_request", "Give a username and a password as readable text.", 400)
    if outcome == "disabled":
        return error("disabled", "This account is disabled.", 403)
    return ok(_view(_STATE_NAMES[state], row))


@bp.post("/auth/second-factor")
@policy(action="auth.second_factor", role=PUBLIC)
def second_factor():
    sess = g.get("auth_session")
    if sess is None or sess["state"] != "second_factor":
        return error("no_pending_sign_in", "Sign in with your password first.", 401)
    code = _body().get("code")
    address = g.get("client_address")
    outcome, wait, row, left, after = None, 0, None, None, None
    with store.transaction() as conn:
        row = store.by_id(conn, sess["operator_id"])
        details = {"operator_id": row["id"], "step": "second_factor"}
        lockout.serialise(conn, row["username"], address)
        wait = lockout.rate_limited_seconds(conn, address)
        if wait:
            outcome = "rate_limited"
        else:
            wait = lockout.locked_seconds(conn, row["username"], address)
            if wait:
                outcome = "locked"
        if outcome is not None:
            audit_sink.record("sign_in_failed", "refused", details={**details, "reason": outcome}, conn=conn)
        elif isinstance(code, str) and totp.consume_code(conn, row, code):
            lockout.clear_failures(conn, row["username"])
            store.update(conn, row["id"], last_sign_in_at=clock.now())
            # a new id when the session moves on; a temporary password is replaced before going further
            after = "enrolling" if row["must_change_password"] else "active"
            sessions.rotate(conn, sess["id_hash"], after)
            left = totp.remaining_backup_codes(conn, row["id"])
            outcome = "ok"
            g.actor = row["id"]
            audit_sink.record("sign_in", "ok", details={"operator_id": row["id"], "next": _STATE_NAMES[after]},
                              conn=conn)
        else:
            lockout.record_failure(conn, row["username"], address)
            outcome = "refused"
            audit_sink.record("sign_in_failed", "failed", details=details, conn=conn)
    if outcome in ("rate_limited", "locked"):
        return _wait(outcome, wait)
    if outcome == "refused":
        return error("refused", "Incorrect code. A code can be used only once.", 401)
    return ok({**_view(_STATE_NAMES[after], row), "backup_codes_left": left})


@bp.post("/auth/logout")
@policy(action="auth.sign_out", role=PUBLIC)
def logout():
    sess = g.get("auth_session")
    if sess is not None:
        g.actor = sess["operator_id"]
        with store.transaction() as conn:
            sessions.close(conn, sess["id_hash"])
            audit_sink.record("sign_out", "ok", conn=conn)
    g.auth_clear_cookie = True
    g.auth_token = None
    return ok({"state": "anonymous", "csrf_token": None})


@bp.get("/auth/session")
@policy(action="auth.session.read", role=PUBLIC)
def session_state():
    sess = g.get("auth_session")
    idle = settings.get(IDLE_MINUTES)
    if sess is None:
        return ok({"state": "expired" if g.get("auth_expired") else "anonymous", "csrf_token": None,
                   "idle_minutes": idle})
    with store.transaction() as conn:
        row = store.by_id(conn, sess["operator_id"])
    out = {**_view(_STATE_NAMES[sess["state"]], row), "idle_minutes": idle}
    if out["state"] == "active":
        # the shell's scope selector: computed on the base at each read, like every list
        from ..rbac import scope_of
        out["scope"] = scope_of(SimpleNamespace(id=row["id"], role=row["role"]))
    return ok(out)


# --- enrollment: the only routes an enrolling session reaches -------------------------------------------

def _enrolling():
    sess = g.get("auth_session")
    if sess is None or sess["state"] != "enrolling":
        return None
    return sess


def _not_enrolling():
    return error("not_enrolling", "This session is not setting up its account.", 401)


@bp.post("/auth/enroll/password")
@policy(action="auth.enroll.password", role=PUBLIC)
def enroll_password():
    sess = _enrolling()
    if sess is None:
        return _not_enrolling()
    new = _body().get("new_password")
    try:
        store.check_new_password(new)
    except store.OperatorError as exc:
        return error(exc.code, exc.message, exc.status)
    with store.transaction() as conn:
        row = store.by_id(conn, sess["operator_id"])
        if not row["must_change_password"]:
            return error("password_already_changed", "The password was already changed.", 409)
        if passwords.verify_password(row["password_hash"], new):
            return error("same_password", "Choose a password other than the temporary one.", 400)
        store.update(conn, row["id"], password_hash=passwords.hash_password(new), must_change_password=0)
        sessions.close_operator_sessions(conn, row["id"], keep_hash=sess["id_hash"])
        # a confirmed second factor was proven before this session reached enrollment
        state = "active" if row["totp_confirmed_at"] is not None else "enrolling"
        sessions.rotate(conn, sess["id_hash"], state)
        row = store.by_id(conn, row["id"])
        g.actor = row["id"]
        audit_sink.record("password_changed", "ok", details={"by": "enrollment", "next": _STATE_NAMES[state]},
                          conn=conn)
    return ok(_view(_STATE_NAMES[state], row))


@bp.post("/auth/enroll/totp")
@policy(action="auth.enroll.totp", role=PUBLIC)
def enroll_totp():
    sess = _enrolling()
    if sess is None:
        return _not_enrolling()
    with store.transaction() as conn:
        row = store.by_id(conn, sess["operator_id"])
        if row["must_change_password"]:
            return error("password_change_required", "Choose your password first.", 409)
        if row["totp_confirmed_at"] is not None:
            return error("already_enrolled", "A second factor is already set up.", 409)
        secret = totp.new_secret()
        store.update(conn, row["id"], totp_secret=crypto.seal(secret), totp_last_step=None)
    # the only response that ever carries the secret, also drawn as a QR code
    uri = totp.provisioning_uri(secret, row["username"])
    return ok({"secret": secret, "otpauth_uri": uri, "qr_code": totp.qr_code(uri)})


@bp.post("/auth/enroll/totp/confirm")
@policy(action="auth.enroll.confirm", role=PUBLIC)
def enroll_confirm():
    sess = _enrolling()
    if sess is None:
        return _not_enrolling()
    code = _body().get("code")
    with store.transaction() as conn:
        row = store.by_id(conn, sess["operator_id"])
        if row["must_change_password"]:
            return error("password_change_required", "Choose your password first.", 409)
        if row["totp_confirmed_at"] is not None or not row["totp_secret"]:
            return error("enrollment_not_started", "Start the set-up of the second factor first.", 409)
        step = totp.matched_step(crypto.unseal(row["totp_secret"]), code)
        if step is None:
            return error("refused", "Incorrect code.", 400)
        now = clock.now()
        store.update(conn, row["id"], totp_confirmed_at=now, totp_last_step=step, last_sign_in_at=now)
        codes = totp.new_backup_codes(conn, row["id"])
        lockout.clear_failures(conn, row["username"])
        sessions.rotate(conn, sess["id_hash"], "active")
        row = store.by_id(conn, row["id"])
        g.actor = row["id"]
        audit_sink.record("second_factor_enrolled", "ok", conn=conn)
    # backup codes in clear: here, once
    return ok({**_view("active", row), "backup_codes": codes})


# --- the operator's own account --------------------------------------------------------------------------

def _password_change_refusal(conn, row):
    """The form checks of a password change, which leave its fresh code unspent; no password hash here."""
    body = _body()
    try:
        store.check_new_password(body.get("new_password"))
    except store.OperatorError as exc:
        return error(exc.code, exc.message, exc.status)
    current = body.get("current_password")
    # text that is not UTF-8 cannot be the current password: refused before the hash check
    if not isinstance(current, str) or not _utf8(current):
        audit_sink.record("password_changed", "refused", details={"by": "self", "reason": "current_password"},
                          conn=conn)
        return error("refused", "The current password is not correct.", 400)
    return None


@bp.put("/account/password")
@policy(action="account.password.change", role="fleet_viewer", fresh_code=True, validate=_password_change_refusal)
def change_password():
    body = _body()
    current, new = body.get("current_password"), body.get("new_password")
    # The validate hook refuses these first; checked again so the view never trusts a skipped hook
    if not isinstance(current, str) or not _utf8(current):
        return error("refused", "The current password is not correct.", 400)
    try:
        store.check_new_password(new)
    except store.OperatorError as exc:
        return error(exc.code, exc.message, exc.status)
    sess = g.auth_session
    address = g.get("client_address")
    closed, wait = 0, 0
    with store.transaction() as conn:
        row = store.by_id(conn, g.operator.id)
        # counted as failed before the check, under the lock: parallel changes cannot pass the threshold
        lockout.serialise(conn, row["username"], address)
        wait = lockout.locked_seconds(conn, row["username"], address)
        if wait:
            audit_sink.record("password_changed", "refused", details={"by": "self", "reason": "locked"}, conn=conn)
        else:
            pending = lockout.record_failure(conn, row["username"], address)
    if wait:
        return _wait("locked", wait)
    # both hashes run outside the write transaction, as at sign-in
    verified = row["password_hash"]
    good = passwords.verify_password(verified, current)
    new_hash = passwords.hash_password(new) if good else None
    with store.transaction() as conn:
        row = store.by_id(conn, g.operator.id)
        if row is not None:
            lockout.serialise(conn, row["username"], address)
        if row is None:
            # the account went away during the hash: nothing to change, no failure to count
            lockout.withdraw_failure(conn, pending)
            outcome = "gone"
        elif not good:
            # the code is already spent: a wrong current password counts as a failed sign-in
            if not lockout.has_failure(conn, pending):
                lockout.record_failure(conn, row["username"], address)
            outcome = "refused"
            audit_sink.record("password_changed", "refused", details={"by": "self", "reason": "current_password"},
                              conn=conn)
        elif row["password_hash"] != verified:
            # changed during the hash (another change, or a rehash at sign-in): not a wrong password
            lockout.withdraw_failure(conn, pending)
            outcome = "changed"
            audit_sink.record("password_changed", "refused", details={"by": "self", "reason": "changed_meanwhile"},
                              conn=conn)
        else:
            lockout.withdraw_failure(conn, pending)
            store.update(conn, row["id"], password_hash=new_hash)
            closed = sessions.close_operator_sessions(conn, row["id"], keep_hash=sess["id_hash"])
            sessions.rotate(conn, sess["id_hash"])
            outcome = "ok"
            audit_sink.record("password_changed", "ok", details={"by": "self", "other_sessions_closed": closed},
                              conn=conn)
    if outcome == "refused":
        return error("refused", "The current password is not correct.", 400)
    if outcome == "changed":
        return error("changed", "The password changed meanwhile. Try again.", 409)
    if outcome == "gone":
        return error("unauthenticated", "Sign in first.", 401)
    return ok({"other_sessions_closed": closed, "csrf_token": _csrf()})


@bp.get("/account/backup-codes")
@policy(action="account.backup_codes.read", role="fleet_viewer")
def backup_codes_left():
    with store.transaction() as conn:
        return ok({"remaining": totp.remaining_backup_codes(conn, g.operator.id)})


@bp.post("/account/backup-codes")
@policy(action="account.backup_codes.renew", role="fleet_viewer", fresh_code=True)
def renew_backup_codes():
    with store.transaction() as conn:
        codes = totp.new_backup_codes(conn, g.operator.id)
        audit_sink.record("backup_codes_renewed", "ok", conn=conn)
    return ok({"backup_codes": codes})


def _session_view(row, current_hash):
    return {"id": row["public_id"], "state": row["state"], "created_at": row["created_at"],
            "last_seen": row["last_seen"], "address": row["address"], "user_agent": row["user_agent"],
            "current": row["id_hash"] == current_hash}


@bp.get("/account/sessions")
@policy(action="account.sessions.read", role="fleet_viewer")
def my_sessions():
    with store.transaction() as conn:
        rows = sessions.list_for(conn, g.operator.id)
    return ok([_session_view(r, g.auth_session["id_hash"]) for r in rows])


@bp.delete("/account/sessions")
@policy(action="account.sessions.close", role="fleet_viewer", fresh_code=True)
def close_my_other_sessions():
    with store.transaction() as conn:
        closed = sessions.close_operator_sessions(conn, g.operator.id, keep_hash=g.auth_session["id_hash"])
        audit_sink.record("sessions_closed", "ok", details={"operator_id": g.operator.id, "closed": closed},
                          conn=conn)
    return ok({"closed": closed})


@bp.delete("/account/sessions/<public_id>")
@policy(action="account.sessions.close", role="fleet_viewer", fresh_code=True)
def close_my_session(public_id):
    with store.transaction() as conn:
        closed = conn.execute(
            text("DELETE FROM sessions WHERE operator_id = :o AND public_id = :p"),
            {"o": g.operator.id, "p": public_id},
        ).rowcount
        if closed:
            audit_sink.record("sessions_closed", "ok", details={"operator_id": g.operator.id, "closed": 1},
                              conn=conn)
    if not closed:
        return error("not_found", "Not found.", 404)
    return ok({"closed": 1})


# --- operators (console_admin) ---------------------------------------------------------------------------

def _operator_view(conn, row):
    from ..rbac.scopes import read_scope

    view = store.public(row, len(sessions.list_for(conn, row["id"])))
    view["locked"] = lockout.locked_seconds(conn, row["username"], None) > 0
    scope = read_scope(conn, row["id"])
    view["scope"] = scope.as_dict() if scope else None
    return view


def _scope_of(body, conn):
    """The scope sent with a new operator, validated against the fleet; None when none is sent."""
    from ..rbac.scopes import parse
    from ..rbac.visibility import fleet

    return None if body.get("scope") is None else parse(body["scope"], set(fleet(conn)))


@bp.get("/operators")
@policy(action="operators.list", role="console_admin")
def list_operators():
    with store.transaction() as conn:
        return ok([_operator_view(conn, r) for r in store.all_operators(conn)])


@bp.get("/operators/<int:operator_id>")
@policy(action="operators.read", role="console_admin")
def read_operator(operator_id):
    with store.transaction() as conn:
        row = store.by_id(conn, operator_id)
        if row is None:
            return error("not_found", "Not found.", 404)
        return ok(_operator_view(conn, row))


@bp.post("/operators")
@policy(action="operators.create", role="console_admin", fresh_code=True)
def create_operator():
    from ..rbac.scopes import ScopeError, write_scope

    body = _body()
    temporary = store.temporary_password()
    try:
        with store.transaction() as conn:
            # the scope goes in with the operator: one code, and no moment without the scope asked for
            scope = _scope_of(body, conn)
            new_id = store.create(conn, body.get("username"), body.get("display_name"), body.get("email"),
                                  body.get("role"), temporary)
            if scope is not None:
                write_scope(conn, new_id, scope)
            view = _operator_view(conn, store.by_id(conn, new_id))
            audit_sink.record("operator_created", "ok", details={
                "operator_id": new_id, "username": view["username"], "role": view["role"],
                "scope": view["scope"]}, conn=conn)
    except (store.OperatorError, ScopeError) as exc:
        audit_sink.record("operator_created", "refused", details={"reason": exc.code})
        return error(exc.code, exc.message, getattr(exc, "status", 400))
    # the temporary password in clear: in this response, once
    return ok({"operator": view, "temporary_password": temporary}, 201)


_EDITABLE = ("display_name", "email", "role", "state")


@bp.patch("/operators/<int:operator_id>")
@policy(action="operators.update", role="console_admin", fresh_code=True)
def update_operator(operator_id):
    body = _body()
    changes = {k: body[k] for k in _EDITABLE if k in body}
    if not changes or set(body) - set(_EDITABLE):
        return error("invalid_operator", f"Send one or more of: {', '.join(_EDITABLE)}.", 400)
    if operator_id == g.operator.id and changes.get("state") == "disabled":
        audit_sink.record("operator_updated", "refused", details={"operator_id": operator_id,
                                                                 "reason": "cannot_disable_self"})
        return error("cannot_disable_self", "You cannot disable your own account.", 409)
    try:
        fields = store.normalise(changes, partial=True)
    except store.OperatorError as exc:
        return error(exc.code, exc.message, exc.status)
    with store.transaction() as conn:
        # the admins first, then the target: the same lock order in every transaction
        admins = store.lock_admins(conn)
        row = store.by_id(conn, operator_id, for_update=True)
        if row is None:
            return error("not_found", "Not found.", 404)
        role, state = fields.get("role", row["role"]), fields.get("state", row["state"])
        if not store.keeps_an_admin(admins, operator_id, role, state):
            outcome = "last_admin"
            audit_sink.record("operator_updated", "refused", details={"operator_id": operator_id,
                                                                     "reason": "last_admin"}, conn=conn)
        else:
            store.update(conn, operator_id, **fields)
            if state != "active":
                sessions.close_operator_sessions(conn, operator_id)
            elif role != row["role"]:
                # a change of rights gives every open session of the operator a new id
                sessions.renew_operator_sessions(operator_id, conn)
            outcome = "ok"
            after = store.by_id(conn, operator_id)
            view = _operator_view(conn, after)
            audit_sink.record("operator_updated", "ok", details={
                "operator_id": operator_id, "before": {k: row[k] for k in fields},
                "after": {k: after[k] for k in fields}}, conn=conn)
    if outcome == "last_admin":
        return error("last_admin", "The console keeps at least one active console administrator.", 409)
    return ok(view)


def _admin_action(operator_id, action, work):
    with store.transaction() as conn:
        row = store.by_id(conn, operator_id, for_update=True)
        if row is None:
            return None, None
        result = work(conn, row)
        view = _operator_view(conn, store.by_id(conn, operator_id))
        audit_sink.record(action, "ok", details={"operator_id": operator_id}, conn=conn)
    return view, result


@bp.post("/operators/<int:operator_id>/reset-second-factor")
@policy(action="operators.reset_second_factor", role="console_admin", fresh_code=True)
def reset_second_factor(operator_id):
    def work(conn, row):
        store.update(conn, operator_id, totp_secret=None, totp_confirmed_at=None, totp_last_step=None)
        conn.execute(text("DELETE FROM backup_codes WHERE operator_id = :i"),
                     {"i": operator_id})
        return sessions.close_operator_sessions(conn, operator_id)

    view, _ = _admin_action(operator_id, "operator_second_factor_reset", work)
    return ok(view) if view else error("not_found", "Not found.", 404)


@bp.post("/operators/<int:operator_id>/reset-password")
@policy(action="operators.reset_password", role="console_admin", fresh_code=True)
def reset_password(operator_id):
    temporary = store.temporary_password()

    def work(conn, row):
        store.update(conn, operator_id, password_hash=passwords.hash_password(temporary), must_change_password=1)
        return sessions.close_operator_sessions(conn, operator_id)

    view, _ = _admin_action(operator_id, "operator_password_reset", work)
    if view is None:
        return error("not_found", "Not found.", 404)
    return ok({"operator": view, "temporary_password": temporary})


@bp.post("/operators/<int:operator_id>/unlock")
@policy(action="operators.unlock", role="console_admin")
def unlock_operator(operator_id):
    view, _ = _admin_action(operator_id, "operator_unlocked",
                            lambda conn, row: lockout.clear_failures(conn, row["username"]))
    return ok(view) if view else error("not_found", "Not found.", 404)


@bp.delete("/operators/<int:operator_id>/sessions")
@policy(action="operators.sessions.close", role="console_admin", fresh_code=True)
def close_operator_sessions(operator_id):
    view, closed = _admin_action(operator_id, "sessions_closed",
                                 lambda conn, row: sessions.close_operator_sessions(conn, operator_id))
    if view is None:
        return error("not_found", "Not found.", 404)
    return ok({"operator": view, "closed": closed})
