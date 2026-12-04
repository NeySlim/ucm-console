"""Writes what scripts/ci/bench.sh starts: the compose file of the plan's UCM instances, their secrets, and what
the seed and test containers read. Standard library only: it runs with the host's python3.

  python3 -I compose.py <plan.json> <out directory> <prefix> <label key=value> [dev image]

Every container, network and volume is named after the prefix and carries the label; no port is published and the
network is internal. Secrets go to files of mode 0600 (0444 for the admin password files the instances mount),
never into the compose file.
"""
import json
import os
import re
import secrets
import sys

UCM = "neyslim/ultimate-ca-manager"
POSTGRES = "postgres:16@sha256:63e83b5a3dc36a917dccb76fe1bd2ac51f1ec9c1deb47ff20d4f04233bf6eae9"
HAPROXY = "haproxy:3.0@sha256:ed8cd8bb21e0ee0a5196aa97c5c3077f57a9213a4fd2d3a1b196486e25a65c1c"
# the first release whose verify answer holds the `api_key` block, and the first with the state route
RECENT_FROM = (3, 5)
SUPPORTED_FROM = (3, 1)
NAME_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")
TAG_RE = re.compile(r"^[0-9]+\.[0-9]+(\.[0-9]+)?$")
TEST_RE = re.compile(r"^tests/[A-Za-z0-9_./-]+\.py(::[A-Za-z0-9_\[\].-]+)*$")
JOURNEY_RE = re.compile(r"^e2e/[A-Za-z0-9_./-]+\.spec\.js$")
HEALTH = ["CMD", "curl", "-fsk", "-o", "/dev/null", "https://127.0.0.1:8443/api/health"]
UCM_PORT = 8443


class PlanError(ValueError):
    pass


def newest(lock):
    """The newest published tag of images.lock: what the `dev` instance runs when no image is given."""
    if not lock:
        raise PlanError("the dev instance needs an image or scripts/bench/images.lock")
    best = max(lock, key=lambda t: tuple(int(p) for p in t.split(".")))
    if tuple(int(p) for p in best.split(".")[:2]) < RECENT_FROM:
        raise PlanError(f"the newest tag of images.lock ({best}) is older than the recent generation")
    return best


def generation(image):
    """`recent`, `legacy` (SUPPORTED_FROM up to RECENT_FROM) or `unsupported` (before 3.1), read from the plan's image, never from UCM."""
    if image == "dev":
        return "recent"
    if not TAG_RE.match(image):
        raise PlanError(f"image {image!r} is neither dev nor a published version (X.Y): latest moves, it is refused")
    version = tuple(int(p) for p in image.split(".")[:2])
    if version < SUPPORTED_FROM:
        return "unsupported"
    return "recent" if version >= RECENT_FROM else "legacy"


