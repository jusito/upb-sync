"""Add-only copies below submissions/ (plan quiz-submissions §5.2, D145; QS11): `Storage.add_submission_copy` and the
removal of own `.tmp-copy-*` leftovers are the only write paths there besides `submission_dir`."""

import hashlib
import io
import os
import secrets

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import storage as storage_module
from upb_sync_core.storage.storage import (PathInvalid, SecretInOutput, SourceChanged, Storage,
                                           SubmissionsProtected)


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def root(tmp_path):
    for name in ("data", "submissions", "state", "logs"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.fixture
def storage(root, register):
    log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(root, register, log)
    log.close()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source(root, name, data):
    path = root / "data" / "k" / "01 Aufgabe" / "my-submission" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def folder(storage, root):
    return storage.submission_dir(root / "submissions" / "WS2026-27" / "Kurs" / "Aufgabe")


def listing(path):
    return {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}


def test_copy_added_then_no_operation(storage, root):
    """QS11: the copy is added; with the same SHA-256 present nothing happens (no write, same mtime)."""
    target = folder(storage, root)
    src = source(root, "Lösung.pdf", b"meine Arbeit")
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) == target / "Lösung.pdf"
    stamp = (target / "Lösung.pdf").stat().st_mtime_ns
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) is None
    assert listing(target) == {"Lösung.pdf": b"meine Arbeit"}
    assert (target / "Lösung.pdf").stat().st_mtime_ns == stamp
    assert not [p for p in target.iterdir() if p.name.startswith(".tmp-")]


def test_user_file_of_the_same_name_stays_copy_takes_next_name(storage, root):
    """QS11: a user file with the same name and other content stays byte-identical; the copy becomes `(2)`;
    a name equal after case folding is taken as well; a folder of the candidate name is skipped."""
    target = folder(storage, root)
    (target / "Lösung.pdf").write_bytes(b"vom Nutzer")
    (target / "LÖSUNG (2).PDF").write_bytes(b"auch vom Nutzer")
    (target / "Lösung (3).pdf").mkdir()
    src = source(root, "Lösung.pdf", b"meine Arbeit")
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) == target / "Lösung (4).pdf"
    assert listing(target) == {"Lösung.pdf": b"vom Nutzer", "LÖSUNG (2).PDF": b"auch vom Nutzer",
                               "Lösung (4).pdf": b"meine Arbeit"}
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) is None


def test_equal_content_under_folded_name_is_enough(storage, root):
    target = folder(storage, root)
    (target / "LÖSUNG.PDF").write_bytes(b"meine Arbeit")
    src = source(root, "Lösung.pdf", b"meine Arbeit")
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) is None
    assert listing(target) == {"LÖSUNG.PDF": b"meine Arbeit"}


def test_symlink_of_the_candidate_name_is_never_followed(storage, root, tmp_path):
    target = folder(storage, root)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"meine Arbeit")
    (target / "Lösung.pdf").symlink_to(outside)
    src = source(root, "Lösung.pdf", b"meine Arbeit")
    assert storage.add_submission_copy(target, "Lösung.pdf", src, sha(b"meine Arbeit")) == target / "Lösung (2).pdf"
    assert (target / "Lösung.pdf").is_symlink() and outside.read_bytes() == b"meine Arbeit"


def test_rename_noreplace_conflict_takes_the_next_name(storage, root, monkeypatch):
    """QS11: a path that appears between the check and the rename is never replaced (RENAME_NOREPLACE → EEXIST);
    the copy goes to the next free name."""
    target = folder(storage, root)
    src = source(root, "a.pdf", b"meine Arbeit")
    original = storage_module.rename_noreplace
    raced = []

    def racing(old, new):
        if not raced:
            raced.append(new)
            new.write_bytes(b"Syncthing war schneller")
        return original(old, new)

    monkeypatch.setattr(storage_module, "rename_noreplace", racing)
    assert storage.add_submission_copy(target, "a.pdf", src, sha(b"meine Arbeit")) == target / "a (2).pdf"
    assert listing(target) == {"a.pdf": b"Syncthing war schneller", "a (2).pdf": b"meine Arbeit"}
    assert raced == [target / "a.pdf"]


def test_rename_noreplace_conflict_with_equal_content_ends(storage, root, monkeypatch):
    target = folder(storage, root)
    src = source(root, "a.pdf", b"meine Arbeit")
    original = storage_module.rename_noreplace

    def racing(old, new):
        if not new.exists():
            new.write_bytes(b"meine Arbeit")
        return original(old, new)

    monkeypatch.setattr(storage_module, "rename_noreplace", racing)
    assert storage.add_submission_copy(target, "a.pdf", src, sha(b"meine Arbeit")) is None
    assert listing(target) == {"a.pdf": b"meine Arbeit"}


def test_changed_source_is_not_copied(storage, root):
    target = folder(storage, root)
    src = source(root, "a.pdf", b"anders als bestaetigt")
    with pytest.raises(SourceChanged):
        storage.add_submission_copy(target, "a.pdf", src, sha(b"meine Arbeit"))
    assert listing(target) == {} and not list(target.iterdir())


