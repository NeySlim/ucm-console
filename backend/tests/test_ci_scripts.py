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
    assert set(wf["jobs"]) == {"backend-sqlite", "backend-postgres", "frontend", "hygiene", "e2e", "fleet-bench", "image"}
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


def _bench_tree(tmp_path, lock=None, plan=None, doc=None):
    for rel in ("scripts/bench/plan.json", "scripts/bench/images.lock", "docs/COMPATIBILITY.md"):
        write(tmp_path / rel, (REPO / rel).read_text())
    for rel, text in (("scripts/bench/images.lock", lock), ("scripts/bench/plan.json", plan),
                      ("docs/COMPATIBILITY.md", doc)):
        if text is not None:
            write(tmp_path / rel, text)
    return tmp_path


def _lock_without(tag):
    return "".join(l + "\n" for l in (REPO / "scripts/bench/images.lock").read_text().splitlines()
                   if not l.startswith(tag + " "))


def test_bench_images_of_the_repository_are_pinned():
    assert run("check-bench-images.sh").returncode == 0


@pytest.mark.parametrize("lock", [
    lambda: _lock_without("3.4"),
    lambda: _lock_without("3.1"),
    lambda: _lock_without("3.0"),
    lambda: _lock_without("3.4") + "3.4 sha256:abc\n",
    lambda: _lock_without("3.4") + "3.4 " + "b" * 64 + "\n",
    lambda: _lock_without("3.5"),
])
def test_bench_image_without_digest_is_caught(tmp_path, lock):
    result = run("check-bench-images.sh", str(_bench_tree(tmp_path, lock=lock())))
    assert result.returncode != 0


def test_oldest_bench_image_is_the_documented_minimum(tmp_path):
    plan = (REPO / "scripts/bench/plan.json").read_text()
    # an older instance than the announced minimum, or a minimum raised past the plan
    assert run("check-bench-images.sh", str(_bench_tree(tmp_path / "a", plan=plan.replace('"3.1"', '"3.4"')))).returncode != 0
    doc = (REPO / "docs/COMPATIBILITY.md").read_text().replace("| 3.1 to 3.4 |", "| 3.2 to 3.4 |")
    result = run("check-bench-images.sh", str(_bench_tree(tmp_path / "b", doc=doc)))
    assert result.returncode != 0 and "documented minimum" in result.stderr
    assert run("check-bench-images.sh", str(_bench_tree(tmp_path / "c"))).returncode == 0


def test_legacy_image_is_not_the_documented_minimum(tmp_path):
    plan = (REPO / "scripts/bench/plan.json").read_text()
    legacy = plan.replace('{"name": "legacy", "image": "3.0"', '{"name": "legacy", "image": "3.1"')
    assert legacy != plan
    result = run("check-bench-images.sh", str(_bench_tree(tmp_path, plan=legacy)))
    assert result.returncode != 0 and "legacy" in result.stderr


def _all_workflows():
    for path in sorted((REPO / ".github/workflows").glob("*.yml")):
        yield path.name, yaml.safe_load(path.read_text())


def test_new_jobs_call_the_ci_scripts_and_hold_no_secret():
    workflows = dict(_all_workflows())
    for name, wf in workflows.items():
        assert wf["permissions"] == {"contents": "read"}, name
    jobs = {**workflows["tests.yml"]["jobs"], **workflows["nightly.yml"]["jobs"]}
    scripts = {"e2e": "scripts/ci/e2e.sh", "fleet-bench": "scripts/ci/bench.sh", "image": "scripts/ci/image-smoke.sh",
               "latest-ucm": "scripts/ci/bench.sh"}
    for job, script in scripts.items():
        runs = " ".join(step.get("run", "") for step in jobs[job]["steps"])
        assert script in runs, job
        assert "secrets" not in str(jobs[job]) and "GITHUB_TOKEN" not in str(jobs[job]), job
        assert "container" not in jobs[job], job
        assert 0 < jobs[job]["timeout-minutes"] <= 60, job
    assert "scripts/ci/scan-image.sh" in " ".join(s.get("run", "") for s in jobs["image"]["steps"])
    assert "CONSOLE_E2E_MODE" in str(jobs["e2e"]) and "fleet" in str(jobs["e2e"])
    for job in ("fleet-bench", "latest-ucm"):
        bench = next(s for s in jobs[job]["steps"] if "scripts/ci/bench.sh" in s.get("run", ""))
        assert bench["env"]["BENCH_REQUIRED"] == "1"
    uploads = [s for s in jobs["e2e"]["steps"] if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert [u["if"] for u in uploads] == ["failure()"]
    nightly_on = workflows["nightly.yml"].get("on", workflows["nightly.yml"].get(True))
    assert set(nightly_on) == {"schedule", "workflow_dispatch"}


def test_no_job_mounts_the_docker_socket():
    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                yield str(key)
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)
        else:
            yield str(node)
    for name, wf in _all_workflows():
        for job, body in wf["jobs"].items():
            assert not any("docker.sock" in text for text in walk(body)), (name, job)
            assert "volumes" not in body.get("container", {}) and "options" not in body.get("container", {}), job
            for service in body.get("services", {}).values():
                assert "volumes" not in service, job
                assert "docker.sock" not in str(service.get("options", "")), job


