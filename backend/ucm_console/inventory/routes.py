"""Routes of the inventory. Network checks run outside any transaction; what they allowed is applied only if the
instance is still at the revision they read."""
from contextlib import contextmanager

from flask import g, request
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .. import audit_sink, db
from ..auth import clock
from ..crypto import SealError
from ..http import error, ok
from ..instance_client import InstanceError, Trust, client_for
from ..instance_client.errors import KEY_NOT_FOUND
from ..policy import policy
from ..rbac import instances_in_view
from . import bp, enroll, export, labels, store
from .enroll import EnrollError
from .labels import LabelError

_ADD_FIELDS = {"name", "url", "api_key", "trust", "fingerprint", "labels"}
_EDIT_FIELDS = {"name", "url", "trust", "fingerprint", "labels"}


@contextmanager
def _transaction():
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn:
        with conn.begin():
            yield conn


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _refusal(exc):
    if isinstance(exc, LabelError):
        return error(exc.code, exc.message, exc.status)
    return exc.response()


def _validated(parse):
    """A validate hook of the policy: a request refused for its form leaves the fresh code unspent."""
    def check(_conn, _operator_row):
        try:
            parse(_body())
        except (EnrollError, LabelError) as exc:
            return _refusal(exc)
        return None
    return check


def _operator_id():
    ident = getattr(g.get("operator"), "id", None)
    return ident if isinstance(ident, int) else None


def _changed():
    return error("changed", "The instance changed meanwhile. Load it again.", 409)


def _duplicate(found):
    return EnrollError("duplicate", "This instance is already in the console.", 409,
                       instance={"id": found["id"], "name": found["name"], "url": found["url"]})


def _one(conn, ident):
    r = store.row(conn, ident)
    return r, store.labels_of(conn, [ident])[ident] if r else []


# --- reading ---------------------------------------------------------------------------------------------

@bp.get("/instances")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def list_instances():
    with db.engine().connect() as conn:
        ids = instances_in_view(g.operator, request.args.get("scope"), conn)
        found = store.rows(conn, ids)
        tags = store.labels_of(conn, ids)
    shown = [store.view(r, tags.get(r["id"], [])) for r in found]
    return ok({"instances": shown, "total": len(shown)})


@bp.get("/instances/<int:instance_id>")
@policy(action="fleet.read", role="fleet_viewer", scope="instance")
def read_instance(instance_id):
    with db.engine().connect() as conn:
        r, tags = _one(conn, instance_id)
    if r is None:
        return error("not_found", "Not found.", 404)
    return ok(store.view(r, tags, detail=True))


@bp.get("/instances/export.csv")
@policy(action="fleet.export", role="fleet_viewer", scope="fleet")
def export_instances():
    scope = request.args.get("scope")
    with db.engine().connect() as conn:
        resp, count = export.response(conn, instances_in_view(g.operator, scope, conn))
    audit_sink.record("inventory_exported", "ok", details={"count": count, "label": scope or None})
    return resp


# --- enrolment -------------------------------------------------------------------------------------------

@bp.post("/instances/probe")
@policy(action="instances.manage", role="console_admin")
def probe_instance():
    try:
        url = enroll.canonical_url(_body().get("url"))
        cert = enroll.probe(url)
    except EnrollError as exc:
        return exc.response()
    return ok({"url": url, "certificate": enroll.certificate_view(cert)})


def _add_input(body):
    if set(body) - _ADD_FIELDS:
        raise EnrollError("invalid_instance", f"Unknown fields: {', '.join(sorted(set(body) - _ADD_FIELDS))}.")
    return (enroll.name_of(body.get("name")), enroll.canonical_url(body.get("url")),
            enroll.api_key_of(body.get("api_key")), enroll.trust_of(body.get("trust")),
            enroll.fingerprint_of(body.get("fingerprint")), labels.normalise_list(body.get("labels", [])))


def _added(conn, name, url, cert, trust, reading, values, tags):
    now = clock.now()
    columns = {"name": name, "url": url, "trust_mode": trust.mode, "ca_pem": trust.ca_pem, "pin": trust.pin,
               "cert_sha256": cert.sha256, "instance_id": reading.state["instance_id"], "added_by": _operator_id(),
               "created_at": now, "updated_at": now, **values}
    ident = conn.execute(text(f"INSERT INTO instances ({', '.join(columns)}) VALUES "
                              f"({', '.join(':' + c for c in columns)}) RETURNING id"), columns).scalar_one()
    labels.set_instance_labels(conn, ident, tags)
    return ident


