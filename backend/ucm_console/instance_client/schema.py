"""The shape of what an instance answers, from the answers UCM recorded (contracts/).

`_kind` and the rule of `shape_errors` come from UCM, backend/tests/api_contract.py at commit b8e362459:
every key of the recorded answer must be in the received one with the same JSON type, recursively; a
key more passes. Here the rule runs on the union of the recorded cases of one route.
"""
import hashlib
import json
from pathlib import Path

CONTRACTS = Path(__file__).resolve().parent / "contracts"
STATE_CASES = ("system_instance", "system_instance_ha", "system_instance_ha_maintenance",
               "system_instance_database_down")
SCHEMA_VERSION = 1

# Null admitted where the recorded cases never hold it, each with what UCM says of it.
STATE_NULLABLE = {
    "cas.next_expiry": "API_REFERENCE.md, Instance State: `next_expiry` is the nearest end of an active CA; "
                       "without one, services/instance_state.py takes min() of no row: null",
    "update.available": "API_REFERENCE.md, Instance State: `update`: the verdict of the last scheduled update "
                        "check, all `null` before the first one",
    "update.latest_version": "same sentence; `latest_version` is set only when `available` is `true`",
    "update.checked_at": "same sentence: all `null` before the first one",
    "backup.last_archive_at": "API_REFERENCE.md, Instance State: when the newest archive was written "
                              "(`null` without one)",
    "backup.last_outcome": "API_REFERENCE.md, Instance State: the outcome of the last scheduled run "
                           "(`ok`, `failed`, `skipped`, `null` before the first)",
    "backup.last_outcome_at": "same sentence: `null` before the first",
    "health.maintenance": "API_REFERENCE.md, Instance State: `maintenance` (an HA cluster maintenance), "
                          "null otherwise",
    "database.server_version": "services/instance_state.py, _database: the version is None when the "
                               "driver reports none",
    "mode.nodes[].version": "models/cluster.py: `version` is a nullable column",
    "mode.nodes[].package_family": "models/cluster.py: `package_family` is a nullable column",
    "health.maintenance.node_id": "services/cluster_maintenance.py: a local restore reports no node_id",
}
VERIFY_NULLABLE = {
    "api_key.expires_at": "auth/key_scopes.py: utc_isoformat(api_key_expires_at), None for a key without "
                          "an expiry (models/api_key.py: `expires_at` is nullable)",
}
KEY_ROW_NULLABLE = {
    "expires_at": "models/api_key.py, to_dict: utc_isoformat(None) for a key without an expiry",
    "last_used_at": "models/api_key.py, to_dict: utc_isoformat(None) for a key never used",
}
# Leaves every recorded case holds null: the type they take when they are not null.
STATE_NULL_ONLY = {"health.maintenance.restored_at": "string"}
VERIFY_NULL_ONLY = {"user.custom_role_name": "string"}
# What `GET /api/v2/auth/verify` added with the generation that holds `api_key` (UCM 3.5 series);
# 3.1 to 3.4 answer without them.
VERIFY_RECENT_ONLY = ("api_key", "ca_scopes", "user.custom_role_name")


def _kind(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return {str: "string", list: "array", dict: "object"}[type(value)]


class Shape:
    """Types a value may take; for an object its fields and which are required; for an array its items."""

    def __init__(self):
        self.types = set()
        self.fields = {}
        self.required = None
        self.items = None

    def add(self, value):
        kind = _kind(value)
        self.types.add(kind)
        if kind == "object":
            keys = set(value)
            # a field is required when every recorded case whose parent is an object holds it
            self.required = keys if self.required is None else self.required & keys
            for key, item in value.items():
                self.fields.setdefault(key, Shape()).add(item)
        elif kind == "array":
            for item in value:
                if self.items is None:
                    self.items = Shape()
                self.items.add(item)
        return self

    def at(self, path):
        shape = self
        for part in path.split("."):
            if part.endswith("[]"):
                shape = shape.fields[part[:-2]].items
            else:
                shape = shape.fields[part]
        return shape

    def errors(self, actual, path="$"):
        kind = _kind(actual)
        if kind not in self.types:
            allowed = " or ".join(sorted(self.types))
            return [f"{path}: the contract has {allowed}, the instance {kind}"]
        errors = []
        if kind == "object":
            for key in sorted(self.required or ()):
                if key not in actual:
                    errors.append(f"{path}.{key}: not in the answer")
            for key, shape in self.fields.items():
                if key in actual:
                    errors.extend(shape.errors(actual[key], f"{path}.{key}"))
        elif kind == "array" and self.items is not None:
            for i, item in enumerate(actual):
                errors.extend(self.items.errors(item, f"{path}[{i}]"))
        return errors


def load(name):
    with open(CONTRACTS / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


def union(answers, nullable=(), null_only=None):
    shape = Shape()
    for answer in answers:
        shape.add(answer)
    for path in nullable:
        shape.at(path).types.add("null")
    for path, kind in (null_only or {}).items():
        shape.at(path).types.add(kind)
    return shape


def _without(answer, paths):
    answer = json.loads(json.dumps(answer))
    for path in paths:
        *parents, last = path.split(".")
        node = answer
        for part in parents:
            node = node[part]
        node.pop(last, None)
    return answer


def state_shape(cases=STATE_CASES):
    return union([load(c)["response"] for c in cases], STATE_NULLABLE, STATE_NULL_ONLY)


def verify_shape(recent=True):
    answer = load("auth_verify_api_key")["response"]
    if recent:
        return union([answer], VERIFY_NULLABLE, VERIFY_NULL_ONLY)
    return union([_without(answer, VERIFY_RECENT_ONLY)])


def key_row_shape():
    return union([load("account_apikey")["response"]], KEY_ROW_NULLABLE)


def source_digests():
    """{file: sha256} as contracts/SOURCE records them."""
    digests = {}
    for line in (CONTRACTS / "SOURCE").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, digest = line.split()
            digests[name] = digest
    return digests


def file_digest(name):
    return hashlib.sha256((CONTRACTS / name).read_bytes()).hexdigest()


STATE = state_shape()
VERIFY_RECENT = verify_shape(recent=True)
VERIFY_LEGACY = verify_shape(recent=False)
KEY_ROW = key_row_shape()
