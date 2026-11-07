"""Differential oracle for digests formed while writing (plan download-passes §4, DP2).

`hash_oracle` wraps `Loader._save`: every part entry and file entry a save writes carries the SHA-256 that a fresh
read of the file gives at that moment (a fresh full read as the oracle). Use with
`pytestmark = pytest.mark.usefixtures("hash_oracle")` after importing the fixture into the test module.
"""

import hashlib

import pytest

from upb_sync_core.media import download


def _sha256(path) -> str:
    """The old full read, independent of spies on `download.sha256`."""
    h = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(65536):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture
def hash_oracle(monkeypatch):
    save = download.Loader._save
    checked = []

    def compare(self, *, part_key=None, file=None):
        root = self.storage.root
        if file is not None:
            assert file.sha256 == _sha256(root / file.local_path), file.local_path
            checked.append(file.local_path)
        entry = self.state.parts.get(part_key) if part_key is not None else None
        part = root / "state" / "parts" / f"{part_key}.part"
        if entry and entry.get("complete") and part.is_file():
            assert entry["sha256"] == _sha256(part), part_key
            assert entry["length"] == part.stat().st_size, part_key
            checked.append(part_key)
        return save(self, part_key=part_key, file=file)

    monkeypatch.setattr(download.Loader, "_save", compare)
    return checked
