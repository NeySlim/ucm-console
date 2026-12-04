"""The release rules of a tag (scripts/ci/release-tags.py), played on throwaway trees."""
import json
import os
import pathlib
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ci" / "release-tags.py"
DIGEST = "sha256:" + "c" * 64


def run(*args):
    return subprocess.run(["python3", "-I", str(SCRIPT), *args], capture_output=True, text=True,
                          env={k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")})


def outputs(tag):
    result = run("tag", tag)
    assert result.returncode == 0, result.stderr
    return dict(line.split("=", 1) for line in result.stdout.splitlines())


@pytest.mark.parametrize("tag,version,app_version,image_tags,prerelease", [
    ("v0.1-beta", "0.1-beta", "0.1.0-beta", "0.1-beta", "true"),
    ("v0.1", "0.1", "0.1.0", "0.1,latest", "false"),
    ("v0.1-rc1", "0.1-rc1", "0.1.0-rc1", "0.1-rc1", "true"),
    ("v0.2.3", "0.2.3", "0.2.3", "0.2.3,latest", "false"),
    ("v1.0-alpha2", "1.0-alpha2", "1.0.0-alpha2", "1.0-alpha2", "true"),
])
def test_tag_gives_version_image_tags_and_prerelease(tag, version, app_version, image_tags, prerelease):
    assert outputs(tag) == {"version": version, "app_version": app_version, "image_tags": image_tags,
                            "prerelease": prerelease}


@pytest.mark.parametrize("tag", [
    "0.1", "v0.1-beta;id", "v0.1-dev", "v0.1-latest", "v01.2", "v0.1.2.3", "v0.1-beta\n", "vlatest", "",
])
def test_tag_outside_the_grammar_is_refused(tag):
    result = run("tag", tag)
    assert result.returncode == 2 and result.stdout == ""
    assert "release-tags: " in result.stderr


def tree(root, version="0.1-beta", app_version="0.1.0-beta", notes=True, section=True, link=True):
    (root / "backend/ucm_console").mkdir(parents=True)
    (root / "backend/ucm_console/__init__.py").write_text(f'"""x"""\n__version__ = "{app_version}"\n')
    (root / "frontend").mkdir()
    (root / "frontend/package.json").write_text(json.dumps({"name": "x", "version": app_version}))
    (root / "frontend/package-lock.json").write_text(
        json.dumps({"name": "x", "version": app_version, "packages": {"": {"name": "x", "version": app_version}}}))
    head = f"## [{version}] - 2026-12-04\n" if section else ""
    (root / "CHANGELOG.md").write_text(f"# Changelog\n\n## [Unreleased]\n\n{head}\n- Something.\n")
    if notes:
        (root / "docs/releases").mkdir(parents=True)
        tail = f"[CHANGELOG.md](https://github.com/o/r/blob/v{version}/CHANGELOG.md)" if link else "No link."
        (root / f"docs/releases/{version}.md").write_text(f"# UCM Console {version}\n\nIntro.\n\n{tail}\n")
    return root


def test_a_ready_tree_passes(tmp_path):
    result = run("check", "v0.1-beta", str(tree(tmp_path)))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("kwargs,said", [
    ({"notes": False}, "docs/releases/0.1-beta.md"),
    ({"section": False}, "CHANGELOG.md"),
    ({"link": False}, "CHANGELOG.md"),
    ({"app_version": "0.1.0-dev"}, "0.1.0-beta"),
])
def test_a_tree_not_ready_is_refused(tmp_path, kwargs, said):
    result = run("check", "v0.1-beta", str(tree(tmp_path, **kwargs)))
    assert result.returncode == 1 and said in result.stderr


def test_one_file_behind_the_tag_is_refused(tmp_path):
    root = tree(tmp_path)
    lock = json.loads((root / "frontend/package-lock.json").read_text())
    lock["packages"][""]["version"] = "0.1.0-dev"
    (root / "frontend/package-lock.json").write_text(json.dumps(lock))
    result = run("check", "v0.1-beta", str(root))
    assert result.returncode == 1 and "package-lock.json" in result.stderr


def test_notes_are_the_written_text_and_the_image_digest(tmp_path):
    root = tree(tmp_path)
    result = run("notes", "v0.1-beta", DIGEST, "ghcr.io/o/r", str(root))
    assert result.returncode == 0, result.stderr
    text = (root / "docs/releases/0.1-beta.md").read_text()
    assert result.stdout.startswith(text)
    assert f"ghcr.io/o/r:0.1-beta@{DIGEST}" in result.stdout[len(text):]


def test_notes_refuse_a_missing_text_or_a_bad_digest(tmp_path):
    assert run("notes", "v0.1-beta", DIGEST, "ghcr.io/o/r", str(tree(tmp_path / "a", notes=False))).returncode == 1
    bad = run("notes", "v0.1-beta", "sha256:abc", "ghcr.io/o/r", str(tree(tmp_path / "b")))
    assert bad.returncode == 2 and bad.stdout == ""


def test_every_written_release_text_of_the_repository_has_its_section():
    for path in sorted((REPO / "docs/releases").glob("*.md")):
        result = run("notes", "v" + path.stem, DIGEST, "ghcr.io/neyslim/ucm-console", str(REPO))
        assert result.returncode == 0, (path.name, result.stderr)
