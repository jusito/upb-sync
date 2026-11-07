"""Taking a checked part over into data/ without a second check, only with a proof (plan download-passes §3, D180).

DP10: the proof stays inside the process. DP6–DP8: the fast path writes nothing that the checker did not release
under the variant set valid at the moment of writing; every deviation falls back to the full check.
"""

import ast
import hashlib
import io
import json
import os
import random
import secrets
from pathlib import Path

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput, Storage

MIB = 1024 * 1024
ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def register():
    r = SecretRegister()
    r.remember(secrets.token_hex(12))
    return r


@pytest.fixture
def root(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.fixture
def storage(root, register):
    log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(root, register, log)
    log.close()


def _part(root, name="a"):
    return root / "state" / "parts" / (name * 16 + ".part")


def _checkers(monkeypatch, register):
    """Every stream checker the register creates, with the bytes it was given."""
    made = []
    create = SecretRegister.stream_checker

    def spy(self):
        checker = create(self)
        release = checker.release
        seen = bytearray()

        def counted(chunk):
            seen.extend(chunk)
            return release(chunk)

        checker.release = counted
        made.append(seen)
        return checker

    monkeypatch.setattr(SecretRegister, "stream_checker", spy)
    return made


# DP10: the proof stays internal


def test_proof_has_a_fixed_repr_and_is_not_serializable_dp10(storage, root, register):
    secret = secrets.token_hex(12)
    register.remember(secret)
    data = b"Inhalt " * 1000
    proof = storage.write_part(_part(root), [data])
    assert repr(proof) == f"PartProof({len(data)} bytes)"
    assert str(proof) == repr(proof)
    with pytest.raises(TypeError):
        json.dumps(proof)
    current = status.State()
    current.parts["a" * 16] = proof
    with pytest.raises(ValueError):
        status.save(storage, current)
    assert not (root / "state" / "state.json").exists()


def test_download_repr_shows_no_proof_dp10(storage, root):
    from upb_sync_core.media.download import Download
    proof = storage.write_part(_part(root), [b"x" * 100])
    r = Download(_part(root), "a" * 16, "/pluginfile.php/1/x.pdf", {"etag": None, "size": 100, "last_modified": None})
    r.checked = proof
    assert "PartProof" not in repr(r) and proof.sha256 not in repr(r)


def test_only_storage_constructs_a_proof_dp10():
    """AST over the own source: `PartProof(` is called only in storage.py."""
    found = []
    for src in [*ROOT.glob("packages/*/src"), *ROOT.glob("services/*/src")]:
        for path in src.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                    if name == "PartProof":
                        found.append(path.relative_to(ROOT).as_posix())
    assert found and set(found) == {"packages/core/src/upb_sync_core/storage/storage.py"}


def test_remember_replaces_the_variant_set_never_in_place_dp10(register):
    """B relies on the identity of the set: growth replaces it, an already known secret keeps it."""
    secret = secrets.token_hex(12)
    before = register._variants
    copy = set(before)
    register.remember(secret)
    assert register._variants is not before and before == copy
    grown = register._variants
    register.remember(secret)
    assert register._variants is grown


def test_proof_of_another_storage_takes_the_full_path_dp10(storage, root, register, monkeypatch):
    other = Storage(root, register, storage._log)
    data = random.Random(10).randbytes(2 * MIB)
    proof = other.write_part(_part(root), [data])
    made = _checkers(monkeypatch, register)
    destination = root / "data" / "k" / "x.bin"
    digest = storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
    assert destination.read_bytes() == data and digest == hashlib.sha256(data).hexdigest()
    assert sum(1 for seen in made if bytes(seen) == data) == 1  # checked again


def test_copy_part_with_a_valid_proof_checks_nothing_again_dp10(storage, root, register, monkeypatch):
    data = random.Random(11).randbytes(2 * MIB + 7)
    proof = storage.write_part(_part(root), [data[i:i + 65536] for i in range(0, len(data), 65536)])
    made = _checkers(monkeypatch, register)
    destination = root / "data" / "k" / "x.bin"
    seen = []
    digest = storage.copy_part(destination, proof, before_replace=lambda temp, d: seen.append(d))
    assert destination.read_bytes() == data and digest == seen[0] == hashlib.sha256(data).hexdigest()
    assert not any(len(s) >= len(data) for s in made)
    assert not [p for p in destination.parent.iterdir() if p.name.startswith(".tmp-")]
    assert not list((root / "state" / "temp-journal").iterdir())


def test_copy_part_checks_target_and_part_paths_dp10(storage, root, register):
    proof = storage.write_part(_part(root), [b"x" * 100])
    with pytest.raises(PathInvalid):
        storage.copy_part(root / "state" / "x.bin", proof, before_replace=lambda temp, d: None)
    secret = secrets.token_hex(12)
    register.remember(secret)
    with pytest.raises(SecretInOutput):
        storage.copy_part(root / "data" / secret / "x.bin", proof, before_replace=lambda temp, d: None)
    assert list((root / "data").iterdir()) == []
