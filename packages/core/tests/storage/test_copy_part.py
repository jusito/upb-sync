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
import threading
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


# DP6–DP8: what the fast path writes and when

from upb_sync_core.storage import storage as storage_module  # noqa: E402


def _data(seed, size=3 * MIB + 100_000):
    return random.Random(seed).randbytes(size)


def _written(storage, root, data, chunk=65536):
    proof = storage.write_part(_part(root), [data[i:i + chunk] for i in range(0, len(data), chunk)])
    assert len(proof.blocks) == 4
    return proof


def _ends(proof):
    ends, at = set(), 0
    for n, _ in proof.blocks:
        at += n
        ends.add(at)
    return ends


class _OwnedLock:
    """The register lock, knowing its owner thread: a second thread waiting in remember() holds it only later."""

    def __init__(self):
        import threading
        self._lock, self.owner = threading.Lock(), None

    def acquire(self, blocking=True, timeout=-1):
        import threading
        got = self._lock.acquire(blocking, timeout)
        if got:
            self.owner = threading.get_ident()
        return got

    def release(self):
        self.owner = None
        self._lock.release()

    def locked(self):
        return self._lock.locked()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


class _Recorder:
    """`os` of the storage module: records each call with the lock state of the register and, per opened file, what
    os.write wrote and under which variant set; `hooks` run before a call (name → callable)."""

    def __init__(self, register):
        self.register, self.calls, self.hooks = register, [], {}
        self.files, self._open = [], {}
        self.variants_at_write = []

    def __getattr__(self, name):
        attribute = getattr(os, name)
        if not callable(attribute):
            return attribute

        def call(*args, **kw):
            if name in self.hooks:
                self.hooks[name](*args)
            self.calls.append((name, self.register._lock.owner == threading.get_ident()))
            if name == "write":
                self._open[args[0]].extend(bytes(args[1]))
                self.variants_at_write.append(self.register._variants)
            result = attribute(*args, **kw)
            if name == "open":
                self._open[result] = bytearray()
                self.files.append(self._open[result])
            return result

        return call

    def locked_calls(self):
        return {name for name, locked in self.calls if locked}


@pytest.fixture
def recorder(monkeypatch, register):
    monkeypatch.setattr(register, "_lock", _OwnedLock())
    r = _Recorder(register)
    for name in ("contains", "contains_structure", "remember", "stream_checker"):
        original = getattr(register, name)

        def spy(*args, _original=original, _name=name, **kw):
            r.calls.append((_name, register._lock.owner == threading.get_ident()))
            return _original(*args, **kw)

        monkeypatch.setattr(register, name, spy)
    monkeypatch.setattr(storage_module, "os", r)
    return r


def _temps(root):
    return [p for p in (root / "data").rglob(".tmp-*")]


def _fast_bytes(recorder):
    """What the fast path wrote into its temp files: os.write outside the journal (the fallback writes through
    `open`, never os.write)."""
    return [bytes(b) for b in recorder.files if b and not bytes(b).startswith(b"data/")]


def test_fast_path_holds_the_lock_only_for_write_and_replace_dp6(storage, root, register, recorder):
    data = _data(20)
    proof = _written(storage, root, data)
    recorder.calls.clear()
    destination = root / "data" / "k" / "x.bin"
    storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
    assert destination.read_bytes() == data
    assert recorder.locked_calls() == {"write", "replace"}
    (fast,) = _fast_bytes(recorder)
    assert fast == data
    assert all(v is register._variants is proof.checker._variants for v in recorder.variants_at_write)