@bp.post("/instances")
@policy(action="instances.manage", role="console_admin", fresh_code=True, validate=_validated(_add_input))
def add_instance():
    try:
        name, url, api_key, choice, fingerprint, tags = _add_input(_body())
    except (EnrollError, LabelError) as exc:
        return _refusal(exc)
    prefix = enroll.prefix_of(api_key)
    try:
        with db.engine().connect() as conn:
            found = store.duplicate(conn, url=url)
        if found:
            raise _duplicate(found)
        # the key leaves only once the certificate seen now is the one the operator confirmed
        cert, trust = enroll.confirmed(url, fingerprint, choice)
        reading = enroll.read(url, trust, api_key)
        if not reading.verdict.accepted:
            raise enroll.refusal_of(reading.verdict)
        values = enroll.key_columns(api_key, reading)
        try:
            with _transaction() as conn:
                labels.hold_against_rename(conn)
                found = store.duplicate(conn, url=url, instance_id=reading.state["instance_id"])
                if found:
                    raise _duplicate(found)
                ident = _added(conn, name, url, cert, trust, reading, values, tags)
                warnings = list(reading.verdict.warnings)
                audit_sink.record("instance_added", "ok", instance={"id": ident, "name": name}, details={
                    "url": url, "trust_mode": trust.mode, "key_prefix": values["key_prefix"],
                    "scopes": list(reading.verdict.held), "labels": tags,
                    "warnings": [w["code"] for w in warnings],
                    **({"instance_id_ignored": True} if reading.id_ignored else {})}, conn=conn)
        except IntegrityError:
            raise EnrollError("duplicate", "This instance is already in the console.", 409) from None
    except EnrollError as exc:
        audit_sink.record("instance_added", "failed" if exc.status >= 500 else "refused", instance_name=name,
                          details={"url": url, "key_prefix": prefix, "reason": exc.code,
                                   **({"scopes": exc.extra["scopes"]} if "scopes" in exc.extra else {})})
        return exc.response()
    with db.engine().connect() as conn:
        r, shown_tags = _one(conn, ident)
    return ok({**store.view(r, shown_tags, detail=True), "warnings": warnings}, 201)


# --- edits -----------------------------------------------------------------------------------------------

def _edit_input(body):
    if not body or set(body) - _EDIT_FIELDS:
        raise EnrollError("invalid_instance", f"Send any of {', '.join(sorted(_EDIT_FIELDS))}.")
    return {
        "name": enroll.name_of(body["name"]) if "name" in body else None,
        "url": enroll.canonical_url(body["url"]) if "url" in body else None,
        "trust": enroll.trust_of(body["trust"]) if "trust" in body else None,
        "labels": labels.normalise_list(body["labels"]) if "labels" in body else None,
        # checked here, so a request without it is refused before the fresh code is spent
        "fingerprint": enroll.fingerprint_of(body.get("fingerprint")) if {"url", "trust"} & set(body) else None,
    }


@bp.patch("/instances/<int:instance_id>")
@policy(action="instances.manage", role="console_admin", scope="instance", fresh_code=True,
        validate=_validated(_edit_input))
def edit_instance(instance_id):
    try:
        asked = _edit_input(_body())
    except (EnrollError, LabelError) as exc:
        return _refusal(exc)
    with db.engine().connect() as conn:
        before, before_tags = _one(conn, instance_id)
    if before is None:
        return error("not_found", "Not found.", 404)
    url = asked["url"] or before["url"]
    choice = asked["trust"] or enroll.TrustChoice(before["trust_mode"], before["ca_pem"])
    reach = url != before["url"] or choice.mode != before["trust_mode"] or choice.ca_pem != before["ca_pem"]
    values = {}
    if asked["name"] is not None and asked["name"] != before["name"]:
        values["name"] = asked["name"]
    try:
        if reach:
            # the key follows the address: it is erased with the change, and pasted again (PUT …/key)
            with db.engine().connect() as conn:
                found = store.duplicate(conn, url=url, other_than=instance_id)
            if found:
                raise _duplicate(found)
            cert, trust = enroll.confirmed(url, enroll.fingerprint_of(asked["fingerprint"]), choice)
            values.update(url=url, trust_mode=trust.mode, ca_pem=trust.ca_pem, pin=trust.pin,
                          cert_sha256=cert.sha256, **enroll.NO_KEY, revision=before["revision"] + 1)
    except EnrollError as exc:
        return exc.response()
    tags_changed = asked["labels"] is not None and asked["labels"] != before_tags
    if not values and not tags_changed:
        return ok({**store.view(before, before_tags, detail=True), "key_erased": False})
    erased = reach and bool(before["api_key_sealed"])
    try:
        with _transaction() as conn:
            labels.hold_against_rename(conn)
            if values and not store.update(conn, instance_id, before["revision"], {**values,
                                                                                    "updated_at": clock.now()}):
                return _changed()
            if tags_changed:
                labels.set_instance_labels(conn, instance_id, asked["labels"])
            details = {"changed": sorted(set(values) & {"name", "url", "trust_mode", "ca_pem"}
                                         | ({"labels"} if tags_changed else set()))}
            for field in ("name", "url", "trust_mode"):
                if field in values and values[field] != before[field]:
                    details[field] = {"before": before[field], "after": values[field]}
            if tags_changed:
                details["labels"] = {"before": before_tags, "after": asked["labels"]}
            if erased:
                details.update(key_erased=True, key_prefix=before["key_prefix"])
            audit_sink.record("instance_edited", "ok", instance={"id": instance_id,
                              "name": values.get("name", before["name"])}, details=details, conn=conn)
    except IntegrityError:
        return EnrollError("duplicate", "This instance is already in the console.", 409).response()
    with db.engine().connect() as conn:
        r, tags = _one(conn, instance_id)
    return ok({**store.view(r, tags, detail=True), "key_erased": erased})


