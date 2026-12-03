"""The files of the container image, checked without Docker (the image itself is played by scripts/ci/image-smoke.sh)."""
import pathlib
import posixpath
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}(\s|$)")
SECRETISH = re.compile(r"PASSWORD|SECRET|TOKEN|ENCRYPTION_KEY|DATABASE_URL", re.I)
EMBEDDED_PASSWORD = re.compile(r"://[^:@/\s]+:(?!\$\{)[^@\s]+@")
COMPOSE_FILES = ("docker-compose.yml", "docker-compose.postgres.yml")


def unpinned_from(dockerfile):
    """The FROM lines whose image is not a stage of the same file and carries no digest."""
    stages, bad = set(), []
    for line in dockerfile.splitlines():
        m = re.match(r"\s*FROM\s+(\S+)(?:\s+AS\s+(\S+))?", line, re.I)
        if not m:
            continue
        if m.group(1) not in stages and not DIGEST.search(m.group(1) + " "):
            bad.append(line.strip())
        if m.group(2):
            stages.add(m.group(2))
    return bad


def unpinned_compose_images(compose):
    bad = []
    for name, service in (compose.get("services") or {}).items():
        image = service.get("image", "")
        # the console's own image is a variable with a local default: it is built, not pulled
        if image and not image.startswith("${") and not DIGEST.search(image + " "):
            bad.append(f"{name}: {image}")
    return bad


def clear_secrets(compose):
    """The environment entries that carry a secret as a literal instead of a ${VARIABLE} reference."""
    bad = []
    for name, service in (compose.get("services") or {}).items():
        env = service.get("environment") or {}
        if isinstance(env, list):
            env = dict(item.split("=", 1) for item in env)
        for key, value in env.items():
            value = "" if value is None else str(value)
            if EMBEDDED_PASSWORD.search(value):
                bad.append(f"{name}.{key}")
            elif SECRETISH.search(key) and value and "${" not in value:
                bad.append(f"{name}.{key}")
    return bad


def dockerignore_patterns(text):
    """The lines as Docker reads them: '#' only at the start, trimmed, '!' exceptions, cleaned, relative."""
    patterns = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        pattern = line.strip()
        exclusion = pattern.startswith("!")
        if exclusion:
            pattern = pattern[1:].strip()
        pattern = posixpath.normpath(pattern).lstrip("/") if pattern else pattern
        patterns.append((exclusion, pattern_regex(pattern)))
    return patterns


def pattern_regex(pattern):
    """Docker's translation: '**/' any directories (even none), '**' at the end anything, '*' and '?' stop at
    '/', '\\' escapes; character classes are refused here rather than translated half right."""
    out, i = "^", 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "*" and pattern[i + 1:i + 2] == "*":
            i += 2
            if pattern[i:i + 1] == "/":
                i += 1
            out += ".*" if i == len(pattern) else "(.*/)?"
            continue
        if ch == "*":
            out += "[^/]*"
        elif ch == "?":
            out += "[^/]"
        elif ch == "\\" and i + 1 < len(pattern):
            i += 1
            out += re.escape(pattern[i])
        elif ch in "[]":
            raise ValueError(f"character classes are not translated by this test: {pattern}")
        else:
            out += re.escape(ch)
        i += 1
    return re.compile(out + "$")


def excluded(patterns, path):
    """Docker's rule: the last pattern that matches the path or one of its parent directories decides."""
    parents = path.split("/")[:-1]
    candidates = [path] + ["/".join(parents[:n]) for n in range(1, len(parents) + 1)]
    result = False
    for exclusion, regex in patterns:
        if exclusion != result:
            continue
        if any(regex.match(c) for c in candidates):
            result = not exclusion
    return result


def build_context(root, patterns):
    """The files that `docker build` sends from `root`."""
    sent = set()
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not excluded(patterns, rel):
            sent.add(rel)
    return sent