@pytest.mark.parametrize("k", [0, 1, 2])
@pytest.mark.parametrize("secret_in_file", [False, True])
def test_register_grows_after_block_k_falls_back_dp6a(storage, root, register, recorder, k, secret_in_file):
    secret = "geheim-" + random.Random(21).randbytes(8).hex()
    data = bytearray(_data(22))
    if secret_in_file:
        at = len(data) - 1000  # in the last block, after block k
        data[at:at + len(secret)] = secret.encode()
    data = bytes(data)
    proof = _written(storage, root, data)
    reads = []

    def read(fd, n):
        reads.append(fd)
        if len(reads) == k + 2:  # the read of block k + 1
            register.remember(secret)

    recorder.hooks["read"] = read
    destination = root / "data" / "k" / "x.bin"
    if secret_in_file:
        with pytest.raises(SecretInOutput):
            storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert not destination.exists()
    else:
        storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert destination.read_bytes() == data
    (fast, *_) = _fast_bytes(recorder) or [b""]
    assert len(fast) == sum(n for n, _ in proof.blocks[:k + 1]) and data.startswith(fast)
    assert _temps(root) == [] and not list((root / "state" / "temp-journal").iterdir())


@pytest.mark.parametrize("where", ["write", "replace"])
@pytest.mark.parametrize("order", ["remember_first", "section_first"])
@pytest.mark.parametrize("secret_in_file", [False, True])
def test_race_with_a_second_thread_dp6bc(storage, root, register, recorder, monkeypatch, where, order,
                                         secret_in_file):
    import threading
    secret = "geheim-" + random.Random(23).randbytes(8).hex()
    data = bytearray(_data(24))
    if secret_in_file:
        data[len(data) - 1000:len(data) - 1000 + len(secret)] = secret.encode()
    data = bytes(data)
    proof = _written(storage, root, data)
    checker_type = type(proof.checker)
    held = checker_type.held
    state = {"sections": 0, "blocked": None, "thread": None}
    target = 1 if where == "write" else len(proof.blocks) + 1  # the section of block 0, or of the rename

    def counted_held(self):
        state["sections"] += 1
        if order == "remember_first" and state["sections"] == target:
            thread = threading.Thread(target=register.remember, args=(secret,))
            thread.start()
            thread.join()
        return held(self)

    def inside(*args):
        if order == "section_first" and state["thread"] is None and state["sections"] == target:
            thread = threading.Thread(target=register.remember, args=(secret,))
            thread.start()
            thread.join(0.2)
            state["blocked"], state["thread"] = thread.is_alive(), thread

    monkeypatch.setattr(checker_type, "held", counted_held)
    recorder.hooks[where] = inside
    destination = root / "data" / "k" / "x.bin"
    fails = secret_in_file and not (order == "section_first" and where == "replace")
    if fails:
        with pytest.raises(SecretInOutput):
            storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert not destination.exists()
    else:
        storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert destination.read_bytes() == data
    if state["thread"] is not None:
        state["thread"].join()
        assert state["blocked"] is True  # remember() waited for the section
    fast = b"".join(_fast_bytes(recorder))
    expected = {("remember_first", "write"): 0, ("section_first", "write"): proof.blocks[0][0],
                ("remember_first", "replace"): len(data), ("section_first", "replace"): len(data)}[(order, where)]
    assert len(fast) == expected and data.startswith(fast)
    assert recorder.locked_calls() <= {"write", "replace"}
    assert _temps(root) == []


@pytest.mark.parametrize("change", ["flip_first", "flip_middle", "flip_last", "append", "truncate", "secret_file",
                                    "symlink"])