def test_scan_refuses_an_expired_or_malformed_exception(tmp_path):
    tar = tmp_path / "image.tar"
    tar.write_bytes(b"")
    for line in ("CVE-2099-0001 2000-01-01 expired", "CVE-2099-0002 soon no date"):
        exceptions = tmp_path / "exceptions.txt"
        exceptions.write_text(line + "\n")
        result = run("scan-image.sh", str(tar), env={"CONSOLE_VULN_EXCEPTIONS": str(exceptions)})
        assert result.returncode != 0
        assert "scan-image: " in result.stderr


def test_a_job_named_image_is_not_taken_for_an_image(tmp_path):
    write(tmp_path / ".github/workflows/t.yml", "jobs:\n  image:\n    steps:\n      - uses: actions/checkout@" + PIN + " # v7.0.1\n")
    assert run("check-action-pins.sh", str(tmp_path)).returncode == 0


FAKE_SCAN_DOCKER = """#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_DOCKER_ARGS"
for a in "$@"; do case $a in *:/work) stat -c %a "${a%:/work}" > "$FAKE_DOCKER_ARGS.mode";; esac; done
exit 0
"""


def _scan(tmp_path, expiry, today=None):
    tmp_path.mkdir(exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    write(bin_dir / "docker", FAKE_SCAN_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    if today:
        write(bin_dir / "date", f"#!/bin/sh\necho {today}\n")
        (bin_dir / "date").chmod(0o755)
    tar = tmp_path / "image.tar"
    tar.write_bytes(b"")
    exceptions = tmp_path / "exceptions.txt"
    exceptions.write_text(f"CVE-2099-0003 {expiry} reason\n")
    args = tmp_path / "args.txt"
    result = run("scan-image.sh", str(tar), env={
        "CONSOLE_VULN_EXCEPTIONS": str(exceptions), "FAKE_DOCKER_ARGS": str(args),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
    return result, args


def _in_days(n):
    import datetime
    return (datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=n)).isoformat()


def test_scan_container_runs_as_the_caller(tmp_path):
    result, args = _scan(tmp_path, _in_days(30))
    assert result.returncode == 0, result.stderr
    lines = args.read_text().splitlines()
    assert lines[lines.index("--user") + 1] == f"{os.getuid()}:{os.getgid()}"


def test_scan_work_directory_is_private(tmp_path):
    result, args = _scan(tmp_path, _in_days(30))
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "args.txt.mode").read_text().strip() == "700"


def test_scan_refuses_an_exception_past_ninety_days(tmp_path):
    # the day of the scan is fixed: a run across UTC midnight cannot turn 91 days into 90
    ok, _ = _scan(tmp_path / "a", "2027-03-04", today="2026-12-04")
    assert ok.returncode == 0, ok.stderr
    result, args = _scan(tmp_path / "b", "2027-03-05", today="2026-12-04")
    assert result.returncode != 0 and not args.exists()
    assert "more than 90 days after today" in result.stderr


def test_scan_refuses_an_impossible_date(tmp_path):
    result, args = _scan(tmp_path, "2027-02-30", today="2026-12-04")
    assert result.returncode != 0 and not args.exists()
    assert "not a date" in result.stderr


def test_bench_jobs_allow_user_namespaces_before_the_bench():
    workflows = dict(_all_workflows())
    for wf, job in (("tests.yml", "fleet-bench"), ("nightly.yml", "latest-ucm")):
        steps = workflows[wf]["jobs"][job]["steps"]
        runs = [s.get("run", "") for s in steps]
        sysctl = next(i for i, r in enumerate(runs) if "kernel.apparmor_restrict_unprivileged_userns=0" in r)
        bench = next(i for i, r in enumerate(runs) if "scripts/ci/bench.sh" in r)
        assert sysctl < bench, job
        assert runs[sysctl].startswith("sudo sysctl -w"), job


def test_e2e_job_installs_chromium_with_its_system_libraries():
    steps = dict(_all_workflows())["tests.yml"]["jobs"]["e2e"]["steps"]
    runs = [s.get("run", "") for s in steps]
    install = next(i for i, r in enumerate(runs) if "playwright install --with-deps chromium" in r)
    assert install < next(i for i, r in enumerate(runs) if "scripts/ci/e2e.sh" in r)


def test_dev_instance_follows_the_newest_tag_of_the_lock(tmp_path):
    # a newer tag in the lock needs no change of the checker; a lock without any tag leaves `dev` unpinned
    lock = _lock_without("3.5") + "3.6 sha256:" + "e" * 64 + "\n"
    assert run("check-bench-images.sh", str(_bench_tree(tmp_path / "a", lock=lock))).returncode == 0
    result = run("check-bench-images.sh", str(_bench_tree(tmp_path / "b", lock="# empty\n")))
    assert result.returncode != 0 and "instance next: image dev has no digest" in result.stderr


FAKE_SMOKE_DOCKER = """#!/bin/sh
echo "$*" >> "$FAKE_DOCKER_ARGS"
exit 0
"""


def _smoke(tmp_path, image=None):
    bin_dir = tmp_path / "bin"
    write(bin_dir / "docker", FAKE_SMOKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    args = tmp_path / "args.txt"
    env = {"FAKE_DOCKER_ARGS": str(args), "TMPDIR": str(tmp_path), "CONSOLE_RUN_PREFIX": "smoke-t",
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    if image is not None:
        env["CONSOLE_SMOKE_IMAGE"] = image
    result = run("image-smoke.sh", env=env)
    return result, (args.read_text().splitlines() if args.exists() else [])


def test_smoke_builds_the_tree_by_default(tmp_path):
    _, calls = _smoke(tmp_path)
    assert any(c.startswith("build ") for c in calls) and not any(c.startswith("pull ") for c in calls)


def test_smoke_of_a_pushed_digest_plays_that_image_and_builds_nothing(tmp_path):
    ref = "ghcr.io/o/r@sha256:" + "d" * 64
    _, calls = _smoke(tmp_path, ref)
    assert f"pull -q {ref}" in calls and f"tag {ref} smoke-t-console:smoke" in calls
    assert not any(c.startswith("build ") for c in calls)


@pytest.mark.parametrize("ref", ["ghcr.io/o/r:0.1-beta", "ghcr.io/o/r@sha256:abc", "-x@sha256:" + "d" * 64])
def test_smoke_refuses_an_image_not_named_by_its_digest(tmp_path, ref):
    result, calls = _smoke(tmp_path, ref)
    assert result.returncode == 2 and calls == []


def test_release_workflow_runs_only_on_a_tag_with_the_least_permissions():
    wf = yaml.safe_load((REPO / ".github/workflows/release.yml").read_text())
    assert wf.get("on", wf.get(True)) == {"push": {"tags": ["v*"]}}
    assert wf["permissions"] == {"contents": "read"}
    jobs = wf["jobs"]
    writes = {name: {k for k, v in job.get("permissions", {}).items() if v == "write"} for name, job in jobs.items()}
    assert writes == {"prepare": set(), "build": {"packages"}, "smoke": set(), "publish": {"packages"},
                      "release": {"contents"}}
    for job in jobs.values():
        assert set(job.get("permissions", {})) <= {"contents", "packages"}
        for step in job["steps"]:
            # values of the run reach the shell through env, never pasted into the script
            assert "${{" not in step.get("run", ""), step
            for token in step.get("run", "").split():
                if token.startswith("scripts/ci/"):
                    assert (REPO / token).is_file(), token


def test_release_is_created_after_the_smoke_of_the_pushed_digests():
    jobs = yaml.safe_load((REPO / ".github/workflows/release.yml").read_text())["jobs"]

    def needs(name):
        direct = jobs[name].get("needs", [])
        direct = [direct] if isinstance(direct, str) else direct
        return set(direct).union(*(needs(n) for n in direct)) if direct else set()

    assert {"prepare", "build", "smoke"} <= needs("publish") and "publish" in needs("release")
    runs = [(s.get("run", ""), s.get("env", {})) for s in jobs["smoke"]["steps"]]
    smokes = [(run, env) for run, env in runs if "scripts/ci/image-smoke.sh" in run]
    assert sorted(run.split("image-smoke.sh")[1].strip() for run, _ in smokes) == ["", "postgres"]
    assert all("CONSOLE_SMOKE_IMAGE" in env for _, env in smokes)
    assert "release-tags.py check" in " ".join(s.get("run", "") for s in jobs["prepare"]["steps"])
    assert "release-tags.py notes" in " ".join(s.get("run", "") for s in jobs["release"]["steps"])
    tagging = [s for s in jobs["publish"]["steps"] if "imagetools create" in s.get("run", "")]
    assert len(tagging) == 1 and tagging[0]["env"]["IMAGE_TAGS"] == "${{ needs.prepare.outputs.image_tags }}"
    assert "latest" not in tagging[0]["run"]
    arches = {m["arch"] for m in jobs["build"]["strategy"]["matrix"]["include"]}
    assert arches == {"amd64", "arm64"} == {m["arch"] for m in jobs["smoke"]["strategy"]["matrix"]["include"]}
