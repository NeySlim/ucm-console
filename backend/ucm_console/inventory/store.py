"""Instances in the base, and what a route shows of them: never the key, its prefix at most."""
import datetime
import json

from sqlalchemy import bindparam, text

COLUMNS = ("id", "name", "url", "trust_mode", "ca_pem", "pin", "cert_sha256", "api_key_sealed", "key_prefix",
           "key_id", "key_scopes", "key_networks", "key_expires_at", "instance_id", "generation", "version", "ha",
           "added_by", "revision", "created_at", "updated_at")


def row(conn, ident, for_update=False):
    lock = " FOR UPDATE" if for_update and conn.dialect.name == "postgresql" else ""
    found = conn.execute(text(f"SELECT {', '.join(COLUMNS)} FROM instances WHERE id = :i{lock}"),
                         {"i": ident}).mappings().first()
    return dict(found) if found else None


def rows(conn, ids):
    if not ids:
        return []
    found = conn.execute(text(f"SELECT {', '.join(COLUMNS)} FROM instances WHERE id IN :ids ORDER BY name, id")
                         .bindparams(bindparam("ids", expanding=True)), {"ids": list(ids)}).mappings().all()
    return [dict(r) for r in found]


def labels_of(conn, ids):
    out = {i: [] for i in ids}
    if ids:
        found = conn.execute(text("SELECT instance_id, label FROM instance_labels WHERE instance_id IN :ids "
                                  "ORDER BY label").bindparams(bindparam("ids", expanding=True)), {"ids": list(ids)})
        for ident, label in found:
            out.setdefault(ident, []).append(label)
    return out


def duplicate(conn, url=None, instance_id=None, other_than=None):
    """The instance that already has this url or this UCM instance_id, if any."""
    same, params = [], {}
    if url is not None:
        same.append("url = :u")
        params["u"] = url
    if instance_id is not None:
        same.append("instance_id = :r")
        params["r"] = instance_id
    if not same:
        return None
    sql = f"SELECT id, name, url FROM instances WHERE ({' OR '.join(same)})"
    if other_than is not None:
        sql += " AND id <> :o"
        params["o"] = other_than
    found = conn.execute(text(sql + " ORDER BY id"), params).mappings().first()
    return dict(found) if found else None


def _json(value):
    return None if value is None else json.loads(value)


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(timespec="seconds") if epoch else None


def view(r, labels, detail=False):
    out = {
        "id": r["id"], "name": r["name"], "url": r["url"], "labels": labels, "trust_mode": r["trust_mode"],
        "has_key": bool(r["api_key_sealed"]), "key_prefix": r["key_prefix"], "key_scopes": _json(r["key_scopes"]),
        "key_networks": _json(r["key_networks"]), "key_expires_at": r["key_expires_at"],
        "instance_id": r["instance_id"], "generation": r["generation"], "version": r["version"], "ha": bool(r["ha"]),
        "created_at": _iso(r["created_at"]), "updated_at": _iso(r["updated_at"]),
    }
    if detail:
        out.update(public_key_sha256=r["pin"], fingerprint=r["cert_sha256"], ca_pem=r["ca_pem"])
    return out


def update(conn, ident, revision, values):
    """Apply `values` if the row is still at `revision`; False when another change came first."""
    sets = ", ".join(f"{k} = :{k}" for k in values)
    result = conn.execute(text(f"UPDATE instances SET {sets} WHERE id = :id AND revision = :rev"),
                          {**values, "id": ident, "rev": revision})
    return result.rowcount == 1