def _key_input(body):
    if set(body) - {"api_key"}:
        raise EnrollError("invalid_instance", "Send api_key only.")
    return enroll.api_key_of(body.get("api_key"))


@bp.put("/instances/<int:instance_id>/key")
@policy(action="instances.manage", role="console_admin", scope="instance", fresh_code=True,
        validate=_validated(_key_input))
def replace_key(instance_id):
    try:
        api_key = _key_input(_body())
    except EnrollError as exc:
        return exc.response()
    with db.engine().connect() as conn:
        before = store.row(conn, instance_id)
    if before is None:
        return error("not_found", "Not found.", 404)
    prefix = enroll.prefix_of(api_key)
    try:
        trust = Trust(before["trust_mode"], ca_pem=before["ca_pem"], pin=before["pin"])
        reading = enroll.read(before["url"], trust, api_key)
        if not reading.verdict.accepted:
            raise enroll.refusal_of(reading.verdict)
        reported = reading.state["instance_id"]
        if before["instance_id"] and reported is not None and reported != before["instance_id"]:
            raise EnrollError("identity_changed", "This key belongs to another instance than the one known.", 409,
                              known=before["instance_id"], reported=reported)
        # no usable id reported: the identity is unconfirmed, the known one is kept, never erased by NULL
        reported = reported if reported is not None else before["instance_id"]
        values = enroll.key_columns(api_key, reading)
        with _transaction() as conn:
            found = store.duplicate(conn, instance_id=reported, other_than=instance_id)
            if found:
                raise _duplicate(found)
            if not store.update(conn, instance_id, before["revision"], {
                    **values, "instance_id": reported, "revision": before["revision"] + 1,
                    "updated_at": clock.now()}):
                return _changed()
            audit_sink.record("key_replaced", "ok", instance=before, details={
                "key_prefix": values["key_prefix"], "previous_key_prefix": before["key_prefix"],
                "scopes": list(reading.verdict.held),
                "warnings": [w["code"] for w in reading.verdict.warnings],
                **({"instance_id_ignored": True} if reading.id_ignored else {})}, conn=conn)
    except EnrollError as exc:
        audit_sink.record("key_replaced", "failed" if exc.status >= 500 else "refused", instance=before,
                          details={"key_prefix": prefix, "reason": exc.code})
        return exc.response()
    with db.engine().connect() as conn:
        r, tags = _one(conn, instance_id)
    return ok({**store.view(r, tags, detail=True), "warnings": list(reading.verdict.warnings)})


def _trust_input(body):
    return enroll.fingerprint_of(body.get("fingerprint"))


@bp.post("/instances/<int:instance_id>/trust")
@policy(action="instances.trust", role="console_admin", scope="instance", fresh_code=True,
        validate=_validated(_trust_input))
