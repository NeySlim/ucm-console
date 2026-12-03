"""The files of the container image, checked without Docker (the image itself is played by scripts/ci/image-smoke.sh)."""
import pathlib
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}(\s|$)")
SECRETISH = re.compile(r"PASSWORD|SECRET|TOKEN|ENCRYPTION_KEY|DATABASE_URL", re.I)
EMBEDDED_PASSWORD = re.compile(r"://[^:@/\s]+:(?!\$\{)[^@\s]+@")
COMPOSE_FILES = ("docker-compose.yml", "docker-compose.postgres.yml")


def ignored(text):
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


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


def test_dockerignore_excludes_state_and_secrets():
    entries = ignored((REPO / ".dockerignore").read_text())
    for needed in (".git", "**/node_modules", "**/*.db", ".env", "master.key", "https_key.pem", "**/*.pem",
                   "backend/tests"):
        assert needed in entries, f".dockerignore lacks {needed}"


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
