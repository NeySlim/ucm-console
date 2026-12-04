"""The bench's own tooling, without Docker: its tests skip outside it and fail when skipped on it, the command
channel's client, and the compose file the plan gives (nothing published, internal network, secrets aside)."""
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.bench.ctl import Channel, ChannelError

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


def _compose_module():
    spec = importlib.util.spec_from_file_location("bench_compose", REPO / "scripts/bench/compose.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _play_bench(tmp_path, **env):
    base = {k: v for k, v in os.environ.items() if not k.startswith("BENCH_")}
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rs",
                           "-p", "no:xdist", "--basetemp", str(tmp_path / "bt"), "tests/bench/test_bench_contract.py"],
                          cwd=BACKEND, env={**base, **env}, capture_output=True, text=True, timeout=300)


def test_bench_tests_skip_with_the_reason_outside_the_bench(tmp_path):
    result = _play_bench(tmp_path)
    assert result.returncode == 0, result.stdout[-2000:]
    assert "the bench of real UCM instances is not running" in result.stdout
    assert " passed" not in result.stdout and "skipped" in result.stdout


def test_a_skipped_bench_test_fails_when_the_bench_is_required(tmp_path):
    result = _play_bench(tmp_path, BENCH_REQUIRED="1")
    assert result.returncode == 1, result.stdout[-2000:]
    assert "counts as a failure" in result.stdout
    assert " skipped" not in result.stdout.splitlines()[-1]


def _serve(directory, answer, stop):
    while not stop.is_set():
        for f in os.listdir(directory):
            if f.endswith(".req") and not os.path.exists(os.path.join(directory, f[:-4] + ".done")):
                with open(os.path.join(directory, f)) as fh:
                    line = fh.read()
                with open(os.path.join(directory, f[:-4] + ".done"), "w") as fh:
                    fh.write(answer(line) + "\n")
        time.sleep(0.01)


@pytest.fixture
def served(tmp_path):
    seen, stop = [], threading.Event()

    def answer(line):
        seen.append(line)
        return "ok" if line.split()[1] != "ghost" else "refused: unknown name 'ghost'"

    t = threading.Thread(target=_serve, args=(tmp_path, answer, stop), daemon=True)
    t.start()
    yield tmp_path, seen
    stop.set()
    t.join(5)


def test_channel_sends_one_line_per_request_and_reads_the_answer(served):
    directory, seen = served
    channel = Channel(str(directory), timeout=10, interval=0.01)
    assert channel.stop("ha-2") == "ok"
    assert channel.new_cert("stable") == "ok"
    assert seen == ["stop ha-2\n", "new-cert stable\n"]
    assert sorted(f for f in os.listdir(directory) if f.endswith(".req")) == ["1.req", "2.req"]
    with pytest.raises(ChannelError, match="unknown name"):
        channel.kill("ghost")


def test_channel_refuses_a_bad_verb_or_name_and_times_out(tmp_path):
    channel = Channel(str(tmp_path), timeout=0.2, interval=0.01)
    with pytest.raises(ValueError):
        channel.send("rm", "stable")
    with pytest.raises(ValueError):
        channel.send("stop", "stable; reboot")
    with pytest.raises(ChannelError, match="no answer"):
        channel.start("stable")


def test_generation_is_read_from_the_plan_image():
    compose = _compose_module()
    assert [compose.generation(i) for i in ("3.0", "3.1", "3.4", "3.5", "3.10", "dev")] == \
        ["unsupported", "legacy", "legacy", "recent", "recent", "recent"]
    with pytest.raises(compose.PlanError):
        compose.generation("latest")