def load(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if not isinstance(plan, dict) or set(plan) - {"instances", "console", "tests", "journey"}:
        raise PlanError("the plan holds instances, console, tests and journey only")
    instances = plan.get("instances")
    if not isinstance(instances, list) or not instances:
        raise PlanError("the plan names at least one instance")
    names = set()
    for inst in instances:
        if not isinstance(inst, dict) or set(inst) - {"name", "image", "database", "nodes"}:
            raise PlanError("an instance holds name, image, database and nodes only")
        name = inst.get("name", "")
        if not NAME_RE.match(str(name)) or name in names or name in ("tests", "seed"):
            raise PlanError(f"bad or repeated instance name {name!r}")
        names.add(name)
        inst.setdefault("database", "sqlite")
        inst.setdefault("nodes", 1)
        if inst["database"] not in ("sqlite", "postgres"):
            raise PlanError("database is sqlite or postgres")
        if not isinstance(inst["nodes"], int) or not 1 <= inst["nodes"] <= 3:
            raise PlanError("nodes is 1 to 3")
        if inst["nodes"] > 1 and inst["database"] != "postgres":
            raise PlanError("several nodes need database postgres")
        inst["generation"] = generation(str(inst.get("image", "")))
    tests = plan.get("tests", [])
    if not isinstance(tests, list) or not all(isinstance(t, str) and TEST_RE.match(t) for t in tests):
        raise PlanError("tests are paths tests/...py[::name]")
    journey = plan.get("journey", "")
    if not isinstance(journey, str) or (journey and not JOURNEY_RE.match(journey)):
        raise PlanError("journey is a Playwright spec of the frontend: e2e/...spec.js")
    return plan


def _secret_file(path, text, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def _fernet():
    import base64
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


HAPROXY_CFG = """global
  log stdout format raw local0
resolvers docker
  nameserver dns 127.0.0.11:53
  hold valid 2s
defaults
  mode http
  option forwardfor
  timeout connect 5s
  timeout client 60s
  timeout server 60s
  option redispatch
  retries 3
frontend https
  bind :8443 ssl crt /certs/lb.pem
  http-request set-header X-Forwarded-Proto https
  default_backend ucm
backend ucm
  balance roundrobin
  option httpchk
  http-check send meth GET uri /health/ready
  http-check expect status 200
  default-server check check-ssl ssl verify none inter 2s fall 3 rise 2 resolvers docker init-addr last,libc,none
"""


def read_lock(path):
    """The digests of images.lock as {tag: "sha256:..."}; empty when the file is absent."""
    digests = {}
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return digests
    for line in lines:
        parts = line.split("#", 1)[0].split()
        if len(parts) == 2 and TAG_RE.match(parts[0]) and re.fullmatch(r"sha256:[0-9a-f]{64}", parts[1]):
            digests[parts[0]] = parts[1]
    return digests


def build(plan, out, prefix, label, dev_image=None, lock=None):
    """Write the files into `out`; return the compose document. A tag the lock knows is pulled by its digest."""
    lock = lock or {}
    key, _, value = label.partition("=")
    labels = {key: value}
    network = f"{prefix}-net"
    services, volumes, instances, targets, images, ucm_nodes = {}, {}, {}, {}, set(), []
    env_tests = {"BENCH_ADMIN_USERNAME": "admin", "BENCH_CHANNEL": "/channel", "BENCH_SEED": "/bench/seed.json"}
    scrub = []

    def volume(name):
        volumes[name] = {"name": f"{prefix}-{name}", "labels": labels}
        return name

    def service(name, image, aliases=(), **extra):
        images.add(image)
        services[name] = {"image": image, "container_name": f"{prefix}-{name}", "labels": labels,
                          "networks": {"bench": {"aliases": [name, *aliases]}}, "restart": "no",
                          "security_opt": ["no-new-privileges:true"], **extra}
        return services[name]

    for inst in plan["instances"]:
        name = inst["name"]
        tag = newest(lock) if inst["image"] == "dev" and not dev_image else inst["image"]
        image = dev_image if inst["image"] == "dev" and dev_image else \
            f"{UCM}:{tag}" + (f"@{lock[tag]}" if tag in lock else "")
        password = secrets.token_urlsafe(18)
        scrub.append(password)
        _secret_file(os.path.join(out, f"{name}.pw"), password, 0o444)
        env_tests[f"BENCH_{name.upper()}_ADMIN_PASSWORD"] = password
        common = {"UCM_INITIAL_ADMIN_PASSWORD_FILE": "/run/secrets/ucm_admin_password", "HSM_AUTO_INIT": "false",
                  "UCM_LOG_LEVEL": "INFO"}
        depends = {}
        if inst["database"] == "postgres":
            db = f"{name}-db"
            db_password = secrets.token_urlsafe(18)
            scrub.append(db_password)
            _secret_file(os.path.join(out, f"{db}.env"),
                         f"POSTGRES_USER=ucm\nPOSTGRES_DB=ucm\nPOSTGRES_PASSWORD={db_password}\n")
            service(db, POSTGRES, env_file=[f"{db}.env"], tmpfs=["/var/lib/postgresql/data:rw,size=2g"],
                    mem_limit="2g", healthcheck={"test": ["CMD-SHELL", "pg_isready -U ucm -d ucm -h 127.0.0.1"],
                                                 "interval": "2s", "timeout": "5s", "retries": 60})
            common["DATABASE_URL"] = f"postgresql://ucm:{db_password}@{db}:5432/ucm"
            depends[db] = {"condition": "service_healthy"}
        if inst["nodes"] > 1:
            shared = [_fernet(), _fernet(), secrets.token_hex(32)]
            scrub.extend(shared)
            common.update(UCM_HA="1", KEY_ENCRYPTION_KEY=shared[0], UCM_DB_ENCRYPTION_KEY=shared[1],
                          UCM_SECRET_KEY=shared[2])
        nodes = [name] if inst["nodes"] == 1 else [f"{name}-{k}" for k in range(1, inst["nodes"] + 1)]
        for k, node in enumerate(nodes):
            env = {**common, "UCM_FQDN": node, **({"UCM_NODE_ID": node} if inst["nodes"] > 1 else {})}
            _secret_file(os.path.join(out, f"{node}.env"), "".join(f"{a}={b}\n" for a, b in env.items()))
            # the nodes of a cluster start one after the other, as UCM's HA guide asks
            after = dict(depends)
            if k:
                after[nodes[k - 1]] = {"condition": "service_healthy"}
            # a second name of a single node: the same instance under another address
            service(node, image, aliases=() if inst["nodes"] > 1 else (f"alt-{node}",), env_file=[f"{node}.env"],
                    mem_limit="3g", cpus=2, pids_limit=4096,
                    stop_grace_period="45s", depends_on=after or None,
                    volumes=[f"{volume(node + '-data')}:/opt/ucm/data", f"{volume(node + '-etc')}:/etc/ucm",
                             f"./{name}.pw:/run/secrets/ucm_admin_password:ro"],
                    healthcheck={"test": HEALTH, "interval": "5s", "timeout": "10s", "retries": 5,
                                 "start_period": "600s"})
            if services[node]["depends_on"] is None:
                del services[node]["depends_on"]
            ucm_nodes.append({"service": node, "instance": name, "database": inst["database"],
                              "generation": inst["generation"]})
            targets[node] = [node]
        if inst["nodes"] > 1:
            with open(os.path.join(out, f"{name}-haproxy.cfg"), "w", encoding="ascii") as f:
                f.write(HAPROXY_CFG + "".join(f"  server {n} {n}:{UCM_PORT}\n" for n in nodes))
            service(name, HAPROXY, volumes=[f"./{name}-haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro",
                                          f"./{name}-lb.pem:/certs/lb.pem:ro"],
                    depends_on={n: {"condition": "service_healthy"} for n in nodes},
                    healthcheck={"test": ["CMD", "haproxy", "-c", "-q", "-f", "/usr/local/etc/haproxy/haproxy.cfg"],
                                 "interval": "10s", "timeout": "5s", "retries": 3})
        targets[name] = nodes
        url = f"https://{name}:{UCM_PORT}"
        instances[name] = {"url": url, "nodes": [f"https://{n}:{UCM_PORT}" for n in nodes], "image": inst["image"],
                           "alias_url": None if inst["nodes"] > 1 else f"https://alt-{name}:{UCM_PORT}",
                           "database": inst["database"], "generation": inst["generation"],
                           "balancer": inst["nodes"] > 1}
    env_tests["BENCH_INSTANCES"] = json.dumps(instances, separators=(",", ":"))
    with open(os.path.join(out, "instances.json"), "w", encoding="ascii") as f:
        json.dump(instances, f)
    doc = {"name": prefix, "services": services, "volumes": volumes,
           "networks": {"bench": {"name": network, "internal": True, "labels": labels}}}
    with open(os.path.join(out, "compose.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    _secret_file(os.path.join(out, "tests.env"), "".join(f"{a}={b}\n" for a, b in env_tests.items()))
    _secret_file(os.path.join(out, "scrub.txt"), "".join(s + "\n" for s in scrub))
    with open(os.path.join(out, "targets.txt"), "w", encoding="ascii") as f:
        f.writelines(f"{n} {' '.join(t)}\n" for n, t in sorted(targets.items()))
    with open(os.path.join(out, "nodes.json"), "w", encoding="ascii") as f:
        json.dump(ucm_nodes, f)
    with open(os.path.join(out, "images.txt"), "w", encoding="ascii") as f:
        f.writelines(f"{i}\n" for i in sorted(images))
    with open(os.path.join(out, "balancers.txt"), "w", encoding="ascii") as f:
        f.writelines(f"{i['name']}\n" for i in plan["instances"] if i["nodes"] > 1)
    with open(os.path.join(out, "tests.txt"), "w", encoding="ascii") as f:
        f.writelines(f"{t}\n" for t in plan.get("tests", []))
    with open(os.path.join(out, "journey.txt"), "w", encoding="ascii") as f:
        f.write(plan.get("journey", "") + "\n")
    return doc


def main(argv):
    if len(argv) not in (5, 6):
        sys.exit(__doc__)
    try:
        lock = read_lock(os.path.join(os.path.dirname(os.path.abspath(argv[1])), "images.lock"))
        build(load(argv[1]), argv[2], argv[3], argv[4], argv[5] if len(argv) == 6 and argv[5] else None, lock)
    except (PlanError, OSError, ValueError) as exc:
        sys.exit(f"bench plan: {exc}")


if __name__ == "__main__":
    main(sys.argv)