def trust_certificate(instance_id):
    """Confirm the certificate presented now, on the same address: the key is kept."""
    try:
        fingerprint = _trust_input(_body())
    except EnrollError as exc:
        return exc.response()
    with db.engine().connect() as conn:
        before = store.row(conn, instance_id)
    if before is None:
        return error("not_found", "Not found.", 404)
    choice = enroll.TrustChoice(before["trust_mode"], before["ca_pem"])
    try:
        cert, trust = enroll.confirmed(before["url"], fingerprint, choice)
    except EnrollError as exc:
        return exc.response()
    with _transaction() as conn:
        if not store.update(conn, instance_id, before["revision"], {
                "pin": trust.pin, "cert_sha256": cert.sha256, "revision": before["revision"] + 1,
                "updated_at": clock.now()}):
            return _changed()
        audit_sink.record("tls_trusted", "ok", instance=before, details={
            "trust_mode": trust.mode, "fingerprint": cert.sha256,
            "public_key_before": before["pin"], "public_key_after": trust.pin}, conn=conn)
        r = store.row(conn, instance_id)
        tags = store.labels_of(conn, [instance_id])[instance_id]
    return ok(store.view(r, tags, detail=True))


def _identity_input(body):
    reported = body.get("instance_id")
    if not enroll.is_instance_id(reported):
        raise EnrollError("invalid_instance", "Send the instance_id the instance reports.")
    return reported


@bp.post("/instances/<int:instance_id>/identity")
@policy(action="instances.trust", role="console_admin", scope="instance", fresh_code=True,
        validate=_validated(_identity_input))
def accept_identity(instance_id):
    """Take the instance_id the instance reports now, once the operator has read and typed it."""
    try:
        confirmed_id = _identity_input(_body())
    except EnrollError as exc:
        return exc.response()
    with db.engine().connect() as conn:
        before = store.row(conn, instance_id)
    if before is None:
        return error("not_found", "Not found.", 404)
    try:
        target = enroll.target_of(before)
        if target is None:
            raise EnrollError("key_missing", "Paste the key of this instance first.", 409)
        try:
            reported = client_for().read_state(target).data["instance_id"]
        except InstanceError as exc:
            raise enroll.instance_error(exc) from None
        if reported != confirmed_id:
            raise EnrollError("identity_mismatch", "The instance reports another instance_id.", 409,
                              reported=reported)
        with _transaction() as conn:
            found = store.duplicate(conn, instance_id=reported, other_than=instance_id)
            if found:
                raise _duplicate(found)
            if not store.update(conn, instance_id, before["revision"], {
                    "instance_id": reported, "revision": before["revision"] + 1, "updated_at": clock.now()}):
                return _changed()
            audit_sink.record("identity_accepted", "ok", instance=before, details={
                "before": before["instance_id"], "after": reported}, conn=conn)
            r = store.row(conn, instance_id)
            tags = store.labels_of(conn, [instance_id])[instance_id]
    except EnrollError as exc:
        return exc.response()
    return ok(store.view(r, tags, detail=True))


# --- removal ---------------------------------------------------------------------------------------------

def _typed_name_refusal(conn, _operator_row):
    typed = _body().get("name")
    r = store.row(conn, request.view_args.get("instance_id"))
    if r is not None and (not isinstance(typed, str) or typed.strip() != r["name"]):
        return error("name_mismatch", "Type the name of the instance to confirm.", 400)
    return None


def _revoke(r):
    """Ask the instance to revoke the console's key: revoked, not_found (already gone), unreachable or no_key."""
    try:
        target = enroll.target_of(r)
    except SealError:
        return "unreachable", "sealed"
    if target is None:
        return "no_key", None
    if r["key_id"] is None:
        return "unreachable", "no_key_id"
    try:
        client_for().revoke_own_key(target, int(r["key_id"]))
    except InstanceError as exc:
        return ("not_found", exc.code) if exc.code == KEY_NOT_FOUND else ("unreachable", exc.code)
    return "revoked", None


@bp.delete("/instances/<int:instance_id>")
@policy(action="instances.manage", role="console_admin", scope="instance", fresh_code=True,
        validate=_typed_name_refusal)
