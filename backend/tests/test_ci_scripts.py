"""The CI scripts of scripts/ci/, each played on a throwaway tree, and the shape of the workflow."""
import os
import pathlib
import shutil
import subprocess

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
CI = REPO / "scripts" / "ci"
PIN = "a" * 40


def run(script, *args, env=None, cwd=None):
    full_env = {k: v for k, v in os.environ.items() if k != "CONSOLE_TEST_PG_URL"}
    full_env.update(env or {})
    return subprocess.run(
        ["bash", str(CI / script), *args], capture_output=True, text=True, env=full_env, cwd=cwd
    )


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def workflow(root, uses):
    write(root / ".github/workflows/t.yml", f"jobs:\n  a:\n    steps:\n      - {uses}\n")


def test_pinned_actions_pass(tmp_path):
    workflow(tmp_path, f"uses: actions/checkout@{PIN} # v7.0.1")
    write(tmp_path / ".github/actions/x/action.yml", "runs:\n  steps:\n    - uses: ./local\n")
    assert run("check-action-pins.sh", str(tmp_path)).returncode == 0


@pytest.mark.parametrize("uses", [
    "uses: actions/checkout@v4",
    f"uses: actions/checkout@{PIN}",
    "uses: actions/checkout@main # v4",
])
def test_unpinned_action_is_caught(tmp_path, uses):
    workflow(tmp_path, uses)
    result = run("check-action-pins.sh", str(tmp_path))
    assert result.returncode != 0
    assert "actions/checkout" in result.stderr


def test_the_repository_actions_are_pinned():
    assert run("check-action-pins.sh").returncode == 0


DIGEST = "sha256:" + "b" * 64
SERVICE = ("jobs:\n  a:\n    services:\n      postgres:\n        image: {image}\n"
           "    steps:\n      - uses: actions/checkout@" + PIN + " # v7.0.1\n")


@pytest.mark.parametrize("image,ok", [
    (f"postgres:16@{DIGEST} # 16.16", True),
    ("postgres:16", False),
    ("'postgres:16'", False),
    (f"postgres@{DIGEST}", False),
    ("postgres:16@sha256:abc # 16", False),
])
def test_service_image_is_pinned_by_digest(tmp_path, image, ok):
    write(tmp_path / ".github/workflows/t.yml", SERVICE.format(image=image))
    result = run("check-action-pins.sh", str(tmp_path))
    assert (result.returncode == 0) is ok, result.stderr
    if not ok:
        assert "postgres" in result.stderr


def test_checkout_keeps_no_credentials():
    wf = yaml.safe_load((REPO / ".github/workflows/tests.yml").read_text())
    checkouts = [step for job in wf["jobs"].values() for step in job["steps"]
                 if step.get("uses", "").startswith("actions/checkout@")]
    assert len(checkouts) == len(wf["jobs"])
    for step in checkouts:
        assert step.get("with", {}).get("persist-credentials") is False, step


def pg_tree(root, listed, body):
    write(root / "scripts/ci/pg-tests.txt", "# comment\n" + "".join(f"{n}\n" for n in listed))
    write(root / "backend/tests/test_db.py", body)
    write(root / "backend/tests/test_plain.py", "def test_x():\n    pass\n")


DB_TEST = "def test_x(\n    tmp_path,\n    client,\n):\n    pass\n"


def test_test_file_missing_from_pg_list_is_caught(tmp_path):
    pg_tree(tmp_path, [], DB_TEST)
    result = run("check-pg-list.sh", str(tmp_path))
    assert result.returncode != 0
    assert "tests/test_db.py" in result.stderr
    assert "test_plain" not in result.stderr


def test_listed_test_file_passes_and_a_ghost_entry_is_caught(tmp_path):
    pg_tree(tmp_path, ["tests/test_db.py"], DB_TEST)
    assert run("check-pg-list.sh", str(tmp_path)).returncode == 0
    pg_tree(tmp_path, ["tests/test_db.py", "tests/test_gone.py"], DB_TEST)
    assert run("check-pg-list.sh", str(tmp_path)).returncode != 0


def test_the_repository_pg_list_is_complete():
    assert run("check-pg-list.sh").returncode == 0


INDIRECT_SUPPORT = (
    "import pytest\n\n\n@pytest.fixture\ndef app(config):\n    return config\n\n\n"
    "@pytest.fixture\ndef auth(app, monkeypatch):\n    return app\n\n\n"
    "@pytest.fixture(name='operator')\ndef _operator(auth):\n    return auth\n"
)


@pytest.mark.parametrize("body", [
    "def test_x(auth):\n    pass\n",
    "def test_x(operator):\n    pass\n",
    "import pytest\n\n\n@pytest.fixture\ndef admin(auth):\n    return auth\n\n\ndef test_x(admin):\n    pass\n",
    "import pytest\n\n\n@pytest.mark.usefixtures('auth')\ndef test_x():\n    pass\n",
    "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _base(app):\n    pass\n\n\ndef test_x():\n    pass\n",
    "import pytest\n\n\n@pytest.mark.usefixtures('app')\nclass TestX:\n    def test_x(self):\n        pass\n",
    "import pytest\n\npytestmark = pytest.mark.usefixtures('auth')\n\n\ndef test_x():\n    pass\n",
    "import pytest\n\npytestmark = [pytest.mark.slow, pytest.mark.usefixtures('app')]\n\n\ndef test_x():\n    pass\n",
], ids=["support-fixture", "renamed-fixture", "local-fixture", "usefixtures", "autouse-fixture", "class-mark",
        "module-mark", "module-mark-list"])