def test_dockerignore_matcher_follows_docker():
    p = dockerignore_patterns("# c\n.env\n**/*.db\nbackend/tests\n!backend/tests/keep\n/abs\n")
    assert excluded(p, ".env") and not excluded(p, "frontend/.env")
    assert excluded(p, "a/b/x.db") and excluded(p, "x.db") and not excluded(p, "x.dbx")
    assert excluded(p, "backend/tests/t.py") and not excluded(p, "backend/tests/keep")
    assert excluded(p, "abs/f") and not excluded(p, "x/abs")
    assert excluded(dockerignore_patterns("a*\n"), "a/b") and excluded(dockerignore_patterns("**\n"), "x/y")


def test_dockerignore_excludes_state_and_secrets_in_every_directory(tmp_path):
    patterns = dockerignore_patterns((REPO / ".dockerignore").read_text())
    kept = {"backend/ucm_console/app.py", "frontend/src/main.jsx", "frontend/package.json", "Dockerfile",
            "docker/entrypoint.sh"}
    secret = set()
    for top in ("", "backend/", "frontend/", "docker/"):
        secret |= {top + name for name in (".env", ".env.local", "master.key", "master.key.new", "console.db",
                                           "console.db-wal", "https_key.pem", "https_cert.pem",
                                           ".venv/bin/python", "node_modules/x/index.js", ".git/config")}
    secret |= {"backend/tests/test_x.py", "frontend/e2e/x.spec.js", "backend/ucm_console/__pycache__/a.pyc"}
    for rel in kept | secret:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x")
    sent = build_context(tmp_path, patterns)
    assert sent & secret == set()
    assert kept <= sent


def test_base_images_are_pinned_by_digest():
    assert unpinned_from((REPO / "Dockerfile").read_text()) == []
    for name in COMPOSE_FILES:
        compose = yaml.safe_load((REPO / name).read_text())
        assert unpinned_compose_images(compose) == [], name
    assert unpinned_from("FROM python:3.13-slim\n") == ["FROM python:3.13-slim"]
    assert unpinned_from("FROM node:24@sha256:" + "a" * 64 + " AS ui\nFROM ui\n") == []
    assert unpinned_compose_images({"services": {"db": {"image": "postgres:16"}}}) == ["db: postgres:16"]


def test_compose_files_hold_no_password():
    for name in COMPOSE_FILES:
        compose = yaml.safe_load((REPO / name).read_text())
        assert clear_secrets(compose) == [], name
    pg = yaml.safe_load((REPO / "docker-compose.postgres.yml").read_text())
    # no default for the password: the start is refused when it is not given
    assert ":?" in pg["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"]
    assert ":?" in pg["services"]["console"]["environment"]["CONSOLE_DATABASE_URL"]
    leaking = {"services": {"c": {"environment": {"CONSOLE_DATABASE_URL": "postgresql://u:hunter2@db/x"}}}}
    assert clear_secrets(leaking) == ["c.CONSOLE_DATABASE_URL"]
    assert clear_secrets({"services": {"c": {"environment": ["POSTGRES_PASSWORD=hunter2"]}}}) == ["c.POSTGRES_PASSWORD"]


def test_entrypoint_creates_no_account():
    script = (REPO / "docker" / "entrypoint.sh").read_text()
    assert script.startswith("#!/bin/sh")
    for word in ("create-admin", "create_admin", "operator", "store.create"):
        assert word not in script
    assert 'exec python -m ucm_console "$@"' in script


def test_dockerfile_runs_unprivileged_from_the_locks():
    text = (REPO / "Dockerfile").read_text()
    user = re.findall(r"^USER\s+(\S+)", text, re.M)
    assert user and user[-1].split(":")[0].isdigit() and int(user[-1].split(":")[0]) > 0
    assert "--require-hashes -r /tmp/requirements.lock" in text
    assert "requirements-dev" not in text
    assert "backend/tests" not in text and "COPY backend/ " not in text
    assert len(re.findall(r"^EXPOSE\s", text, re.M)) == 1
    assert re.search(r"^HEALTHCHECK\s", text, re.M)