def remove_instance(instance_id):
    with db.engine().connect() as conn:
        r = store.row(conn, instance_id)
    if r is None:
        return error("not_found", "Not found.", 404)
    typed = _body().get("name")
    if not isinstance(typed, str) or typed.strip() != r["name"]:
        return error("name_mismatch", "Type the name of the instance to confirm.", 400)
    revocation, diagnostic = _revoke(r)
    with _transaction() as conn:
        labels.hold_against_rename(conn)
        # only the revision whose key was revoked is erased: a key pasted meanwhile is not left behind
        # state, history, alerts and aggregates go with it: every table that names it cascades
        gone = conn.execute(text("DELETE FROM instances WHERE id = :i AND revision = :rev"),
                            {"i": instance_id, "rev": r["revision"]}).rowcount
        if not gone:
            # the key was already asked to go: the refusal keeps how that went
            still = store.row(conn, instance_id) is not None
            audit_sink.record("instance_removed", "refused", instance=r, details={
                "url": r["url"], "key_prefix": r["key_prefix"], "reason": "changed" if still else "not_found",
                "revocation": revocation, **({"diagnostic": diagnostic} if diagnostic else {})}, conn=conn)
            return _changed() if still else error("not_found", "Not found.", 404)
        # a scope that listed it loses it; one left empty is no scope, so that operator sees nothing
        conn.execute(text("DELETE FROM operator_scopes WHERE kind = 'instances' AND value = :v"),
                     {"v": str(instance_id)})
        audit_sink.record("instance_removed", "ok", instance=r, details={
            "url": r["url"], "key_prefix": r["key_prefix"], "revocation": revocation,
            **({"diagnostic": diagnostic} if diagnostic else {})}, conn=conn)
    out = {"id": instance_id, "removed": True, "revocation": revocation}
    if revocation == "unreachable":
        # the instance still holds the key: the operator revokes it there, by this prefix
        out["key_prefix"] = r["key_prefix"]
    return ok(out)


# --- labels ----------------------------------------------------------------------------------------------

@bp.get("/labels")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def list_labels():
    admin = getattr(g.operator, "role", None) == "console_admin"
    with db.engine().connect() as conn:
        ids = set(instances_in_view(g.operator, request.args.get("scope"), conn))
        counts = {}
        for ident, label in conn.execute(text("SELECT instance_id, label FROM instance_labels")):
            if ident in ids:
                counts[label] = counts.get(label, 0) + 1
        names = [n for (n,) in conn.execute(text("SELECT name FROM labels ORDER BY name"))]
        shown = []
        for name in names:
            # a label no instance in view carries is not shown outside the whole fleet
            if not admin and name not in counts:
                continue
            entry = {"name": name, "instance_count": counts.get(name, 0)}
            if admin:
                entry["in_use"] = bool(labels.users(conn, name))
            shown.append(entry)
    return ok({"labels": shown})


@bp.post("/labels")
@policy(action="instances.manage", role="console_admin")
def create_label():
    try:
        name = labels.normalise(_body().get("name"))
    except LabelError as exc:
        return _refusal(exc)
    with _transaction() as conn:
        if labels.exists(conn, name):
            return error("label_exists", "A label of this name exists already.", 409)
        labels.ensure(conn, [name])
        audit_sink.record("label_created", "ok", details={"label": name}, conn=conn)
    return ok({"name": name, "instance_count": 0, "in_use": False}, 201)


def _label_of_path(value):
    try:
        return labels.normalise(value)
    except LabelError:
        return None


def _rename_refusal(_conn, _operator_row):
    if _label_of_path(request.view_args.get("name")) is None:
        return error("not_found", "Not found.", 404)
    try:
        labels.normalise(_body().get("name"))
    except LabelError as exc:
        return _refusal(exc)
    return None


def _path_refusal(_conn, _operator_row):
    return error("not_found", "Not found.", 404) if _label_of_path(request.view_args.get("name")) is None else None


@bp.patch("/labels/<name>")
@policy(action="instances.manage", role="console_admin", fresh_code=True, validate=_rename_refusal)
def rename_label(name):
    old = _label_of_path(name)
    if old is None:
        return error("not_found", "Not found.", 404)
    try:
        new = labels.normalise(_body().get("name"))
        with _transaction() as conn:
            if new != old:
                widened = labels.widened_by_rename(conn, old, new)
                labels.rename(conn, old, new)
                audit_sink.record("label_renamed", "ok", details={"before": old, "after": new, "widened": widened},
                                  conn=conn)
            elif not labels.exists(conn, old):
                raise LabelError("not_found", "Not found.", 404)
    except LabelError as exc:
        return _refusal(exc)
    return ok({"name": new})


@bp.delete("/labels/<name>")
@policy(action="instances.manage", role="console_admin", fresh_code=True, validate=_path_refusal)
def delete_label(name):
    label = _label_of_path(name)
    if label is None:
        return error("not_found", "Not found.", 404)
    try:
        with _transaction() as conn:
            labels.delete(conn, label)
            audit_sink.record("label_deleted", "ok", details={"label": label}, conn=conn)
    except LabelError as exc:
        if exc.code == "label_in_use":
            audit_sink.record("label_deleted", "refused", details={"label": label, "reason": exc.code})
        return _refusal(exc)
    return ok({"name": label, "deleted": True})