def test_indirect_database_fixture_is_caught(tmp_path, body):
    pg_tree(tmp_path, [], body)
    write(tmp_path / "backend/tests/support/auth.py", INDIRECT_SUPPORT)
    write(tmp_path / "backend/tests/conftest.py", "from tests.support.auth import auth  # noqa: F401\n")
    result = run("check-pg-list.sh", str(tmp_path))
    assert result.returncode != 0
    assert "tests/test_db.py" in result.stderr
    assert "test_plain" not in result.stderr


def test_autouse_fixture_without_database_is_not_counted(tmp_path):
    body = "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _env(tmp_path):\n    pass\n\n\ndef test_x():\n    pass\n"
    pg_tree(tmp_path, [], body)
    assert run("check-pg-list.sh", str(tmp_path)).returncode == 0


def test_unlisting_an_auth_test_is_caught(tmp_path):
    shutil.copytree(REPO / "backend/tests", tmp_path / "backend/tests")
    listed = (REPO / "scripts/ci/pg-tests.txt").read_text().splitlines()
    assert "tests/test_auth_session.py" in listed
    write(tmp_path / "scripts/ci/pg-tests.txt",
          "".join(f"{line}\n" for line in listed if line != "tests/test_auth_session.py"))
    result = run("check-pg-list.sh", str(tmp_path))
    assert result.returncode != 0
    assert "tests/test_auth_session.py" in result.stderr


def lock_tree(root):
    for name in ("requirements.txt", "requirements-dev.txt", "requirements.lock", "requirements-dev.lock"):
        write(root / "backend" / name, (REPO / "backend" / name).read_text())


def test_committed_locks_are_current(tmp_path):
    lock_tree(tmp_path)
    assert run("check-locks.sh", str(tmp_path)).returncode == 0


def test_stale_lock_is_caught(tmp_path):
    lock_tree(tmp_path)
    req = tmp_path / "backend/requirements.txt"
    req.write_text(req.read_text() + "itsdangerous==2.2.0\n")
    result = run("check-locks.sh", str(tmp_path))
    assert result.returncode != 0
    assert "stale" in result.stderr


def test_unfolded_fragment_is_caught(tmp_path):
    lock_tree(tmp_path)
    write(tmp_path / "backend/requirements.d/B2.txt", "requests==2.0.0\n")
    write(tmp_path / "backend/requirements.d/README", "notes\n")
    result = run("check-locks.sh", str(tmp_path))
    assert result.returncode != 0
    assert "B2.txt" in result.stderr


def test_lock_script_reproduces_the_committed_locks(tmp_path):
    if not shutil.which("uv"):
        pytest.skip("uv is not installed")
    lock_tree(tmp_path)
    result = run("lock.sh", str(tmp_path))
    if result.returncode != 0 and "resolve" in result.stderr.lower() + result.stdout.lower():
        pytest.skip("the package index is not reachable")
    assert result.returncode == 0, result.stderr
    for name in ("requirements.lock", "requirements-dev.lock"):
        assert (tmp_path / "backend" / name).read_text() == (REPO / "backend" / name).read_text()


def test_em_dash_in_docs_is_caught(tmp_path):
    write(tmp_path / "README.md", "plain\n")
    write(tmp_path / "docs/a.md", "ok\n")
    assert run("check-public-text.sh", str(tmp_path)).returncode == 0
    write(tmp_path / "docs/a.md", "a \u2014 b\n")
    result = run("check-public-text.sh", str(tmp_path))
    assert result.returncode != 0
    assert "docs/a.md" in result.stderr


def test_co_authored_by_in_branch_commits_is_caught(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(tmp_path)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "feat: a\n\nCo-authored-by: x <x@example.org>"], check=True)
    assert run("check-public-text.sh", str(tmp_path)).returncode != 0


def test_the_repository_text_is_clean():
    assert run("check-public-text.sh", env={"BASE": "HEAD"}).returncode == 0


def test_pg_script_refuses_without_the_database_variable():
    result = run("pg.sh")
    assert result.returncode != 0
    assert "CONSOLE_TEST_PG_URL" in result.stderr


def test_workflow_calls_the_ci_scripts():
    wf = yaml.safe_load((REPO / ".github/workflows/tests.yml").read_text())
    triggers = wf.get("on", wf.get(True))
    assert "pull_request" in triggers and "pull_request_target" not in triggers
    assert wf["permissions"] == {"contents": "read"}
    assert set(wf["jobs"]) == {"backend-sqlite", "backend-postgres", "frontend", "hygiene"}
    for name, job in wf["jobs"].items():
        runs = " ".join(step.get("run", "") for step in job["steps"])
        assert "scripts/ci/" in runs, name
        for token in runs.split():
            if token.startswith("scripts/ci/"):
                assert (REPO / token).is_file(), token
    assert "scripts/ci/pg.sh" in " ".join(s.get("run", "") for s in wf["jobs"]["backend-postgres"]["steps"])
    assert "CONSOLE_TEST_PG_URL" in wf["jobs"]["backend-postgres"]["env"]
    for job in wf["jobs"].values():
        assert "secrets" not in str(job)