def test_compose_of_the_plan_publishes_nothing_and_keeps_secrets_aside(tmp_path):
    compose = _compose_module()
    plan = compose.load(REPO / "scripts/bench/plan.json")
    prefix, label = "ucm-v3-cb-test1", "ucm.console.run=test1"
    doc = compose.build(plan, str(tmp_path), prefix, label, "local/ucm-dev:abc")
    text = (tmp_path / "compose.json").read_text()
    net = doc["networks"]["bench"]
    assert net["internal"] is True and net["name"].startswith(prefix) and net["labels"] == {"ucm.console.run": "test1"}
    for name, svc in doc["services"].items():
        assert svc["container_name"] == f"{prefix}-{name}"
        assert svc["labels"] == {"ucm.console.run": "test1"}
        assert not {"ports", "network_mode", "privileged", "cap_add"} & set(svc), name
        assert not any("docker.sock" in str(v) for v in svc.get("volumes", ())), name
    assert all(v["name"].startswith(prefix) for v in doc["volumes"].values())
    assert doc["services"]["next"]["image"] == "local/ucm-dev:abc"
    assert doc["services"]["stable"]["image"] == "neyslim/ultimate-ca-manager:3.4"
    assert set(doc["services"]) >= {"ha", "ha-1", "ha-2", "ha-db", "pg", "pg-db", "old", "legacy"}
    # every secret of the run is in a file of its own, never in the compose file
    secrets = [s for s in (tmp_path / "scrub.txt").read_text().split() if s]
    assert len(secrets) >= 6 + 2 + 3
    assert not any(s in text for s in secrets)
    for env in tmp_path.glob("*.env"):
        assert env.stat().st_mode & 0o077 == 0, env.name
    instances = json.loads((tmp_path / "instances.json").read_text())
    assert instances["ha"]["nodes"] == ["https://ha-1:8443", "https://ha-2:8443"]
    assert instances["stable"]["alias_url"] == "https://alt-stable:8443" and instances["ha"]["alias_url"] is None
    assert doc["services"]["stable"]["networks"]["bench"]["aliases"] == ["stable", "alt-stable"]
    assert instances["legacy"]["generation"] == "unsupported" and instances["next"]["generation"] == "recent"
    targets = dict(line.split(" ", 1) for line in (tmp_path / "targets.txt").read_text().splitlines())
    assert targets["ha"] == "ha-1 ha-2" and targets["ha-2"] == "ha-2" and targets["stable"] == "stable"


def test_dev_falls_back_to_the_newest_tag_of_the_lock(tmp_path):
    compose = _compose_module()
    plan = compose.load(REPO / "scripts/bench/plan.json")
    lock = compose.read_lock(REPO / "scripts/bench/images.lock")
    newest = max(lock, key=lambda t: tuple(map(int, t.split("."))))
    for sub in "abc":
        (tmp_path / sub).mkdir()
    doc = compose.build(plan, str(tmp_path / "a"), "p", "l=v", None, lock)
    assert doc["services"]["next"]["image"] == f"neyslim/ultimate-ca-manager:{newest}@{lock[newest]}"
    # a newer tag in the lock moves the dev instance with it, 3.10 after 3.9
    newer = {**lock, "3.10": "sha256:" + "c" * 64, "3.9": "sha256:" + "d" * 64}
    doc = compose.build(plan, str(tmp_path / "b"), "p", "l=v", None, newer)
    assert doc["services"]["next"]["image"].endswith(":3.10@sha256:" + "c" * 64)
    with pytest.raises(compose.PlanError, match="dev instance"):
        compose.build(plan, str(tmp_path / "c"), "p", "l=v")
    # a lock whose newest tag is below the recent generation cannot stand for `dev`
    (tmp_path / "d").mkdir()
    old = {t: d for t, d in lock.items() if t != newest}
    with pytest.raises(compose.PlanError, match="older than the recent generation"):
        compose.build(plan, str(tmp_path / "d"), "p", "l=v", None, old)


FAKE_DOCKER = """#!/bin/sh
python3 -I -c 'import json, sys; print(json.dumps(sys.argv[1:]))' "$@" >> "$FAKE_DOCKER_LOG"
case "$1" in
  inspect) echo healthy;;
  exec) echo "temporary password (shown once): fakepassword";;
esac
exit 0
"""