def test_secret_in_content_or_name_writes_nothing(storage, root, register):
    target = folder(storage, root)
    secret = secrets.token_hex(12)
    register.remember(secret)
    src = source(root, "a.txt", b"vorher " + secret.encode() + b" nachher")
    with pytest.raises(SecretInOutput):
        storage.add_submission_copy(target, "a.txt", src, sha(src.read_bytes()))
    src = source(root, f"{secret}.txt", b"harmlos")
    with pytest.raises(SecretInOutput):
        storage.add_submission_copy(target, src.name, src, sha(b"harmlos"))
    assert not list(target.iterdir())


def test_long_name_is_shortened_within_the_path_limit(storage, root):
    """QS12: names after D81 and the D90 limit relative to submissions/, also with the counter."""
    from upb_sync_core.storage import paths

    target = folder(storage, root)
    name = "Sehr langer Name " * 8 + ".pdf"
    name = paths.safe_name(name, file=True)
    (target / name).write_bytes(b"x")
    src = source(root, "lang.pdf", b"meine Arbeit")
    copy = storage.add_submission_copy(target, name, src, sha(b"meine Arbeit"))
    rel = copy.relative_to(root / "submissions").as_posix()
    assert paths.units(rel) <= paths.FILE_LIMIT and len(copy.name.encode()) <= paths.MAX_SEGMENT_BYTES
    assert copy.suffix == ".pdf" and copy.read_bytes() == b"meine Arbeit"


def test_only_folders_below_submissions(storage, root):
    src = source(root, "a.pdf", b"x")
    for bad in (root / "data" / "k", root / "state", root / "submissions"):
        bad.mkdir(parents=True, exist_ok=True)
        with pytest.raises((PathInvalid, SubmissionsProtected)):
            storage.add_submission_copy(bad, "a.pdf", src, sha(b"x"))
    with pytest.raises(PathInvalid):
        storage.add_submission_copy(root / "submissions" / "fehlt", "a.pdf", src, sha(b"x"))
    real = folder(storage, root)
    link = root / "submissions" / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(PathInvalid):
        storage.add_submission_copy(link, "a.pdf", src, sha(b"x"))
    for name in ("../a.pdf", "x/a.pdf", ".tmp-copy-0123456789abcdef", ""):
        with pytest.raises(PathInvalid):
            storage.add_submission_copy(real, name, src, sha(b"x"))


def test_every_other_operation_stays_protected(storage, root):
    """QS11: writing, renaming and deleting below submissions/ stay `submissions_protected`."""
    target = folder(storage, root)
    (target / "a.pdf").write_bytes(b"x")
    for attempt in (lambda: storage.write(target / "a.pdf", b"y"), lambda: storage.put(target / "b.pdf", b"y"),
                    lambda: storage.delete(target / "a.pdf"), lambda: storage.move(target / "a.pdf", target / "c"),
                    lambda: storage.create_folder(target / "d")):
        with pytest.raises(SubmissionsProtected):
            attempt()
    assert listing(target) == {"a.pdf": b"x"}


def test_leftovers_removed_only_with_the_exact_own_pattern(storage, root, tmp_path):
    """QS11: only regular files named `.tmp-copy-` + 16 hex are removed; nothing else, never through a symlink."""
    target = folder(storage, root)
    keep = {".tmp-copy-notes.txt": b"Nutzer", ".tmp-copy-0123456789ABCDEF": b"gross", "a.pdf": b"x",
            ".tmp-copy-0123456789abcde": b"kurz"}
    for name, data in keep.items():
        (target / name).write_bytes(data)
    (target / ".tmp-copy-0123456789abcdef").write_bytes(b"halb")
    (target / ".tmp-copy-fedcba9876543210").mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"fremd")
    (target / ".tmp-copy-aaaaaaaaaaaaaaaa").symlink_to(outside)
    assert storage.remove_copy_leftovers(target) == 1
    assert listing(target) == {**keep, ".tmp-copy-aaaaaaaaaaaaaaaa": b"fremd"}
    assert (target / ".tmp-copy-fedcba9876543210").is_dir() and outside.read_bytes() == b"fremd"
    with pytest.raises((PathInvalid, SubmissionsProtected)):
        storage.remove_copy_leftovers(root / "data")


def test_dry_run_plans_and_writes_nothing(root, register):
    log = Log.only_stderr(register, strict=True, stderr=io.StringIO())
    real = Storage(root, register, log)
    target = folder(real, root)
    (target / ".tmp-copy-0123456789abcdef").write_bytes(b"halb")
    src = source(root, "a.pdf", b"x")
    dry = Storage(root, register, log, dry_run=True)
    assert dry.add_submission_copy(target, "a.pdf", src, sha(b"x")) == target / "a.pdf"
    assert dry.remove_copy_leftovers(target) == 1
    assert [o for o, _ in dry.planned] == ["submission-copy", "delete"]
    assert listing(target) == {".tmp-copy-0123456789abcdef": b"halb"}
