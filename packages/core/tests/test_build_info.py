"""OD9: version and commit of the running image (D65, plan ops-diagnostics §4.2)."""

import importlib.metadata

import pytest

from upb_sync_core import build_info

SHA1 = "0123456789abcdef0123456789abcdef01234567"


def test_fixed_commit_file_in_the_image():
    assert str(build_info.COMMIT_FILE) == "/usr/local/share/panda-sync/build-commit"


def test_version_from_the_package_metadata():
    assert build_info.version() == importlib.metadata.version("upb-sync-core")


@pytest.mark.parametrize("value", ["1 0", "", "-1", "v" * 41, "1.0\n"])
def test_invalid_version_is_unknown(monkeypatch, value):
    monkeypatch.setattr(build_info.metadata, "version", lambda name: value)
    assert build_info.version() == "unknown"


def test_missing_package_is_unknown(monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(build_info.metadata, "version", missing)
    assert build_info.version() == "unknown"


@pytest.mark.parametrize("content,expected", [
    (SHA1 + "\n", SHA1), (SHA1, SHA1), ("ab" * 32 + "\n", "ab" * 32), ("unknown\n", "unknown"),
    (SHA1.upper() + "\n", "unknown"), (SHA1[:39] + "\n", "unknown"), (SHA1 + "a\n", "unknown"),
    (SHA1 + "\nrest\n", "unknown"), (SHA1 + "\n\n", "unknown"), ("refs/heads/main\n", "unknown"), ("", "unknown"),
])
def test_commit_from_the_file(tmp_path, monkeypatch, content, expected):
    path = tmp_path / "build-commit"
    path.write_text(content)
    monkeypatch.setattr(build_info, "COMMIT_FILE", path)
    assert build_info.commit() == expected


def test_missing_commit_file_is_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(build_info, "COMMIT_FILE", tmp_path / "missing")
    assert build_info.commit() == "unknown"