def _play_bench_script(tmp_path, *args, **env):
    """bench.sh with a `docker` that records its arguments and succeeds: every Docker object the script asks for."""
    bin_dir, run_dir = tmp_path / "bin", tmp_path / "run"
    bin_dir.mkdir()
    run_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    log = tmp_path / "docker.log"
    base = {k: v for k, v in os.environ.items() if not k.startswith(("BENCH_", "CONSOLE_"))}
    base.update(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", FAKE_DOCKER_LOG=str(log),
                CONSOLE_RUN_PREFIX="ucm-v3-cb-fake", CONSOLE_RUN_LABEL="ucm.console.run=fake",
                CONSOLE_RUN_DIR=str(run_dir), **env)
    result = subprocess.run(["bash", str(REPO / "scripts/ci/bench.sh"), *(args or ("tests/bench/test_bench_contract.py",))],
                            env=base, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_bench_creates_no_container_outside_its_prefix(tmp_path):
    calls = _play_bench_script(tmp_path)
    # a Dockerfile build leaves unnamed intermediate containers behind the legacy builder
    assert not [c for c in calls if c[0] in ("build", "buildx", "builder")]
    runs = [c for c in calls if c[0] == "run"]
    assert len(runs) >= 3
    for c in runs:
        assert c[c.index("--name") + 1].startswith("ucm-v3-cb-fake-"), c
        assert c[c.index("--label") + 1] == "ucm.console.run=fake", c
    commits = [c for c in calls if c[0] == "commit"]
    assert len(commits) == 1 and commits[0][-2:] == ["ucm-v3-cb-fake-build", "ucm-v3-cb-fake-tests:run"]


@pytest.mark.parametrize("given,expected", [(None, "BENCH_REQUIRED=1"), ("0", "BENCH_REQUIRED=0")])
def test_bench_requires_its_tests_unless_told_otherwise(tmp_path, given, expected):
    env = {} if given is None else {"BENCH_REQUIRED": given}
    calls = _play_bench_script(tmp_path, **env)
    tests = [c for c in calls if c[0] == "run" and "ucm-v3-cb-fake-tests" in c]
    assert len(tests) == 1 and expected in tests[0]


def test_plan_names_the_journey_and_refuses_another_file(tmp_path):
    compose = _compose_module()
    plan = json.loads((REPO / "scripts/bench/plan.json").read_text())
    compose.build(compose.load(REPO / "scripts/bench/plan.json"), str(tmp_path), "p", "l=v", None,
                  compose.read_lock(REPO / "scripts/bench/images.lock"))
    assert (tmp_path / "journey.txt").read_text().strip() == "e2e/journey/journey.spec.js"
    for bad in ("../e2e/x.spec.js", "e2e/x.js", "tests/bench/test_x.py", 3):
        path = tmp_path / "bad.json"
        path.write_text(json.dumps({**plan, "journey": bad}))
        with pytest.raises(compose.PlanError, match="journey"):
            compose.load(path)


def test_bench_journey_plays_the_console_image_in_the_browser_image(tmp_path):
    calls = _play_bench_script(tmp_path, "tests/journey.py", BENCH_JOURNEY_COLLECTOR="off")
    # no `docker build`: its unnamed intermediate containers would sit outside the prefix
    assert not [c for c in calls if c[0] in ("build", "buildx", "builder")]
    loads = [c for c in calls if c[0] == "load"]
    assert len(loads) == 1 and loads[0][1] == "-q"
    runs = {c[c.index("--name") + 1]: c for c in calls if c[0] == "run"}
    builder = runs["ucm-v3-cb-fake-cbuild"]
    assert "type=docker,name=ucm-v3-cb-fake-console:run,dest=/out/image.tar" in builder
    assert not {"--privileged", "--network", "-p", "--publish"} & set(builder)
    console = runs["ucm-v3-cb-fake-console"]
    assert "CONSOLE_COLLECTOR=off" in console and console[console.index("--network-alias") + 1] == "console"
    assert not {"-p", "--publish", "-P", "--privileged"} & set(console)
    journey = runs["ucm-v3-cb-fake-journey"]
    assert "JOURNEY_SPEC=e2e/journey/journey.spec.js" in journey and "ucm-v3-cb-fake-journey:run" in journey
    assert "ucm-v3-cb-fake-tests" not in runs, "the journey alone plays no pytest file"
    for name, c in runs.items():
        assert name.startswith("ucm-v3-cb-fake-") and c[c.index("--label") + 1] == "ucm.console.run=fake", name


def test_published_images_are_pulled_by_the_digest_of_the_lock(tmp_path):
    compose = _compose_module()
    lock = compose.read_lock(REPO / "scripts/bench/images.lock")
    assert set(lock) >= {"3.0", "3.1", "3.4", "3.5"}
    doc = compose.build(compose.load(REPO / "scripts/bench/plan.json"), str(tmp_path), "ucm-v3-cb-lock", "k=v", None, lock)
    assert doc["services"]["stable"]["image"] == f"neyslim/ultimate-ca-manager:3.4@{lock['3.4']}"
    assert doc["services"]["next"]["image"] == f"neyslim/ultimate-ca-manager:3.5@{lock['3.5']}"
    assert doc["services"]["legacy"]["image"].endswith(lock["3.0"])
    # a development image given by the caller wins over the published 3.5
    (tmp_path / "dev").mkdir()
    doc = compose.build(compose.load(REPO / "scripts/bench/plan.json"), str(tmp_path / "dev"), "ucm-v3-cb-lock", "k=v", "local/dev:x", lock)
    assert doc["services"]["next"]["image"] == "local/dev:x"


def test_bench_script_pulls_by_the_digests_of_the_lock_and_always_pulls_latest(tmp_path):
    lock = _compose_module().read_lock(REPO / "scripts/bench/images.lock")
    calls = _play_bench_script(tmp_path, CONSOLE_UCM_DEV_IMAGE="neyslim/ultimate-ca-manager:latest")
    asked = {c[-1] for c in calls if c[:2] == ["image", "inspect"]}
    # the plan is read through compose.py's main: the published tags carry the lock's digests
    assert f"neyslim/ultimate-ca-manager:3.4@{lock['3.4']}" in asked
    # the fake docker finds every image, so a pull is the moving tag alone
    assert [c[-1] for c in calls if c[0] == "pull"] == ["neyslim/ultimate-ca-manager:latest"]


def _summary(tmp_path, *args, label="", version=""):
    tmp_path.mkdir(exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text('#!/bin/sh\nif [ "$1" = run ]; then echo "$FAKE_VERSION"; else echo "$FAKE_LABEL"; fi\n')
    (bin_dir / "docker").chmod(0o755)
    log = tmp_path / "bench.log"
    log.write_text("[00:00:00] bench: prefix p; instances: old=3.1/sqlite, next=dev/sqlite, legacy=3.0/sqlite\n")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_LABEL": label, "FAKE_VERSION": version}
    result = subprocess.run(["bash", str(REPO / "scripts/ci/bench-summary.sh"), str(log), *args],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_summary_names_the_generations_of_the_plan_and_the_lock(tmp_path):
    compose = _compose_module()
    lock = compose.read_lock(REPO / "scripts/bench/images.lock")
    newest = max(lock, key=lambda t: tuple(map(int, t.split("."))))
    out = _summary(tmp_path)
    assert f"on {newest} (published image)" in out and f"next={newest} (published image)/sqlite" in out
    assert "Legacy generation (3.1, 3.4) and the refused 3.0" in out


def test_summary_without_a_refused_version_says_nothing_of_one(tmp_path):
    root = tmp_path / "root"
    (root / "scripts/bench").mkdir(parents=True)
    (root / "scripts/ci").mkdir()
    for rel in ("scripts/bench/compose.py", "scripts/bench/images.lock", "scripts/ci/bench-summary.sh"):
        (root / rel).write_text((REPO / rel).read_text())
    plan = json.loads((REPO / "scripts/bench/plan.json").read_text())
    plan["instances"] = [i for i in plan["instances"] if i["image"] != "3.0"]
    (root / "scripts/bench/plan.json").write_text(json.dumps(plan))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "bench.log"
    log.write_text("[00:00:00] bench: prefix p; instances: old=3.1/sqlite, next=dev/sqlite\n")
    out = subprocess.run(["bash", str(root / "scripts/ci/bench-summary.sh"), str(log)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "Legacy generation (3.1, 3.4):" in out.stdout and "refused" not in out.stdout


def test_summary_never_pulls_to_read_a_version(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text('#!/bin/sh\nprintf "%s " "$@" >> "$FAKE_DOCKER_LOG"\n')
    (bin_dir / "docker").chmod(0o755)
    log = tmp_path / "bench.log"
    log.write_text("[00:00:00] bench: prefix p; instances: next=dev/sqlite\n")
    calls = tmp_path / "calls.txt"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_DOCKER_LOG": str(calls)}
    subprocess.run(["bash", str(REPO / "scripts/ci/bench-summary.sh"), str(log), "local/dev:x"], env=env,
                   capture_output=True, text=True, timeout=60, check=True)
    assert "run --rm --pull never" in calls.read_text()


def test_summary_names_the_version_behind_latest(tmp_path):
    out = _summary(tmp_path / "a", "neyslim/ultimate-ca-manager:latest", label="3.9.2")
    assert "neyslim/ultimate-ca-manager:latest (UCM 3.9.2)" in out
    out = _summary(tmp_path / "b", "neyslim/ultimate-ca-manager:latest", version="3.9.3")
    assert "(UCM 3.9.3)" in out
    assert "(UCM version unknown)" in _summary(tmp_path / "c", "neyslim/ultimate-ca-manager:latest")


def test_bench_script_pulls_no_dev_image_but_the_moving_latest(tmp_path):
    tmp_path2 = tmp_path.parent / (tmp_path.name + "b")
    tmp_path2.mkdir()
    calls = _play_bench_script(tmp_path, CONSOLE_UCM_DEV_IMAGE="ucm-dev:latest")
    assert [c[-1] for c in calls if c[0] == "pull"] == []
    calls = _play_bench_script(tmp_path2, CONSOLE_UCM_DEV_IMAGE="neyslim/ultimate-ca-manager:latest")
    assert [c[-1] for c in calls if c[0] == "pull"] == ["neyslim/ultimate-ca-manager:latest"]
