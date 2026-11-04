"""Plan repo-layout §3, §13 (RL7): the root holds only what belongs there by convention; one folder per service."""

import subprocess

from helpers.paths import ROOT

TOP_LEVEL = {"README.md", "AGENTS.md", "CLAUDE.md", ".gitignore", ".githooks", ".claude", ".python-version",
             "pyproject.toml", "uv.lock", "compose.yaml", "template.env", ".dockerignore", "docs", "packages",
             "services", "scripts", "tests"}
SERVICES = ("sync", "encode-videos", "util")


def tracked():
    return subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout.split("\0")[:-1]


def test_root_holds_only_the_conventional_entries():
    assert {path.split("/", 1)[0] for path in tracked()} == TOP_LEVEL


def test_every_service_folder_has_image_ignore_file_and_compose_file():
    files = set(tracked())
    assert {path.split("/")[1] for path in files if path.startswith("services/")} == set(SERVICES)
    for service in SERVICES:
        for name in ("Dockerfile", "Dockerfile.dockerignore", "compose.yaml", "pyproject.toml"):
            assert f"services/{service}/{name}" in files, (service, name)
