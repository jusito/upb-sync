"""Every workspace member has a pyproject.toml; every console script points to an importable callable."""

import importlib
import tomllib
from pathlib import Path

import pytest

from helpers.paths import ROOT


def member_directories(root: Path) -> list[Path]:
    """Every folder below packages/ and services/ except the workspace's `exclude` (services without a member)."""
    workspace = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"]["workspace"]
    excluded = {root / rel for rel in workspace.get("exclude", [])}
    return sorted(p for base in ("packages", "services") for p in (root / base).iterdir()
                  if p.is_dir() and p not in excluded)


def members_without_pyproject(root: Path) -> list[str]:
    return [p.relative_to(root).as_posix() for p in member_directories(root) if not (p / "pyproject.toml").is_file()]


SCRIPTS = {name: target
           for member in member_directories(ROOT) if (member / "pyproject.toml").is_file()
           for name, target in tomllib.loads((member / "pyproject.toml").read_text(encoding="utf-8"))
           ["project"].get("scripts", {}).items()}


def test_root_is_a_virtual_workspace_over_packages_and_services():
    root = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "project" not in root
    assert root["tool"]["uv"]["workspace"]["members"] == ["packages/*", "services/*"]


def test_every_member_directory_has_a_pyproject():
    assert len(member_directories(ROOT)) == 5
    # DS5 (plan device-sync §3.1; D391), VPN5 (plan vpn §3.2; D433): the service folders without a uv member
    workspace = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"]["workspace"]
    assert workspace["exclude"] == ["services/syncthing", "services/vpn"]
    assert members_without_pyproject(ROOT) == []


def test_member_directory_without_pyproject_is_reported(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers = []\n", encoding="utf-8")
    for rel in ("packages/core/pyproject.toml", "services/sync/pyproject.toml", "services/new/Dockerfile"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    assert members_without_pyproject(tmp_path) == ["services/new"]


def test_console_scripts_of_the_workspace():
    assert set(SCRIPTS) == {"upb-sync", "upb-sync-scheduler", "encode-videos", "initialize-storage", "validate-env",
                            "calendar-sync"}  # upb-sync-scheduler: plan scheduler §4.1


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_project_script_target_is_importable(name):
    module, _, attribute = SCRIPTS[name].partition(":")
    assert callable(getattr(importlib.import_module(module), attribute))
