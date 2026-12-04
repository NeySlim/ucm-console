#!/usr/bin/env python3
"""Release rules of a pushed tag, used by .github/workflows/release.yml.

  release-tags.py tag <tag>                          version=, app_version=, image_tags=, prerelease= ($GITHUB_OUTPUT lines)
  release-tags.py check <tag> [root]                 the tree carries the tag's version, its release text and its section
  release-tags.py notes <tag> <digest> <image> [root]  body of the GitHub release: the written text and the image digest

Exit 2 for a tag or a digest outside the grammar, 1 for a tree not ready.
"""
import json
import pathlib
import re
import sys

# v<major>.<minor>[.<patch>][-alpha|-beta|-rc[N]]; anything with a suffix is a pre-release and never `latest`
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:\.(0|[1-9][0-9]*))?(-(?:alpha|beta|rc)(?:[1-9][0-9]*)?)?")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
IMAGE = re.compile(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*")


def fail(code, message):
    print(f"release-tags: {message}", file=sys.stderr)
    sys.exit(code)


def parse(tag):
    m = TAG.fullmatch(tag)
    if not m:
        fail(2, f"not a release tag: {tag!r}")
    major, minor, patch, suffix = m.groups()
    suffix = suffix or ""
    # npm needs three numbers: the application carries 0.1.0-beta for the tag v0.1-beta
    return {"version": tag[1:], "app_version": f"{major}.{minor}.{patch or 0}{suffix}",
            "image_tags": tag[1:] if suffix else f"{tag[1:]},latest",
            "prerelease": "true" if suffix else "false"}


def text_problems(root, version):
    problems = []
    notes = root / "docs" / "releases" / f"{version}.md"
    if not notes.is_file() or not notes.read_text(encoding="utf-8").strip():
        problems.append(f"docs/releases/{version}.md is missing or empty")
    elif "CHANGELOG.md" not in notes.read_text(encoding="utf-8"):
        problems.append(f"docs/releases/{version}.md has no link to CHANGELOG.md")
    changelog = root / "CHANGELOG.md"
    heading = re.compile(rf"^## \[{re.escape(version)}\] - [0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$", re.M)
    if not changelog.is_file() or not heading.search(changelog.read_text(encoding="utf-8")):
        problems.append(f"CHANGELOG.md has no section '## [{version}] - <date>'")
    return problems


def version_problems(root, app):
    found = {}
    init = root / "backend" / "ucm_console" / "__init__.py"
    m = re.search(r'^__version__ = "([^"]*)"$', init.read_text(encoding="utf-8"), re.M) if init.is_file() else None
    found["backend/ucm_console/__init__.py"] = m.group(1) if m else None
    for rel in ("frontend/package.json", "frontend/package-lock.json"):
        try:
            doc = json.loads((root / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        found[rel] = doc.get("version")
        if rel.endswith("lock.json"):
            found[rel + " (packages)"] = doc.get("packages", {}).get("", {}).get("version")
    return [f"{rel} says {got!r}, the tag needs {app!r}" for rel, got in found.items() if got != app]


def main(argv):
    if len(argv) < 2 or argv[0] not in ("tag", "check", "notes"):
        fail(2, "usage: release-tags.py tag|check|notes <tag> ...")
    command, tag = argv[0], argv[1]
    rules = parse(tag)
    if command == "tag":
        print("\n".join(f"{k}={v}" for k, v in rules.items()))
        return
    if command == "check":
        root = pathlib.Path(argv[2] if len(argv) > 2 else ".")
        problems = version_problems(root, rules["app_version"]) + text_problems(root, rules["version"])
    else:
        if len(argv) < 4 or not DIGEST.fullmatch(argv[2]) or not IMAGE.fullmatch(argv[3]):
            fail(2, "usage: release-tags.py notes <tag> <sha256 digest> <image> [root]")
        root = pathlib.Path(argv[4] if len(argv) > 4 else ".")
        problems = text_problems(root, rules["version"])
    if problems:
        fail(1, "; ".join(problems))
    if command == "notes":
        text = (root / "docs" / "releases" / f"{rules['version']}.md").read_text(encoding="utf-8")
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
        sys.stdout.write(f"\nImage: `{argv[3]}:{rules['version']}@{argv[2]}`\n")


if __name__ == "__main__":
    main(sys.argv[1:])