def test_changed_part_is_never_written_by_the_fast_path_dp7(storage, root, register, recorder, tmp_path, change):
    secret = "geheim-" + random.Random(25).randbytes(8).hex()
    data = _data(26)
    proof = _written(storage, root, data)
    ends = sorted(_ends(proof))
    part = _part(root)
    current = bytearray(data)
    changed_at = 0
    if change.startswith("flip"):
        changed_at = {"flip_first": 5, "flip_middle": ends[0] + 5, "flip_last": ends[-2] + 5}[change]
        current[changed_at] ^= 0xFF
    elif change == "append":
        current += b"mehr"
        changed_at = len(data)
    elif change == "truncate":
        del current[-10:]
        changed_at = len(current)
    elif change == "secret_file":
        current = bytearray(data[:100] + secret.encode() + data[100:])
        register.remember(secret)
        changed_at = 100
    current = bytes(current)
    if change == "symlink":
        outside = tmp_path / "outside.part"
        outside.write_bytes(data)
        part.unlink()
        part.symlink_to(outside)
        current, changed_at = data, 0
    else:
        replacement = part.with_name("neu")
        replacement.write_bytes(current)
        os.replace(replacement, part)  # a new inode
    destination = root / "data" / "k" / "x.bin"
    recorder.files.clear()
    if change == "secret_file":
        with pytest.raises(SecretInOutput):
            storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert not destination.exists()
    else:
        digest = storage.copy_part(destination, proof, before_replace=lambda temp, d: None)
        assert destination.read_bytes() == current and digest == hashlib.sha256(current).hexdigest()
    fast = b"".join(_fast_bytes(recorder))
    assert data.startswith(fast) and len(fast) <= changed_at and len(fast) in _ends(proof) | {0}
    assert _temps(root) == []


def _fresh(tmp_path, name):
    r = tmp_path / name
    for d in ("data/k", "state", "logs"):
        (r / d).mkdir(parents=True)
    reg = SecretRegister()
    reg.remember(secrets.token_hex(12))
    s = Storage(r, reg, Log.only_stderr(reg, strict=False, stderr=io.StringIO()))
    s.write(r / "data/k/x.bin", b"alt")
    return r, reg, s


@pytest.mark.parametrize("path", ["fast", "fallback"])
def test_kill_and_error_at_every_point_of_copy_part_dp8(tmp_path, monkeypatch, path):
    """Every mutating operation of copy_part (journal entry, temp file, block writes, fsync, rename, entry removal) is
    a kill point, writes also torn, plus EACCES/ENOSPC/EIO: the target is the old or the new file, never half; a temp
    file left holds a prefix of the released bytes; the cleanup leaves no temp file and no journal entry."""
    import errno
    import shutil
    from helpers.kills import Injector, Killed, injected

    data = _data(30, 2 * MIB + 5000)

    def prepared(name):
        r, reg, s = _fresh(tmp_path, name)
        proof = s.write_part(_part(r), [data[i:i + 65536] for i in range(0, len(data), 65536)])
        if path == "fallback":
            reg.remember(secrets.token_hex(12))  # grown: the full check runs
        return r, s, proof

    r0, s0, proof0 = prepared("count")
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        s0.copy_part(r0 / "data/k/x.bin", proof0, before_replace=lambda temp, d: None)
    kinds = counter.kinds
    assert {"create", "write", "fsync", "rename", "unlink"} <= set(kinds), kinds
    cases = [(at, False, None) for at in range(1, len(kinds) + 1)]
    cases += [(at, True, None) for at, k in enumerate(kinds, 1) if k == "write"]
    cases += [(at, False, e) for e in (errno.EACCES, errno.ENOSPC, errno.EIO) for at in range(1, len(kinds) + 1)]
    failures = []
    for at, torn, error in cases:
        r, s, proof = prepared(f"c-{at}-{torn}-{error}")
        with monkeypatch.context() as m, injected(m, Injector(at, torn=torn, error=error)):
            try:
                s.copy_part(r / "data/k/x.bin", proof, before_replace=lambda temp, d: None)
            except (Killed, OSError):
                pass
        if (r / "data/k/x.bin").read_bytes() not in (b"alt", data):
            failures.append((at, torn, error, "half"))
        left = _temps(r)
        if len(left) > 1 or any(not data.startswith(p.read_bytes()) for p in left):
            failures.append((at, torn, error, kinds[at - 1], "temp", len(left)))
        s.remove_temp_leftovers()
        if _temps(r) or list((r / "state" / "temp-journal").iterdir()):
            failures.append((at, torn, error, kinds[at - 1], "left after cleanup"))
        shutil.rmtree(r)
    assert not failures, (kinds, failures)
